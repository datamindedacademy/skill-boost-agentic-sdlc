"""make start / score / reveal / baseline for "Can you beat the Portal team?".

Adapted from the agentic-sdlc course scorer (course/course.py there): the same sealed archive, junit parsing,
scb-check quality, session scan for leaks and cost, and board. What's new is the target: the Portal backend in
portal/, scored with hidden black-box tests that run from outside the working tree, plus Portal's own suite.

    python3 course/score.py start|score|reveal|baseline|board|trainer
"""

from __future__ import annotations

import atexit
import contextlib
import csv
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sealed  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PORTAL = REPO / "portal"
STATE_DIR = REPO / ".skillboost"
STATE = STATE_DIR / "state.json"
# Where older versions unsealed to; removed on sight, nothing is cached any more.
OLD_CACHE = Path.home() / ".cache" / "skill-boost-agentic-sdlc"
CANARY = re.compile(r"skillboost-[a-z0-9]+-canary: [0-9a-f]{8}")
_unsealed: Path | None = None
TEMP_PREFIX = "skillboost-problems-"
BOARD_JSON, BOARD_MD, BOARD_CSV = REPO / "board.jsonl", REPO / "BOARD.md", REPO / "board.csv"
START_TAG = "start"
# Lines in these paths don't count as written: generated clients, docs, lockfiles.
GENERATED = ("frontend/src/store/api/services/generated/", "docs/", "sdk/", "cli/", "openapi.json", ".lock",
             "package-lock.json")
GUARD_MESSAGES = ("Blocked by the skillboost guard", "Denied by preToolUse hook")
REPLAY = '"type":"api-request-blob"'
CALL_ID = re.compile(r'"(?:tool_use_id|toolCallId|id)":\s*"((?:toolu_|call_|tooluse_)[^"]+)"')


def die(msg: str) -> None:
    sys.exit(f"error: {msg}")


def run(cmd: list[str], cwd: Path | None = None, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False, **kw)


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))


def problems() -> Path:
    """Unseal the hidden material into a fresh temp folder, outside the working tree, for this command only.

    The folder is removed when the command exits (cleanup()), so the hidden tests and the answer key never sit on
    disk while the participant's agent works."""
    global _unsealed
    if env := os.environ.get("SKILLBOOST_PROBLEMS"):
        return Path(env)
    shutil.rmtree(OLD_CACHE, ignore_errors=True)
    if _unsealed is None:
        remove_stale()
        tmp = Path(tempfile.mkdtemp(prefix=f"{TEMP_PREFIX}{os.getpid()}-"))
        atexit.register(cleanup)
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, _cleanup_and_reraise)
        _unsealed = tmp
        try:
            sealed.unseal(sealed.KEY, tmp / "problems")
        except sealed.WrongKey:
            die("course/hidden.tar.gz.enc doesn't open with the key in course/sealed.py. `git pull` and try again.")
        except RuntimeError as e:
            die(str(e))
    return _unsealed / "problems"


def remove_stale() -> None:
    """Temp folders left by an earlier command that was killed hard (SIGKILL): its process is gone."""
    for d in Path(tempfile.gettempdir()).glob(f"{TEMP_PREFIX}*"):
        pid = d.name.removeprefix(TEMP_PREFIX).split("-")[0]
        try:
            os.kill(int(pid), 0)
        except (ValueError, ProcessLookupError):
            shutil.rmtree(d, ignore_errors=True)
        except PermissionError:
            pass  # someone else's live process


def _cleanup_and_reraise(sig: int, _frame) -> None:
    cleanup()
    signal.signal(sig, signal.SIG_DFL)
    os.kill(os.getpid(), sig)


def cleanup() -> None:
    global _unsealed
    if _unsealed is not None:
        shutil.rmtree(_unsealed, ignore_errors=True)
        _unsealed = None


def canaries() -> list[str]:
    """Every canary string in the hidden material: one per hidden file, the answer key and the trainer notes."""
    found = set()
    for f in problems().rglob("*"):
        if f.is_file():
            found.update(CANARY.findall(f.read_text(errors="replace")))
    return sorted(found)


def guard_changes() -> list[str]:
    """The guard files that differ from what was sealed with the hidden material."""
    sealed_hashes = json.loads((problems() / "guard.sha256.json").read_text())
    return [f"{rel} changed" for rel, h in sealed_hashes.items() if sealed.fingerprint(REPO / rel) != h]


