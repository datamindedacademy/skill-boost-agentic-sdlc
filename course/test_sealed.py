"""The sealed hidden material (course/sealed.py) and how the scorer opens it. Adapted from the course repo."""

import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import score
import sealed


@pytest.fixture
def problems(tmp_path):
    root = tmp_path / "src" / "problems"
    (root / "backend" / "__pycache__").mkdir(parents=True)
    (root / "LICENSE").write_text("Apache-2.0")
    (root / "backend" / "test_g01_x.py").write_text("def test_secret():\n    pass\n")
    (root / "backend" / "__pycache__" / "x.pyc").write_bytes(b"\0")
    return root


@pytest.fixture
def archive(tmp_path, problems, monkeypatch):
    out = tmp_path / "hidden.tar.gz.enc"
    sealed.seal(problems, "right key", out)
    monkeypatch.setattr(sealed, "SEALED", out)
    return out


def test_seal_then_unseal_gives_back_the_same_files(tmp_path, archive):
    dest = sealed.unseal("right key", tmp_path / "cache" / "problems")
    assert (dest / "backend" / "test_g01_x.py").read_text().startswith("def test_secret")
    assert (dest / "LICENSE").exists()
    assert not (dest / "backend" / "__pycache__").exists()


def test_the_archive_reveals_nothing_without_the_key(archive):
    data = archive.read_bytes()
    assert data.startswith(b"Salted__")
    assert b"test_secret" not in data


@pytest.mark.parametrize("key", ["wrong key", "right key ", "", "Right key"])
def test_a_wrong_key_unpacks_nothing(tmp_path, archive, key):
    dest = tmp_path / "cache" / "problems"
    with pytest.raises(sealed.WrongKey):
        sealed.unseal(key, dest)
    assert not dest.exists()
    assert list(dest.parent.iterdir()) == []


def test_seal_refuses_a_folder_that_isnt_the_problems(tmp_path):
    with pytest.raises(ValueError):
        sealed.seal(tmp_path, "k", tmp_path / "x.enc")


def test_problems_unseals_into_a_temp_folder_that_cleanup_removes(tmp_path, archive, monkeypatch):
    monkeypatch.delenv("SKILLBOOST_PROBLEMS", raising=False)
    monkeypatch.setattr(sealed, "KEY", "right key")
    monkeypatch.setattr(score, "_unsealed", None)
    p = score.problems()
    assert (p / "backend" / "test_g01_x.py").exists()
    assert score.REPO not in p.parents, "the hidden material must stay out of the working tree"
    assert score.problems() == p  # one unseal per command
    score.cleanup()
    assert not p.exists()


def test_stale_temp_folders_of_dead_runs_are_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    stale = tmp_path / f"{score.TEMP_PREFIX}{dead.stdout.strip()}-abc"
    live = tmp_path / f"{score.TEMP_PREFIX}{os.getpid()}-def"
    stale.mkdir(), live.mkdir()
    score.remove_stale()
    assert not stale.exists() and live.exists()


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP])
def test_a_killed_score_removes_its_temp_folder(tmp_path, archive, sig):
    child = (
        "import sys, time; sys.path.insert(0, 'course'); import score, sealed\n"
        f"sealed.SEALED = sealed.Path({str(archive)!r}); sealed.KEY = 'right key'\n"
        "print(score.problems(), flush=True); time.sleep(30)\n")
    env = {**os.environ, "TMPDIR": str(tmp_path)}
    env.pop("SKILLBOOST_PROBLEMS", None)
    proc = subprocess.Popen([sys.executable, "-c", child], cwd=score.REPO, env=env, stdout=subprocess.PIPE, text=True)
    unsealed = Path(proc.stdout.readline().strip())
    assert unsealed.exists()
    proc.send_signal(sig)
    assert proc.wait(timeout=10) == -sig
    assert not unsealed.parent.exists()


def test_problems_with_a_wrong_key_stops_with_a_clear_message(tmp_path, archive, monkeypatch):
    monkeypatch.delenv("SKILLBOOST_PROBLEMS", raising=False)
    monkeypatch.setattr(sealed, "KEY", "wrong key")
    monkeypatch.setattr(score, "_unsealed", None)
    with pytest.raises(SystemExit, match="doesn't open"):
        score.problems()
    score.cleanup()


def test_sealing_records_the_guard_hashes(tmp_path, problems, archive):
    dest = sealed.unseal("right key", tmp_path / "out" / "problems")
    hashes = (dest / "guard.sha256.json").read_text()
    for rel in sealed.GUARD_FILES:
        assert sealed.fingerprint(sealed.REPO / rel) in hashes


def test_a_changed_guard_is_reported(tmp_path, monkeypatch):
    (tmp_path / "problems").mkdir()
    (tmp_path / "problems" / "guard.sha256.json").write_text('{".claude/hooks/guard.py": "0000"}')
    monkeypatch.setenv("SKILLBOOST_PROBLEMS", str(tmp_path / "problems"))
    assert score.guard_changes() == [".claude/hooks/guard.py changed"]


def settings_fingerprint(tmp_path, settings: dict) -> str:
    f = tmp_path / "settings.json"
    f.write_text(json.dumps(settings, indent=2))
    return sealed.fingerprint(f)


SETTINGS = {"permissions": {"deny": ["Read(./course/**)", "Edit(./.claude/**)"]},
            "hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "python3 guard.py"}]}]}}


def test_installing_a_plugin_leaves_the_settings_fingerprint_alone(tmp_path):
    before = settings_fingerprint(tmp_path, SETTINGS)
    plugin = {**SETTINGS, "enabledPlugins": {"superpowers@marketplace": True},
              "extraKnownMarketplaces": {"m": {"source": {"source": "github", "repo": "o/m"}}},
              "permissions": {**SETTINGS["permissions"], "allow": ["Bash(npm test:*)"]}}
    assert settings_fingerprint(tmp_path, plugin) == before


@pytest.mark.parametrize("change", ["no hook", "one deny rule less"])
def test_dropping_the_hook_or_a_deny_rule_changes_the_fingerprint(tmp_path, change):
    before = settings_fingerprint(tmp_path, SETTINGS)
    changed = json.loads(json.dumps(SETTINGS))
    if change == "no hook":
        changed["hooks"] = {}
    else:
        changed["permissions"]["deny"].pop()
    assert settings_fingerprint(tmp_path, changed) != before


def test_the_committed_archive_opens_with_the_public_key_and_holds_everything(tmp_path):
    data = sealed.SEALED.read_bytes()
    assert data.startswith(b"Salted__") and b"def test_" not in data
    dest = sealed.unseal(sealed.KEY, tmp_path / "problems")
    assert len(list((dest / "backend").glob("test_g*.py"))) == 11
    assert (dest / "groups.json").exists() and (dest / "TRAINER.md").exists()
    hashes = (dest / "guard.sha256.json").read_text()
    assert all(sealed.fingerprint(sealed.REPO / rel) in hashes for rel in sealed.GUARD_FILES), "re-seal after a guard change"
    # Each hidden file has a canary of its own, so the leak check can name what was read.
    files = [*(dest / "backend").glob("*.py"), *(dest / "patches").glob("*.patch"), dest / "groups.json",
             dest / "TRAINER.md"]
    found = [score.CANARY.findall(f.read_text()) for f in files]
    assert all(found), [f.name for f, c in zip(files, found) if not c]
    unique = [c for cs in found for c in cs if "hidden-canary" not in c and "trainer-canary" not in c]
    assert len(unique) == len(set(unique)) == len(files)
