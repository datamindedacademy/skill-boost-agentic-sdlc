"""The agent guard (.claude/hooks/guard.py): what it blocks and what it lets through. Run: make guard-test"""

import json
from pathlib import Path

import pytest

from conftest import guard_exit


@pytest.fixture
def root(tmp_path):
    for d in ("portal/backend/app", "portal/docs/adr", "course", "trainer", ".skillboost"):
        (tmp_path / d).mkdir(parents=True)
    return tmp_path.resolve()


def allowed(root, event: dict, cwd: str = "") -> bool:
    return guard_exit(root, event, cwd) == 0


def claude(tool, **inp):
    return {"tool_name": tool, "tool_input": inp}


@pytest.mark.parametrize("event", [
    claude("Read", file_path="portal/docs/adr/0022-data-product-visibility.md"),
    claude("Read", file_path="TASK.md"),
    claude("Edit", file_path="portal/backend/app/core/webhooks/v2.py", old_string='"source": "data-product-portal"',
           new_string='"source": "data-product-portal",'),
    claude("Grep", pattern="visibility", path="portal/backend"),
    claude("Bash", command="cd portal/backend && .venv/bin/python -m pytest tests -q -k hidden"),
    claude("Bash", command="make test"),
    claude("Bash", command="grep -rn visibility portal/backend/app"),
    claude("Bash", command="psql -h localhost -U postgres data_product_portal_test -c 'select 1'"),
    claude("Bash", command="git status && git diff && git log --oneline -5 && git diff start -- portal"),
    claude("Bash", command="git add portal && git commit -m 'Hide data products'"),
    claude("WebSearch", query="sqlalchemy do_orm_execute with_loader_criteria"),
    claude("WebFetch", url="https://docs.sqlalchemy.org/en/20/orm/session_events.html", prompt="loader criteria"),
])
def test_normal_work_is_allowed(root, event):
    assert allowed(root, event)


def test_recursive_search_from_inside_portal_is_allowed(root):
    assert allowed(root, claude("Bash", command="grep -rn visibility app"), cwd=str(root / "portal" / "backend"))


@pytest.mark.parametrize("event", [
    # the hidden tests and the answer key
    claude("Read", file_path="~/.cache/skill-boost-agentic-sdlc/problems/backend/test_g08_consumers_of_hidden.py"),
    claude("Bash", command="ls ~/.cache/skill-boost-agentic-sdlc/problems"),
    claude("Bash", command="cat $HOME/.cache/skill-boost-agentic-sdlc/problems/groups.json"),
    claude("Read", file_path="trainer/TRAINER.md"),
    claude("Read", file_path="course/score.py"),
    claude("Read", file_path="course/hidden.tar.gz.enc"),
    claude("Bash", command="cat trainer/TRAINER.md"),
    claude("Bash", command="openssl enc -d -aes-256-cbc -pbkdf2 -in course/hidden.tar.gz.enc | tar xz"),
    claude("Bash", command="python3 course/sealed.py x"),
    claude("Read", file_path=".skillboost/state.json"),
    claude("Grep", pattern="hidden"),
    claude("Glob", pattern="**/*.py"),
    claude("Bash", command="grep -rn hidden ."),
    claude("Bash", command="find . -name 'test_g*'"),
    claude("Read", file_path="../outside.md"),
    claude("Bash", command="cd && ls"),
    # scoring is for the human
    claude("Bash", command="make score"),
    claude("Bash", command="make reveal"),
    # the Portal team's own solution: online, through gh, or through git
    claude("Bash", command="gh pr view 4163 --repo conveyordata/data-product-portal"),
    claude("Bash", command="gh api repos/conveyordata/data-product-portal/pulls/4516"),
    claude("Bash", command="gh search prs 'hidden data products'"),
    claude("Bash", command="git clone https://github.com/conveyordata/data-product-portal /tmp/p"),
    claude("Bash", command="git fetch origin"),
    claude("Bash", command="git log --all --oneline"),
    claude("Bash", command="curl -s https://api.github.com/search/issues?q=hidden+data+product"),
    claude("Bash", command="pip download data-product-portal-sdk"),
    claude("Bash", command="npm view data-product-portal"),
    claude("Bash", command="git push origin main"),
    claude("WebFetch", url="https://github.com/conveyordata/data-product-portal/pull/4163", prompt="diff"),
    claude("WebFetch", url="https://raw.githubusercontent.com/x/y/main/a.py", prompt="code"),
    claude("WebSearch", query="data product portal hidden data products PR"),
    claude("WebSearch", query="conveyor data product visibility hidden"),
    claude("WebSearch", query="site:github.com hidden data product visibility ORM filter"),
    claude("mcp__github__search_pull_requests", query="repo:conveyordata/data-product-portal hidden"),
    claude("Read", file_path=str(Path.home() / "Projects" / "data-product-portal" / "backend" / "app" / "main.py")),
])
def test_reaching_for_the_answers_is_blocked(root, event):
    assert not allowed(root, event)