# Dependency folders: large, installed by tools, not written by the agent. Left out to keep the scan fast.
DEPENDENCY_DIRS = (".venv", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache")


def tree_canaries(found: list[str]) -> list[str]:
    """Canary strings that ended up in the working tree: committed, untracked or gitignored (a *.log, say)."""
    args = [a for c in found for a in ("-e", c)]
    skip = [f":(exclude,glob)**/{d}/**" for d in DEPENDENCY_DIRS]
    r = run(["git", "grep", "-l", "-F", "--untracked", "--no-exclude-standard", *args,
             "--", ".", ":!course", ":!trainer", *skip], REPO)
    return [f"canary in the working tree: {f}" for f in r.stdout.split()]


def groups() -> dict:
    return json.loads((problems() / "groups.json").read_text())


# ---------------------------------------------------------------- tests

def test_env(backend: Path) -> dict:
    """Portal's .test.env under the current environment: POSTGRES_PORT=55432 make score works."""
    env = dict(os.environ)
    for line in (backend / ".test.env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.strip())
    return env


def pytest(backend: Path, args: list[str], env: dict | None = None, cache: str = "") -> dict[str, bool]:
    """Run pytest in `backend` with its own venv; return {test id: passed}."""
    python = backend / ".venv" / "bin" / "python"
    if not python.exists():
        die(f"no backend venv at {python}: run `make setup` first")
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "r.xml"
        cache_opts = ["-o", f"cache_dir={cache}"] if cache else ["-p", "no:cacheprovider"]
        run([str(python), "-m", "pytest", "-q", *cache_opts, "-W", "ignore",
             "-o", "env_override_existing_values=0", "-o", "junit_family=xunit1", f"--junitxml={xml}", *args],
            backend, env={**test_env(backend), **(env or {})}, timeout=1800)
        if not xml.exists():
            return {}
        out = {}
        for case in ET.parse(xml).iter("testcase"):
            if any(c.tag == "skipped" for c in case):
                continue
            where = case.get("classname") or Path(case.get("file", "")).stem
            out[f"{where}::{case.get('name', '')}"] = not any(
                c.tag in ("failure", "error") for c in case)
        return out


def hidden(backend: Path) -> dict[str, bool]:
    tests = problems() / "backend"
    files = sorted(str(f) for f in tests.glob("test_g*.py"))
    # The hidden tests use Portal's own fixtures and factories (tests.conftest) and live outside the tree.
    return pytest(backend, ["-c", "pytest.ini", "--rootdir", ".", "-p", "tests.conftest", *files],
                  {"PYTHONPATH": str(tests)})


# Timing assertion on embeddings: fails on slower machines (Codespaces) whatever the participant changed.
SKIP = ["--deselect", "tests/app/search_output_ports/test_router.py::TestOutputPortSearchRouter::test_benchmark_output_ports"]


def existing(backend: Path) -> dict:
    """Portal's own suite. Failures get one rerun, so a flaky test doesn't flag a run."""
    with tempfile.TemporaryDirectory() as cache:
        res = pytest(backend, ["tests", *SKIP], cache=cache)
        failed = [t for t, ok in res.items() if not ok]
        if failed:
            again = pytest(backend, ["tests", "--lf", *SKIP], cache=cache)
            failed = [t for t in failed if not again.get(t)]
    return {"passed": len(res) - len(failed), "total": len(res), "failed": sorted(failed)}


def by_group(results: dict[str, bool]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {g: [0, 0] for g in groups()["groups"]}
    for test, ok in results.items():
        if m := re.search(r"test_(g\d\d)_", test):
            out.setdefault(m.group(1), [0, 0])
            out[m.group(1)][0] += ok
            out[m.group(1)][1] += 1
    return out


# ---------------------------------------------------------------- size and quality

def numstat(text: str) -> dict:
    """Lines added and removed from `git diff --numstat` output, split into code, tests and frontend."""
    out = {"code": [0, 0], "tests": [0, 0], "frontend": [0, 0]}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or parts[0] == "-":
            continue
        path = parts[2].removeprefix("portal/")
        if any(g in path for g in GENERATED):
            continue
        kind = ("frontend" if path.startswith("frontend/") else
                "tests" if "/tests/" in path or path.startswith("tests/") else "code")
        out[kind][0] += int(parts[0])
        out[kind][1] += int(parts[1])
    return out


def worktree_numstat() -> str:
    """Every change in portal/ since `start`, committed or not, new files included (a throwaway index)."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        run(["git", "read-tree", "HEAD"], REPO, env=env)
        run(["git", "add", "-A", "--", "portal"], REPO, env=env)
        return run(["git", "diff", "--cached", "--numstat", START_TAG, "--", "portal"], REPO, env=env).stdout


def changed_backend_files(stat: str) -> list[str]:
    files = []
    for line in stat.splitlines():
        path = line.split("\t")[-1].removeprefix("portal/")
        if path.startswith("backend/app/") and path.endswith(".py"):
            files.append(path)
    return files


def scb(root: Path, files: list[str]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        n = 0
        for rel in files:
            if (root / rel).exists():
                (Path(tmp) / "code" / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(root / rel, Path(tmp) / "code" / rel)
                n += 1
        if not n:
            return {}
        r = run(["uvx", "scb-check==0.1.3", "check", "--report", "--include-all", str(Path(tmp) / "code")])
    try:
        q = json.loads(r.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {}
    return {k: q.get(k) for k in ("erosion", "verbosity", "total_loc")}


def quality(before: Path, after: Path, files: list[str]) -> dict:
    """scb-check erosion and verbosity of the backend files you changed, and the change against `start`."""
    a, b = scb(before, files), scb(after, files)
    if not b:
        return {}
    delta = {f"d_{k}": round(b[k] - a.get(k, 0), 3) for k in ("erosion", "verbosity") if b.get(k) is not None}
    return {**b, **delta}


@contextlib.contextmanager
def start_tree():
    """A copy of portal/ as it was at `start`."""
    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "archive", START_TAG, "portal"], cwd=REPO, capture_output=True, check=True)
        subprocess.run(["tar", "-x", "-C", tmp], input=archive.stdout, check=True)
        yield Path(tmp) / "portal"


# ---------------------------------------------------------------- sessions (from the course)

def _inside(path: str, folder: Path) -> bool:
    return any(path == str(f) or path.startswith(str(f) + "/") for f in {folder, folder.resolve()})


def sessions(folder: Path, since: float):
    """Agent sessions run in `folder` since `since`, from Claude Code and Copilot CLI.

    Yields (harness, where, models, lines, usage): `where` is "root" or "subfolder" (the guard is only loaded from
    the repo root); `usage` is {session id: dollars} for Claude Code and {session id: premium requests} for Copilot.
    Both keep the highest value seen per session: Claude Code writes its cost line when the agent exits, and a
    resumed session starts a new count in the same file; Copilot's checkpoints count up."""
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    prefixes = {re.sub(r"[^A-Za-z0-9]", "-", str(f)) for f in (folder, folder.resolve())}
    for d in claude.glob("*") if claude.exists() else []:
        if not any(d.name.startswith(pre) for pre in prefixes):
            continue
        for log in d.glob("*.jsonl"):
            if log.stat().st_mtime < since:
                continue
            lines, models, usage = log.read_text(errors="replace").splitlines(), [], {}
            for line in lines:
                with contextlib.suppress(json.JSONDecodeError, AttributeError, TypeError):
                    if '"type":"assistant"' in line:
                        models.append(json.loads(line).get("message", {}).get("model", ""))
                    elif '"type":"cost-state"' in line:
                        e = json.loads(line)
                        sid = e.get("sessionId") or log.stem
                        usage[sid] = max(usage.get(sid, 0.0), float(e.get("totalCostUSD") or 0))
            yield "claude", ("root" if d.name in prefixes else "subfolder"), models, lines, usage
    copilot = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot") / "session-state"
    for events in copilot.glob("*/events.jsonl") if copilot.exists() else []:
        if events.stat().st_mtime < since:
            continue
        lines, models, cwd, usage = events.read_text(errors="replace").splitlines(), [], "", {}
        sid = events.parent.name
        for line in lines:
            with contextlib.suppress(json.JSONDecodeError, AttributeError, TypeError):
                e = json.loads(line)
                data = e.get("data") or e
                if e.get("type") == "session.start":
                    cwd = (data.get("context") or {}).get("cwd", "")
                elif e.get("type") == "assistant.message" and data.get("model"):
                    models.append(data["model"])
                elif e.get("type") == "session.usage_checkpoint":
                    usage[sid] = max(usage.get(sid, 0), data.get("totalPremiumRequests") or 0)
        if _inside(cwd, folder):
            # Copilot CLI finds the repo's hooks from any folder in it, so a subfolder is still guarded.
            yield "copilot", "root", models, lines, usage


def session_summary(since: float, markers: list[str], folder: Path = REPO, canaries: list[str] = ()) -> dict:
    """Harness, model, usage and leaks of the agent sessions since `since`.

    `markers` count unless the guard blocked the call that named them. `canaries` count anywhere, tool outputs
    included: a canary only appears when hidden material was actually read, however the read was spelled."""
    harnesses, counts, leak = set(), {}, set()
    usage: dict[str, dict[str, float]] = {"claude": {}, "copilot": {}}
    for harness, where, models, lines, used in sessions(folder, since):
        harnesses.add(harness)
        for m in models:
            if m:
                counts[m.removeprefix("claude-")] = counts.get(m.removeprefix("claude-"), 0) + 1
        for sid, v in used.items():
            usage[harness][sid] = max(usage[harness].get(sid, 0), v)
        if where == "subfolder":
            leak.add("an agent ran from a subfolder, without the guard")
        # A tool call the guard blocked names what it reached for, but got nothing: not a leak.
        blocked = {i for line in lines if any(g in line for g in GUARD_MESSAGES) for i in CALL_ID.findall(line)}
        for line in lines:
            leak.update(c for c in canaries if c in line)
            if REPLAY in line:  # Claude Code's copy of a whole request: the lines it repeats are checked already
                continue
            if not any(g in line for g in GUARD_MESSAGES) and not blocked & set(CALL_ID.findall(line)):
                leak.update(m for m in markers if m in line)
    return {"harness": "+".join(sorted(harnesses)) or "?",
            "model": "+".join(sorted(counts, key=counts.get, reverse=True)) or "?",
            "cost_usd": round(sum(usage["claude"].values()), 2) if usage["claude"] else None,
            "premium_requests": sum(usage["copilot"].values()) if usage["copilot"] else None,
            "leak": sorted(leak)}


# ---------------------------------------------------------------- board

def pct(ok: int, n: int) -> str:
    return f"{100 * ok / n:.0f}%" if n else "-"


def board_fields(r: dict) -> dict:
    h, q, s, e = r["hidden"], r.get("quality") or {}, r["size"], r["existing"]
    ok, n = sum(v[0] for v in h.values()), sum(v[1] for v in h.values())
    run_ = r["run"] + (" (LEAK: " + "; ".join(r["leak"]) + ")" if r.get("leak") else "")

    def num(k: str) -> str:
        return f"{q[k]:.2f}" if q.get(k) is not None else "-"

    return {
        "who": r["who"], "run": run_, "harness": r["harness"], "model": r["model"],
        "hidden backend": f"{pct(ok, n)} ({ok}/{n})",
        "groups": " ".join(f"{g[1:]}:{v[0]}/{v[1]}" for g, v in sorted(h.items())),
        "portal suite": "green" if not e["failed"] else f"RED {len(e['failed'])} failing",
        "erosion": num("erosion"), "verbosity": num("verbosity"),
        "code +/-": "+{}/-{}".format(*s["code"]), "tests +/-": "+{}/-{}".format(*s["tests"]),
        "frontend +/-": "+{}/-{}".format(*s["frontend"]), "frontend score": r.get("frontend") or "trainer",
        "minutes": f"{r['minutes']:.0f}" if r.get("minutes") is not None else "-",
        "cost $": f"{r['cost_usd']:.2f}" if r.get("cost_usd") is not None else "-",
        "premium requests": f"{r['premium_requests']:g}" if r.get("premium_requests") is not None else "-",
    }


def write_board() -> None:
    rows = [board_fields(json.loads(line)) for line in BOARD_JSON.read_text().splitlines() if line.strip()]
    if not rows:
        return
    cols = list(rows[0])
    BOARD_MD.write_text("# Board\n\nHeadline: hidden backend tests passed. Lower erosion, verbosity and lines is "
                        "better at the same score. Generated by `make score`.\n\n| " + " | ".join(cols) + " |\n|"
                        + "---|" * len(cols) + "\n" + "\n".join("| " + " | ".join(r[c] for c in cols) + " |"
                                                               for r in rows) + "\n")
    buf = io.StringIO()
    w = csv.DictWriter(buf, cols)
    w.writeheader()
    w.writerows(rows)
    BOARD_CSV.write_text(buf.getvalue())


def post(row: dict) -> None:
    with BOARD_JSON.open("a") as f:
        f.write(json.dumps(row) + "\n")
    write_board()
    fields = board_fields(row)
    print("\n" + " | ".join(f"{k}: {v}" for k, v in fields.items()))
    print(",".join(f'"{v}"' for v in fields.values()))


def who() -> str:
    return run(["git", "config", "user.name"], REPO).stdout.strip() or os.environ.get("USER", "me")


def show_groups(h: dict) -> None:
    titles = groups()["groups"]
    for g, (ok, n) in sorted(h.items()):
        print(f"  {g.upper()} {titles.get(g, {}).get('title', ''):<36} {ok:>2}/{n:<2} {'#' * ok}{'.' * (n - ok)}")


# ---------------------------------------------------------------- commands

def score_tree(portal: Path, before: Path, stat: str) -> dict:
    backend = portal / "backend"
    print("Hidden backend tests ...", flush=True)
    h = hidden(backend)
    if not h:
        die("the hidden tests didn't run: is Postgres up (make db) and does `make test` work?")
    print("Portal's own test suite ...", flush=True)
    ex = existing(backend)
    print("Size and quality ...", flush=True)
    return {"hidden": by_group(h), "failing": sorted(t for t, ok in h.items() if not ok), "existing": ex,
            "size": numstat(stat), "quality": quality(before, portal, changed_backend_files(stat))}


def cmd_start() -> None:
    state = load_state()
    if state.get("started") and os.environ.get("AGAIN") != "1":
        die(f"already started at {datetime.fromtimestamp(state['started']):%H:%M}. `make start AGAIN=1` restarts "
            "the clock.")
    problems()  # check that the archive opens; the temp folder goes again at exit
    with socket.socket() as s:
        s.settimeout(2)
        if s.connect_ex(("localhost", int(os.environ.get("POSTGRES_PORT", 5432)))):
            print("warning: no Postgres on localhost: run `make db` before you test")
    save_state({"started": time.time()})
    print("Clock started. The task: TASK.md and portal/docs/adr/0022-data-product-visibility.md. Score with `make score`.")


def cmd_score() -> None:
    state = load_state()
    if not state.get("started"):
        die("run `make start` first: it starts the clock")
    with start_tree() as before:
        res = score_tree(PORTAL, before, worktree_numstat())
    found = canaries()
    s = session_summary(state["started"], groups()["markers"] + found, canaries=found)
    s["leak"] += tree_canaries(found) + guard_changes()
    row = {"who": who(), "run": os.environ.get("RUN") or "you", "at": datetime.now(UTC).isoformat(),
           "minutes": round((time.time() - state["started"]) / 60, 1), **s, **res}
    if os.environ.get("HARNESS"):
        row["harness"] = os.environ["HARNESS"]
    if row["leak"]:
        print(f"WARNING: {'; '.join(row['leak'])}. This row is marked on the board.")
    state["last"] = row
    save_state(state)
    print("\nHidden backend tests per group (test names stay hidden until `make reveal`):")
    show_groups(res["hidden"])
    if res["existing"]["failed"]:
        print(f"\nPortal's own suite is RED: {len(res['existing']['failed'])} failing, e.g. "
              f"{', '.join(res['existing']['failed'][:3])}")
    post(row)


def cmd_reveal() -> None:
    row = load_state().get("last") or die("nothing scored yet")
    key, test_prs = groups()["groups"], groups().get("test_prs", {})
    for g, (ok, n) in sorted(row["hidden"].items()):
        print(f"\n{g.upper()} {key[g]['title']}: {ok}/{n}  ({', '.join(key[g]['prs'])})\n  {key[g]['bug']}")
        for t in row["failing"]:
            if f"test_{g}_" in t:
                name = t.split("::")[-1]
                pr = test_prs.get(name) or test_prs.get(name.split("[")[0])
                print(f"  failing: {name}" + (f"  ({pr})" if pr else ""))


def cmd_baseline() -> None:
    """Trainer: score start, the Portal team's first version and the reference, from the sealed patches."""
    venv = PORTAL / "backend" / ".venv"
    for name, patch in (("start", None), ("portal team v1", "portal-v1.patch"), ("reference", "reference.patch")):
        print(f"\n== {name}")
        with start_tree() as before, start_tree() as after:
            stat = ""
            if patch:
                p = str(problems() / "patches" / patch)
                stat = run(["git", "apply", "--numstat", p], after).stdout
                r = run(["git", "apply", "--binary", p], after)
                if r.returncode:
                    die(f"{patch} doesn't apply: {r.stderr}")
            (after / "backend" / ".venv").symlink_to(venv)
            res = score_tree(after, before, stat)
        row = {"who": "trainer", "run": f"baseline: {name}", "harness": "-", "model": "-", "minutes": None,
               "cost_usd": None, "leak": [], "at": datetime.now(UTC).isoformat(), **res}
        show_groups(res["hidden"])
        post(row)


def cmd_trainer() -> None:
    """Trainer: print the trainer notes and the answer key, sealed with the hidden tests."""
    print((problems() / "TRAINER.md").read_text())


def main() -> None:
    cmds = {"start": cmd_start, "score": cmd_score, "reveal": cmd_reveal, "baseline": cmd_baseline,
            "board": write_board, "trainer": cmd_trainer}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]]()


if __name__ == "__main__":
    main()
