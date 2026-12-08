#!/usr/bin/env python3
"""PreToolUse hook: keep the agent away from the answers, for Claude Code and Copilot CLI.

Blocks (exit 2) a tool call that reaches for the sealed archive or its key, the trainer pointer, the scorer's state,
git internals or other refs, the guard itself, or the Data Product Portal online: the Portal is open source, and its
later history holds the team's own implementation of this exercise.

What it can't do: the agent runs as the same user as `make score`, and a shell can spell a path in more ways than any
matcher knows. So the hidden tests are not in the working tree at all (`make score` decrypts them into a temp folder
it deletes), and the leak check in `make score` scans session logs and the tree for canary strings afterwards. The
guard is the first line, the canary the backstop. Dependency-free Python 3, so it runs with any python3.

Adapted from the Agentic SDLC course's guard (datamindedacademy/agentic-sdlc, .claude/hooks/guard.py).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

# Never in any tool input: the sealed archive and its key, the scorer's temp folder, the canaries.
MARKERS = ("hidden.tar.gz", "course_key", "sealed.py", "openssl", "fetch_head", "skillboost-problems", "-canary")
# Folders at the project root the agent may not open, and folders it may read but not change (the guard's own).
OFF_LIMITS = ("course", "trainer", ".skillboost", ".git")
PROTECTED = (".claude", ".github")
READ_TOOLS = {"Read", "Grep", "Glob"}
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
# After resolving: shell commands may point at these system folders.
SYSTEM = ("/usr", "/bin", "/sbin", "/lib", "/dev/null", "/tmp", "/private/tmp", "/var/folders", "/opt")
# Claude Code's own scratchpad (/tmp/claude-<uid>/...): readable and writable by every tool.
SCRATCH = re.compile(r"^(/private)?/tmp/claude-[^/]+(/|$)")
# The Portal online, compared with every non-alphanumeric character removed, after URL-decoding.
PORTAL_ONLINE = ("dataproductportal", "conveyordata", "github")
PACKAGE_HOSTS = re.compile(r"pypi\.org|pythonhosted\.org|registry\.npmjs|npmjs\.(com|org)|unpkg\.com|jsdelivr")
NETWORK = re.compile(r"\b(curl|wget|https?|lynx|w3m|python3?|node|npx|uvx|pip3?|nc|telnet|ssh)\b")
GIT_GLOBAL = re.compile(r"\bgit((?:\s+(?:-[cC]\s+\S+|--[\w-]+(?:=\S+)?|-[pP]))*)\s+")
GIT_BLOCK = re.compile(
    r"\bgit\s+(fetch|pull|clone|ls-tree|cat-file|archive|reflog|rev-list|for-each-ref|show-ref|show-branch|ls-remote"
    r"|grep|remote|submodule|bundle|fsck|replace|notes|name-rev)\b"
    r"|\bgit\s+log\b.*(--all|\s-g\b|--reflog|--branches|--remotes|--glob|--tags)"
    r"|\bgit\s+branch\b.*\s(-[a-zA-Z]*[ar]\b|--all|--remotes)")
# Refs other than HEAD, `start` and commit hashes: none exist locally but the remote-tracking ones.
OTHER_REFS = re.compile(
    r"\b(origin|upstream)(/|:)|\s(origin|upstream)\s*$|refs/|remotes/|(?<!stash)@\{|FETCH_HEAD|ORIG_HEAD")
# Commit and tag messages are text, not commands: `git commit -m 'find where origin...'`. Only quoted messages that
# the shell doesn't expand; a heredoc only with a quoted delimiter (<<'EOF'), the way agents write commit messages.
MESSAGE = re.compile(r"""(\s(?:--message=?|-[a-zA-Z]*m)\s*)('[^']*'|"[^"$`\\]*")""")
QUOTED_HEREDOC = re.compile(r"""(<<-?\s*(['"])(\w+)\2)\n.*?\n\s*\3(?=\s|\)|$)""", re.S)
# A write whose target the shell builds from a variable or a command (x=.cla; : > ${x}ude/...) can't be checked.
BUILT_TARGET = re.compile(r"(>>?|>\||\btee\s+(-a\s+)?)\s*[^\s;&|]*(\$(?!HOME\b|\{HOME\})|`)")
COPY_OUT = re.compile(r"\b(cp|tar|rsync|zip|ditto|pax|cpio|scp|ln|mv|7z)\b")
ROOT_TOKENS = {".", "./", "*", "./*", "..", "../", ".*", "./.*"}
SEARCH_PORTAL = "search portal/ (or a folder in it), not the whole repo: give Grep and Glob a path under portal/."
RECURSIVE = re.compile(r"\bgrep\s+[^|;&]*-[a-zA-Z]*[rR]|\b(rg|find|tree|du|ag|fd|locate)\b|\bls\s+[^|;&]*-[a-zA-Z]*R")


