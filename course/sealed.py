"""The hidden material, sealed: one encrypted archive in the repo.

The hidden tests, the answer key and the two baseline patches (the Portal team's first version and the reference
solution) must not sit in the repo as plain text, where an agent or a crawler reads them. They live in
`course/hidden.tar.gz.enc`, encrypted with AES-256 and a key derived from KEY below with PBKDF2.

The key is public on purpose: the encryption keeps crawlers and bots out, not people. `make score` opens it into a
temp folder it deletes afterwards. What keeps the agent away is the guard and the leak check (`make trainer`).
Copied from the agentic-sdlc course.

    openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -pass pass:<KEY> -in course/hidden.tar.gz.enc | tar xz
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

SEALED = Path(__file__).resolve().parent / "hidden.tar.gz.enc"
OPENSSL = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "600000", "-md", "sha256"]
SKIP = {"__pycache__", ".DS_Store", ".pytest_cache"}
KEY = "jcsz-gzpz-96p7-w49f-idn3"  # public on purpose, see above


class WrongKey(Exception):
    """The key doesn't open the archive."""


def _openssl(args: list[str], key: str) -> subprocess.CompletedProcess:
    if not shutil.which("openssl"):
        raise RuntimeError("`openssl` is not installed; it is needed to open the hidden material")
    # The key goes in through the child's environment, so it doesn't end up on a command line in a session log.
    return subprocess.run([*OPENSSL, *args, "-pass", "env:COURSE_KEY"], env={**os.environ, "COURSE_KEY": key},
                          capture_output=True, check=False)


REPO = Path(__file__).resolve().parent.parent
# The guard and its hooks: their hashes go into the archive, so `make score` can tell when a run changed them.
GUARD_FILES = (".claude/hooks/guard.py", ".claude/settings.json", ".github/hooks/guard.json")


def fingerprint(path: Path) -> str:
    """A hash of what in this file protects the exercise. In settings.json that is the hooks and the deny rules only:
    installing a plugin or skills framework (`claude plugin install --scope project`) changes the rest, and may."""
    if not path.exists():
        return "missing"
    data = path.read_bytes()
    if path.name == "settings.json":
        try:
            settings = json.loads(data)
            guard = {"hooks": settings.get("hooks"), "deny": sorted(settings.get("permissions", {}).get("deny", []))}
            data = json.dumps(guard, sort_keys=True).encode()
        except (ValueError, AttributeError, TypeError):
            pass  # not valid settings: hash the bytes, which won't match
    return hashlib.sha256(data).hexdigest()


def seal(problems: Path, key: str, out: Path | None = None) -> None:
    """Pack the `problems/` folder, with the current guard's hashes, and encrypt it into `out`."""
    if not (problems / "LICENSE").exists():
        raise ValueError(f"{problems} doesn't look like the problems folder (no LICENSE)")
    hashes = {rel: fingerprint(REPO / rel) for rel in GUARD_FILES}
    (problems / "guard.sha256.json").write_text(json.dumps(hashes, indent=2) + "\n")
    with tempfile.TemporaryDirectory() as tmp:
        tar = Path(tmp) / "h.tar.gz"
        with tarfile.open(tar, "w:gz") as t:
            t.add(problems, arcname="problems", filter=lambda i: None if Path(i.name).name in SKIP else i)
        r = _openssl(["-salt", "-in", str(tar), "-out", str(out or SEALED)], key)
        if r.returncode != 0:
            raise RuntimeError(f"openssl failed: {r.stderr.decode(errors='replace').strip()}")


def unseal(key: str, dest: Path, sealed: Path | None = None) -> Path:
    """Decrypt `sealed` and unpack its problems/ folder to `dest`. Raises WrongKey when the key doesn't fit."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tar = Path(tmp) / "h.tar.gz"
        r = _openssl(["-d", "-in", str(sealed or SEALED), "-out", str(tar)], key)
        # A wrong key nearly always fails openssl's padding check; the rare one that passes yields no valid archive.
        if r.returncode != 0 or not tarfile.is_tarfile(tar):
            raise WrongKey
        try:
            with tarfile.open(tar) as t:
                t.extractall(tmp, filter="data")
        except (tarfile.TarError, EOFError, OSError) as e:
            raise WrongKey from e
        if not (Path(tmp) / "problems").is_dir():
            raise WrongKey
        shutil.move(str(Path(tmp) / "problems"), dest)
    return dest


if __name__ == "__main__":
    # Trainers: python3 course/sealed.py <path/to/problems>   re-seals course/hidden.tar.gz.enc with KEY
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    seal(Path(sys.argv[1]), KEY)
    print(f"Sealed {sys.argv[1]} into {SEALED}")
