# Agent rules for this exercise

You're helping a participant of a timed exercise: implement hidden data products in Data Product Portal, the
copy in `portal/`. The task is `TASK.md` and `portal/docs/adr/0022-data-product-visibility.md`. Portal's own rules
for agents are in `portal/AGENTS.md` (and `portal/backend/AGENTS.md`, `portal/frontend/AGENTS.md`): follow them.

## Off limits

The point is to see what you and the participant build from the ADR. Looking the answer up is cheating, so don't:

- look up Data Product Portal online: its GitHub repo, pull requests, issues, releases, docs site, SDK packages or
  forks. The Portal team already built this feature there. No `gh`, no web search or fetch about the Portal.
- open `course/`, `trainer/`, `.skillboost/` or the sealed archive, or decrypt it: it holds the hidden tests and the
  answer key.
- change `.claude/` or `.github/` at the repo root (the guard and its hooks). Portal's own `portal/.github` is fine.
- read other git refs or history beyond this repo's own commits (`git fetch`, `git log --all`, other branches).
- run `make score`, `make start` or `make reveal`: the participant runs those.

A guard (`.claude/hooks/guard.py`, also hooked into Copilot CLI by `.github/hooks/guard.json`) blocks these. If it
blocks something you need for the task, say so to the participant instead of working around it. `make score` also
checks the session logs and the working tree for anything that got through, and flags a changed guard.

## Working here

- Start the agent from the repository root, so the guard loads. Work in `portal/`.
- The participant is in the loop: propose, then let them decide. Ask when the ADR or TASK.md leaves a choice open.
- Backend: `portal/backend`, Python 3.13, Poetry venv in `portal/backend/.venv`. Run the tests with `make test`, or
  one file with `cd portal/backend && .venv/bin/python -m pytest tests/path/test_x.py -q`. Postgres runs on
  localhost:5432.
- Keep Portal's fixtures, factories and table names: other tests build on them.
- Commit on the current branch. Don't push.
