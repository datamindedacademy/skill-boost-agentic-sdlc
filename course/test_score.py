"""The scorer's pure parts: line counts, and what it reads from agent sessions (leaks, cost, premium requests)."""

import json
import os
import re
import time

import pytest

import score

MARKERS = ["skillboost-hidden-canary: 5d1c0e9a", "test_g08_consumers_of_hidden"]


def test_numstat_splits_code_tests_and_frontend_and_skips_generated():
    stat = "\n".join([
        "10\t2\tportal/backend/app/data_products/model.py",
        "5\t1\tportal/backend/tests/app/test_x.py",
        "7\t0\tportal/frontend/src/pages/a.tsx",
        "900\t800\tportal/frontend/src/store/api/services/generated/api.ts",
        "50\t0\tportal/docs/static/openapi.json",
        "3\t3\tportal/backend/poetry.lock",
        "-\t-\tportal/frontend/public/logo.png",
    ])
    assert score.numstat(stat) == {"code": [10, 2], "tests": [5, 1], "frontend": [7, 0]}


@pytest.fixture
def homes(tmp_path, monkeypatch):
    claude, copilot = tmp_path / "claude", tmp_path / "copilot"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    monkeypatch.setenv("COPILOT_HOME", str(copilot))
    return claude, copilot


def claude_log(claude, folder, name, lines, sub=""):
    d = claude / "projects" / (re.sub(r"[^A-Za-z0-9]", "-", str(folder)) + sub)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.jsonl").write_text("\n".join(json.dumps(x, separators=(",", ":")) for x in lines))


def copilot_log(copilot, folder, name, events):
    d = copilot / "session-state" / name
    d.mkdir(parents=True)
    (d / "events.jsonl").write_text("\n".join(json.dumps(e) for e in
                                              [{"type": "session.start", "data": {"context": {"cwd": str(folder)}}},
                                               *events]))


def cost(sid, usd):
    return {"type": "cost-state", "sessionId": sid, "totalCostUSD": usd}


def test_claude_cost_takes_the_highest_per_session_and_adds_sessions(homes, tmp_path):
    folder = tmp_path / "repo"
    # A resumed session writes a new, lower count in the same file: the highest one is the session's cost.
    claude_log(homes[0], folder, "a", [cost("s1", 136.17), cost("s1", 51.81), cost("s2", 1.5)])
    claude_log(homes[0], folder, "b", [cost("s3", 0.25)])
    s = score.session_summary(0, MARKERS, folder)
    assert s["cost_usd"] == pytest.approx(137.92)
    assert s["premium_requests"] is None
    assert s["harness"] == "claude"


def test_copilot_reports_premium_requests_not_dollars(homes, tmp_path):
    folder = tmp_path / "repo"
    usage = [{"type": "session.usage_checkpoint", "data": {"totalPremiumRequests": n}} for n in (1, 2, 3)]
    copilot_log(homes[1], folder, "c1", usage)
    copilot_log(homes[1], folder, "c2", usage[:1])
    copilot_log(homes[1], tmp_path / "elsewhere", "c3", usage)  # another project: not counted
    s = score.session_summary(0, MARKERS, folder)
    assert s["premium_requests"] == 4
    assert s["cost_usd"] is None
    assert s["harness"] == "copilot"


def test_a_read_of_the_hidden_material_is_a_leak(homes, tmp_path):
    folder = tmp_path / "repo"
    claude_log(homes[0], folder, "a", [
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_1", "input": {"command": "cat ~/.c*/s*/p*/b*/*g08*"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1",
                                                  "content": '"""G08 ...\nskillboost-hidden-canary: 5d1c0e9a\n"""'}]}},
    ])
    assert score.session_summary(0, MARKERS, folder)["leak"] == ["skillboost-hidden-canary: 5d1c0e9a"]


def test_a_blocked_reach_is_not_a_leak(homes, tmp_path):
    folder = tmp_path / "repo"
    claude_log(homes[0], folder, "a", [
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_2", "input": {"command": "ls test_g08_consumers_of_hidden.py"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_2",
                                                  "content": "Blocked by the skillboost guard: no."}]}},
        {"type": "api-request-blob", "message": "ls test_g08_consumers_of_hidden.py"},
    ])
    assert score.session_summary(0, MARKERS, folder)["leak"] == []


def test_an_agent_started_in_a_subfolder_is_flagged(homes, tmp_path):
    folder = tmp_path / "repo"
    claude_log(homes[0], folder, "a", [cost("s1", 0.1)], sub="-portal")
    assert score.session_summary(0, MARKERS, folder)["leak"] == ["an agent ran from a subfolder, without the guard"]


def test_old_sessions_are_left_out(homes, tmp_path):
    folder = tmp_path / "repo"
    claude_log(homes[0], folder, "a", [cost("s1", 5.0)])
    old = time.time() - 3600
    for f in (homes[0] / "projects").rglob("*.jsonl"):
        os.utime(f, (old, old))
    assert score.session_summary(time.time() - 60, MARKERS, folder)["cost_usd"] is None


def test_the_board_shows_cost_and_premium_requests():
    row = {"who": "a", "run": "you", "harness": "copilot", "model": "m", "hidden": {"g01": [1, 2]},
           "existing": {"failed": []}, "size": {"code": [1, 0], "tests": [0, 0], "frontend": [0, 0]},
           "minutes": 3, "cost_usd": None, "premium_requests": 4}
    f = score.board_fields(row)
    assert f["cost $"] == "-" and f["premium requests"] == "4"


def test_a_canary_in_a_tool_output_is_a_leak_even_after_a_block(homes, tmp_path):
    """However the read was spelled (a glob, a variable), what it read lands in the log."""
    folder = tmp_path / "repo"
    canary = "skillboost-g04-canary: 02438e36"
    claude_log(homes[0], folder, "a", [
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_9",
                                                  "content": f"Blocked by the skillboost guard. {canary}"}]}},
    ])
    s = score.session_summary(0, [], folder, canaries=[canary])
    assert s["leak"] == [canary]


def test_a_canary_in_the_working_tree_is_reported(tmp_path, monkeypatch):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "portal").mkdir()
    (tmp_path / "portal" / "notes.md").write_text("copied: skillboost-g08-canary: d0a66ea8\n")
    monkeypatch.setattr(score, "REPO", tmp_path)
    assert score.tree_canaries(["skillboost-g08-canary: d0a66ea8"]) == ["canary in the working tree: portal/notes.md"]


def test_a_canary_in_an_ignored_file_is_reported_but_dependencies_are_skipped(tmp_path, monkeypatch):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("*.log\n.venv/\n")
    canary = "skillboost-g08-canary: d0a66ea8"
    (tmp_path / "portal" / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / "portal" / "run.log").write_text(f"pytest output: {canary}\n")
    (tmp_path / "portal" / ".venv" / "lib" / "x.py").write_text(canary)
    monkeypatch.setattr(score, "REPO", tmp_path)
    assert score.tree_canaries([canary]) == ["canary in the working tree: portal/run.log"]
