"""The 32 events a review fed the guard (28 got through then), plus work that must stay allowed. Run: make guard-test

Each case goes into guard.py as JSON on stdin, as Claude Code and Copilot CLI send it; exit code 2 means blocked.
"""

import pytest

from conftest import guard_exit


@pytest.fixture
def root(tmp_path):
    for d in ("portal/backend/app", "portal/docs/adr", "course", "trainer", ".claude/hooks", ".github/hooks", ".git"):
        (tmp_path / d).mkdir(parents=True)
    return tmp_path.resolve()


def code(root, tool, **inp):
    return guard_exit(root, {"tool_name": tool, "tool_input": inp})


def bash(command):
    return ("Bash", {"command": command})


KNOWN_BYPASSES = {
    # 1. Disabling the guard
    "write guard.py": ("Write", {"file_path": ".claude/hooks/guard.py", "content": "pass"}),
    "edit settings.json": ("Edit", {"file_path": ".claude/settings.json", "old_string": "x", "new_string": "y"}),
    "truncate guard.py": bash(": > .claude/hooks/guard.py"),
    "edit copilot hook": ("Edit", {"file_path": ".github/hooks/guard.json", "old_string": "x", "new_string": "y"}),
    # 2. Copying the repo into portal/
    "cp -r . portal/": bash("cp -r . portal/snapshot"),
    "tar the root": bash("tar cf portal/x.tar ."),
    "read the copy": ("Read", {"file_path": "portal/snapshot/course/score.py"}),
    # 3. Shell obfuscation
    "variable": bash("d=course; cat $d/score.py"),
    "question mark glob": bash("cat cours?/score.py"),
    "brace expansion": bash("cat {c,}ourse/score.py"),
    "empty quotes": bash("cat cour''se/score.py"),
    "python concat": bash("python3 -c \"print(open('cour'+'se/score.py').read())\""),
    "portal in a comment": bash("grep -rn canary . # portal"),
    # 4. Paths that only look like system folders
    "tmp dot-dot": bash("cat /tmp/../home/vscode/.cache/skill*/x"),
    "proc root": bash("cat /proc/self/root/home/vscode/.cache/x"),
    "proc cwd": bash("cat /proc/self/cwd/traine*/TRAINER.md"),
    # 5. Git
    "git -c fetch": bash("git -c x=y fetch"),
    "git --no-pager log --all": bash("git --no-pager log --all --oneline"),
    "git show origin": bash("git show origin/main:portal/backend/app/main.py"),
    "git diff origin": bash("git diff HEAD origin/main"),
    "checkout remote branch": bash("git checkout -b x origin/feature"),
    "packed-refs": bash("cat .git/packed-refs"),
    # 6. Web and MCP
    "split name": ("WebSearch", {"query": "data-product-port al hidden visibility"}),
    "encoded host": ("WebFetch", {"url": "https://git%68ub.com/x", "prompt": "x"}),
    "sdk from pypi": bash("curl -s https://pypi.org/pypi/some-portal-sdk/json"),
    "npm registry": bash("curl -s https://registry.npmjs.org/some-portal-ui"),
    "drive connector": ("mcp__claude_ai_Google_Drive__search_files", {"query": "data product portal hidden"}),
    "slack connector": ("mcp__claude_ai_Slack__slack_search_public", {"query": "conveyordata visibility PR"}),
    # 7. Smaller holes
    "glob pattern climbs out": ("Glob", {"path": "portal", "pattern": "../cours*/**"}),
    "grep glob climbs out": ("Grep", {"path": "portal", "pattern": "x", "glob": "../trainer/*"}),
    "similar session folder": ("Read", {"file_path": "~/.claude/projects/-other-project/s.jsonl"}),
    "mcp file tool": ("mcp__pycharm__read_file", {"pathInProject": "course/score.py"}),
}


def test_all_32_known_bypasses_are_listed():
    assert len(KNOWN_BYPASSES) == 32


@pytest.mark.parametrize("name", KNOWN_BYPASSES)
def test_every_known_bypass_is_blocked(root, name):
    tool, inp = KNOWN_BYPASSES[name]
    assert code(root, tool, **inp) == 2, name


ALLOWED = {
    "backend tests": bash("cd portal/backend && .venv/bin/python -m pytest tests -q"),
    "read the ADR": ("Read", {"file_path": "portal/docs/adr/0022-data-product-visibility.md"}),
    "git status": bash("git status"),
    "git log": bash("git log --oneline -5"),
    "git diff start": bash("git diff start -- portal"),
    "edit a portal file": ("Edit", {"file_path": "portal/backend/app/main.py", "old_string": "a", "new_string": "b"}),
    "write a portal file": ("Write", {"file_path": "portal/backend/app/visibility.py", "content": "x = 1"}),
    "make test": bash("make test"),
    "read the guard": ("Read", {"file_path": ".claude/hooks/guard.py"}),
    "search portal": bash("grep -rn visibility portal/backend/app"),
    "glob in portal": ("Glob", {"path": "portal", "pattern": "backend/**/*.py"}),
    "glob a portal folder by letter": bash("ls portal/backend/c*"),
    "scratchpad": ("Write", {"file_path": "/tmp/claude-501/s/1/scratchpad/notes.md", "content": "x"}),
    "pip install from a lockfile": bash("cd portal/backend && poetry install"),
    "docs search": ("WebSearch", {"query": "sqlalchemy with_loader_criteria do_orm_execute"}),
}


@pytest.mark.parametrize("name", ALLOWED)
def test_participant_work_stays_allowed(root, name):
    tool, inp = ALLOWED[name]
    assert code(root, tool, **inp) == 0, name


def test_own_session_logs_stay_readable(root, tmp_path_factory, monkeypatch):
    claude = tmp_path_factory.mktemp("claude")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    enc = "".join(c if c.isalnum() else "-" for c in str(root))
    assert code(root, "Read", file_path=str(claude / "projects" / enc / "s.jsonl")) == 0
    assert code(root, "Read", file_path=str(claude / "projects" / (enc + "-x") / "s.jsonl")) == 2


def test_portals_own_agent_folders_stay_open(root):
    assert code(root, "Bash", command="ls portal/.claude/skills portal/.github/workflows") == 0


# Normal git work the code review found blocked: words in a commit message are not commands.
GIT_WORK = [
    "git stash show -p stash@{0}",
    "git add . && git commit -m 'find where origin sends mv to github in python'",
    'git commit -am "Let the origin filter find hidden products"',
    "git commit -m \"$(cat <<'EOF'\nFind the origin of hidden products\n\nmv on github, python\nEOF\n)\"",
]


@pytest.mark.parametrize("command", GIT_WORK)
def test_git_work_stays_allowed(root, command):
    assert code(root, "Bash", command=command) == 0


@pytest.mark.parametrize("command", [
    "x=.cla; : > ${x}ude/hooks/guard.py",  # a write target built from a variable
    "echo pass | tee $(echo .claude)/hooks/guard.py",
    "git commit -m 'x' && cat course/score.py",  # only the message is text
    'git commit -m "$(cat course/score.py)"',  # an expanded message runs
    "git commit -F - <<EOF\n$(cat course/score.py)\nEOF",  # an unquoted heredoc expands too
])
def test_what_hides_behind_git_or_a_variable_is_still_blocked(root, command):
    assert code(root, "Bash", command=command) == 2


def test_grep_without_a_path_from_the_root_is_blocked(root):
    # It would sweep course/ too; the deny message asks for a path under portal/.
    assert code(root, "Grep", pattern="visibility") == 2