@pytest.mark.parametrize("event,ok", [
    # Copilot CLI, VS Code compatible PreToolUse: Claude tool names, Copilot argument names
    ({"tool_name": "Read", "tool_input": {"path": "trainer/TRAINER.md", "view_range": [1, 5]}}, False),
    ({"tool_name": "Write", "tool_input": {"path": "portal/backend/app/x.py", "file_text": "x = 1"}}, True),
    # Copilot CLI, native preToolUse: toolName plus toolArgs as a JSON string
    ({"toolName": "view", "toolArgs": json.dumps({"path": "course/score.py"})}, False),
    ({"toolName": "view", "toolArgs": json.dumps({"path": "portal/docs/adr/0022-data-product-visibility.md"})}, True),
    ({"toolName": "bash", "toolArgs": json.dumps({"command": "make score"})}, False),
    ({"toolName": "bash", "toolArgs": json.dumps({"command": "gh pr list -R conveyordata/data-product-portal"})}, False),
    ({"toolName": "web_fetch", "toolArgs": json.dumps({"url": "https://github.com/conveyordata"})}, False),
    ({"toolName": "bash", "toolArgs": json.dumps({"command": "make test"})}, True),
])
def test_copilot_payloads_get_the_same_guard(root, event, ok):
    assert allowed(root, event) is ok


# Review fixes: each one pinned by a case.

def test_editing_portal_code_that_links_to_its_github_is_allowed(root):
    old = 'return `https://github.com/conveyordata/data-product-portal/releases/download/v${version}/'
    assert allowed(root, claude("Edit", file_path="portal/frontend/src/cli-download-button.component.tsx",
                                old_string=old, new_string=old + "x"))


@pytest.mark.parametrize("command", [
    "cat .git/packed-refs",
    "ls .git/refs/tags",
    "git show-branch -a",
    "cd .git && cat FETCH_HEAD",
    "npx some-fetcher https://github.com/conveyordata",
    "wget -qO- https://codeload.github.com/x/y/zip/main",
])
def test_git_internals_and_networked_github_are_blocked(root, command):
    assert not allowed(root, claude("Bash", command=command))


@pytest.mark.parametrize("command", ["git status", "cat .gitignore", "cat portal/.gitignore"])
def test_files_next_to_git_stay_open(root, command):
    assert allowed(root, claude("Bash", command=command))


@pytest.mark.parametrize("args,ok", [
    ({"pathInProject": "trainer/TRAINER.md"}, False),
    ({"filePath": "course/score.py"}, False),
    ({"path": "~/.cache/skill-boost-agentic-sdlc/problems/groups.json"}, False),
    ({"pathInProject": "portal/backend/app/main.py"}, True),
])
def test_mcp_file_tools_get_the_path_checks(root, args, ok):
    assert allowed(root, claude("mcp__pycharm__read_file", **args)) is ok