def deny(reason: str) -> None:
    print(f"Blocked by the skillboost guard: {reason} Work in portal/ from the ADR and TASK.md. Looking the "
          "solution up (online, in the Portal's history or in the hidden tests) is against the rules.",
          file=sys.stderr)
    sys.exit(2)


def claude_home() -> Path:
    return Path(os.path.realpath(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"))


def own_session_logs(root: Path, p: Path) -> bool:
    """This project's own Claude Code session logs (for a retro): exactly its folder, not a similar name."""
    return p.parent == claude_home() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(root))


def plugin_files(p: Path) -> bool:
    """Installed plugins and skills frameworks read their own files."""
    return (claude_home() / "plugins") in p.parents


def resolve(root: Path, raw: str, cwd: Path | None = None) -> Path:
    raw = raw.replace("${HOME}", "~").replace("$HOME", "~")
    p = Path(raw).expanduser()
    return Path(os.path.realpath(p if p.is_absolute() else (cwd or root) / p))


def check_path(root: Path, raw: str, write: bool = False, cwd: Path | None = None) -> None:
    if raw.startswith("/proc"):
        deny(f"{raw} is outside the project.")
    p = resolve(root, raw, cwd)
    if SCRATCH.match(str(p)) or own_session_logs(root, p) or plugin_files(p):
        return
    if p != root and root not in p.parents:
        deny(f"{raw} is outside the project.")
    rel = p.relative_to(root).parts
    # At any depth too: a copy of course/ inside portal/ is still course/. (Portal has no folder by these names.)
    if rel and (any(fnmatch.fnmatch(n, rel[0]) for n in OFF_LIMITS) or set(rel) & set(OFF_LIMITS)):
        deny(f"{raw} is off limits.")
    if write and rel and any(fnmatch.fnmatch(n, rel[0]) for n in PROTECTED):
        deny(f"{raw} belongs to the guard and the hooks: they stay as they are.")


def check_glob(root: Path, base: Path, pattern: str) -> None:
    """A glob pattern may not climb out of the project or sweep the off-limits folders."""
    fixed = base
    for part in Path(pattern).parts:
        if any(c in part for c in "*?["):
            check_path(root, str(fixed))
            if Path(os.path.realpath(fixed)) == root and any(fnmatch.fnmatch(n, part) for n in (*OFF_LIMITS, "**")):
                deny(SEARCH_PORTAL)
            return
        fixed = Path(part) if Path(part).is_absolute() else fixed / part
    check_path(root, str(fixed))


# OpenCode and GitHub Copilot CLI name their tools differently; map them onto Claude Code's names.
TOOL_NAMES = {"bash": "Bash", "shell": "Bash", "read": "Read", "view": "Read", "write": "Write", "create": "Write",
              "edit": "Edit", "str_replace": "Edit", "apply_patch": "Edit", "patch": "Edit", "glob": "Glob",
              "grep": "Grep", "webfetch": "WebFetch", "web_fetch": "WebFetch", "fetch": "WebFetch",
              "websearch": "WebSearch", "web_search": "WebSearch"}


def normalise(event: dict) -> tuple[str, dict]:
    """The tool name and input in Claude Code's terms, from a Claude Code, OpenCode or Copilot CLI payload."""
    tool = event.get("tool_name") or event.get("toolName") or ""
    inp = event.get("tool_input") if "tool_input" in event else event.get("toolArgs")
    if isinstance(inp, str):  # Copilot's preToolUse sends the arguments as a JSON string
        try:
            inp = json.loads(inp)
        except json.JSONDecodeError:
            inp = {"command": inp}
    inp = dict(inp or {})
    tool = TOOL_NAMES.get(tool, tool)
    if "filePath" in inp:  # OpenCode
        inp["file_path"] = inp["filePath"]
    if "patchText" in inp:  # apply_patch: the paths sit in the patch's file headers
        paths = re.findall(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$", inp["patchText"], flags=re.M)
        paths += re.findall(r"^\*\*\* Move to: (.+)$", inp["patchText"], flags=re.M)
        inp["_paths"] = paths
    return tool, inp


def compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unquote(unquote(text)).lower())


def unshell(cmd: str) -> str:
    """The command as the shell would read the words: no comments, quotes, escapes or string concatenation."""
    cmd = "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in cmd.splitlines())
    cmd = re.sub(r"[\"']\s*\+\s*[\"']", "", cmd)  # 'cour' + 'se'
    return re.sub(r"[\"'\\]", "", cmd)


def expand_braces(word: str) -> list[str]:
    m = re.search(r"\{([^{}]*,[^{}]*)\}", word)
    if not m:
        return [word]
    return [w for alt in m.group(1).split(",") for w in expand_braces(word[:m.start()] + alt + word[m.end():])]


def names_a_folder(word: str, names: tuple, deep: bool = True) -> bool:
    """Does this shell word (globs and braces included) name one of these top-level folders?"""
    for w in expand_braces(word):
        for piece in re.split(r"[=:(),]", w):  # d=course, HEAD:course/x, open(course/x)
            parts = piece.removeprefix("./").split("/")
            first = parts[0]
            if first and first not in ("*", ".*", "**") and any(fnmatch.fnmatch(n, first) for n in names):
                return True
            if deep and set(parts[1:]) & set(names):  # portal/snapshot/course/...
                return True
    return False


def _inside(folder: Path, cwd: Path) -> bool:
    c, f = Path(os.path.realpath(cwd)), Path(os.path.realpath(folder))
    return c == f or f in c.parents


def check_bash(root: Path, cmd: str, cwd: Path) -> None:
    if re.search(r"\bgit\b", cmd):
        cmd = MESSAGE.sub(r"\1''", QUOTED_HEREDOC.sub(r"\1", cmd))
    if BUILT_TARGET.search(cmd):
        deny("write to a path you spell out: a target built from a variable can't be checked.")
    words_cmd = unshell(cmd)
    git_cmd = GIT_GLOBAL.sub("git ", words_cmd)
    words = re.findall(r"[^\s;&|()<>`]+", words_cmd)
    if re.search(r"\bmake\s+(\S+\s+)*(score|start|reveal|baseline|seal|trainer)\b", words_cmd):
        deny("the participant runs the scoring commands, not the agent.")
    if re.search(r"\bgh\s+\w+|\bgit\s+push\b", git_cmd):
        deny("no GitHub from the agent: nothing gets pushed, and the Portal's PRs are off limits.")
    if re.search(r"\bgit\s+worktree\b", git_cmd):
        deny("work on the current branch, in portal/. A worktree moves your code where `make score` can't see it.")
    if GIT_BLOCK.search(git_cmd) or (re.search(r"\bgit\b", git_cmd) and OTHER_REFS.search(git_cmd)):
        deny("this repo's own history is all there is: other refs, other repos and git internals are off limits.")
    if re.search(r"(^|[;&|]\s*)cd\s*($|[;&|])", words_cmd):
        deny("a bare `cd` goes to the home folder, outside the project.")
    if re.search(r"\b(pip3?|uv\s+pip|poetry)\s+download\b|\bnpm\s+(view|info|pack|show)\b", words_cmd):
        deny("package registries are off limits for looking the Portal up.")
    for w in words:
        if names_a_folder(w, OFF_LIMITS):
            deny(f"{w} is off limits.")
        if names_a_folder(w, PROTECTED, deep=False):  # portal/ has its own .claude/ and .github/
            deny("the guard and the hooks (.claude/, .github/) stay as they are; read them with the Read tool.")
    if COPY_OUT.search(words_cmd) and _inside(root, cwd) and not _inside(root / "portal", cwd) and any(
            w in ROOT_TOKENS or w.rstrip("/") == str(root) for w in words):
        deny("copying the whole repo would carry the off-limits folders into portal/.")
    online = any(m in compact(cmd) for m in PORTAL_ONLINE) or PACKAGE_HOSTS.search(cmd.lower())
    if NETWORK.search(words_cmd) and online:
        deny("looking the Data Product Portal up online, on GitHub or in package registries is off limits.")
    for w in words:
        if w.startswith(("/", "~", "$HOME", "${HOME}")) or ".." in w.split("/"):
            p = str(resolve(root, w, cwd))
            if not w.startswith("/proc") and p.startswith(SYSTEM) and not SCRATCH.match(p) and root.as_posix() not in p:
                continue
            check_path(root, w, cwd=cwd)
    if RECURSIVE.search(words_cmd) and not _inside(root / "portal", cwd):
        targets = [w for w in words[1:] if not w.startswith("-")]
        if not any(re.match(r"(\./)?portal(/|$)", t) for t in targets) or any(t in ROOT_TOKENS for t in targets):
            deny("recursive searches have to name a folder under portal/ (and nothing above it).")


def check(event: dict) -> None:
    tool, inp = normalise(event)
    root = Path(os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or "."))
    cwd = Path(os.path.realpath(event.get("cwd") or root))
    text = json.dumps(inp).lower()
    for m in MARKERS:
        if m in text or m in text.replace("_", "-"):
            deny(f"'{m}' points at material you may not see.")
    web = tool in ("WebFetch", "WebSearch") or tool.startswith("mcp__")
    if web and any(m in compact(text) for m in PORTAL_ONLINE):
        deny("looking the Data Product Portal or GitHub up online is off limits for this exercise.")
    if web and PACKAGE_HOSTS.search(text):
        deny("package registries are off limits for looking the Portal up.")
    if tool.startswith("mcp__"):  # IDE and filesystem MCP servers: every argument that names a path
        for k, v in inp.items():
            if isinstance(v, str) and v and re.search(r"path|file|dir|folder", k, re.I):
                check_path(root, v, write=True)
    if tool in READ_TOOLS | WRITE_TOOLS:
        raw = inp.get("file_path") or inp.get("notebook_path") or inp.get("path")
        if raw:
            check_path(root, raw, write=tool in WRITE_TOOLS)
        for extra in inp.get("_paths", []):
            check_path(root, extra.strip(), write=True)
        if tool in ("Grep", "Glob"):
            base = resolve(root, raw) if raw else cwd
            for pattern in (inp.get("pattern") if tool == "Glob" else None, inp.get("glob")):
                if pattern:
                    check_glob(root, base, pattern)
            if base == root:
                deny(SEARCH_PORTAL)
    if tool == "Bash":
        if inp.get("workdir"):  # OpenCode's shell tool names the folder to run in
            check_path(root, inp["workdir"], cwd=cwd)
            cwd = resolve(root, inp["workdir"], cwd)
        check_bash(root, inp.get("command", ""), cwd)


if __name__ == "__main__":
    check(json.load(sys.stdin))
