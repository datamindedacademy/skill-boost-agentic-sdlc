# Can you beat the Portal team?

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/datamindedacademy/skill-boost-agentic-sdlc?quickstart=1)
[![Open in Dev Containers](https://img.shields.io/static/v1?label=Dev%20Containers&message=Open&color=blue&logo=visualstudiocode)](https://vscode.dev/redirect?url=vscode://ms-vscode-remote.remote-containers/cloneInVolume?url=https://github.com/datamindedacademy/skill-boost-agentic-sdlc)

In August 2026 the Data Product Portal team decided how data products can be hidden (ADR 0022). Their first
implementation landed two days later. The fixes for what it missed took until December.

You start where they started: Portal at the commit of that ADR. You get about 60 minutes, any agent and any
framework, and you stay in the loop. Hidden tests, written from the bugs that actually shipped, score how far you
get.

## 1. Set up (about 10 minutes)

**Codespaces (easiest).** Click **Open in GitHub Codespaces** at the top (or Code > Codespaces > Create codespace on main). Setup runs by itself: Postgres, the backend
venv, the frontend packages, Claude Code and Copilot CLI.

**Locally, with Docker.** Click **Open in Dev Containers** at the top (VS Code clones the repo into a container volume), or open your clone in VS Code and choose *Reopen in Container* (Dev Containers extension), or
run `npx @devcontainers/cli up --workspace-folder .`. Port 5432 already taken on your laptop? Start with
`POSTGRES_PORT=55432`.

**Locally, without a container.** Python 3.13, uv, Node 22 and Docker: `make setup`, then `make db`.

Check it works:

```bash
make test        # Portal's backend suite: about 800 tests, all green, about a minute
```

Then log in to your agent: `claude` (Claude Code) or `copilot` (Copilot CLI). Start it **from the repository root**:
that's where the guard loads. Outside the devcontainer, Copilot CLI asks whether you trust the folder: say yes, or
it skips the repo's hooks and runs without the guard.

## Pick your lever: skills frameworks

Change one lever at a time: the harness (Claude Code, Copilot CLI, OpenCode or your own), the model, or the skills framework. Install a
framework for this project only, from the repository root. Each one puts you at different decision points.

| Framework | Install (Claude Code) | Where you decide |
|---|---|---|
| None (plain agent, plan mode) | nothing | whenever you stop it |
| [Matt Pocock's skills](https://github.com/mattpocock/skills) | `claude plugin install mattpocock-skills@claude-plugins-official --scope project`, then `/setup-matt-pocock-skills` | `/grill-me` interviews you until every decision is made; review before commit |
| [Superpowers](https://github.com/obra/superpowers) | `claude plugin install superpowers@claude-plugins-official --scope project` | you sign off the design, say "go", then review between tasks |
| [Elephant-goldfish](https://github.com/google/elephant-goldfish-model) | `claude plugin marketplace add google/elephant-goldfish-model --scope project` and `claude plugin install egm@egm --scope project` | see its README |
| [pstack](https://github.com/cursor/plugins) | `claude plugin marketplace add cursor/plugins --scope project` and `claude plugin install pstack@cursor-plugins --scope project` | see its README |
| [Arête](https://github.com/jesgarram/arete) | `claude plugin marketplace add jesgarram/arete --scope project` and `claude plugin install arete@arete-marketplace --scope project` | see its README |
| [Spec Kit](https://github.com/github/spec-kit) | `uv tool install specify-cli`, then `specify init . --integration claude` | you review the spec, plan and tasks after each `/speckit-*` step |
| [GSD Core](https://github.com/open-gsd/gsd-core) | `npx @opengsd/gsd-core@latest` | you discuss decisions before the plan and verify what was built |
| [BMAD Method](https://docs.bmad-method.org) | see its docs (`/bmad setup`) | you approve the plan before code; heavy for 60 minutes |

Copilot CLI: most of these ship as skills too; check each README for the Copilot install line. Kiro (AWS) has its own
spec flow (requirements, design, tasks) but is a separate IDE/CLI, so it isn't scored here.

## 2. The task

Read [`TASK.md`](TASK.md) and the ADR it points to,
[`portal/docs/adr/0022-data-product-visibility.md`](portal/docs/adr/0022-data-product-visibility.md). When you're
ready to start, start the clock:

```bash
make start
```

## 3. Rules

- **You stay in the loop.** The agent proposes, you decide. Plan, review, push back, test. Watching it run alone is
  not the exercise.
- **Any framework.** Plain Claude Code or Copilot CLI, plan mode, your own skills, subagents: your call.
- **Any harness.** Claude Code, Copilot CLI and OpenCode run the guard (OpenCode through `.opencode/plugins/`).
  Anything else (Codex, Cursor, Gemini CLI, pi, ...) is fine too, on your honour: the guard can't stop it, `make score`
  can't read its sessions for leaks, and the cost column stays empty. Say what you used: `make score HARNESS=codex`.
- **No looking it up.** The Portal is open source and its later history holds the answer: no GitHub, no web search
  about the Portal, no peeking in `course/`, `trainer/` or the hidden tests. The guard blocks your agent from these,
  and `make score` checks the session logs afterwards. Rows with a leak are marked on the board.
- **Keep Portal's own tests green.** Change them only where the behaviour has to change.

## 4. Score

Run it yourself, in a terminal next to your agent's (your agent may not):

```bash
make score       # as often as you like; the last one counts
```

Exit your agent before the score that counts (`/exit` in Claude Code, `/exit` or Ctrl+D in Copilot CLI): Claude
Code writes its cost when the session ends, so a score taken while it runs shows no cost.

It prints:

- **hidden backend tests**: the headline, as a percentage, with a bar per group. The test names stay hidden.
- **Portal suite**: green, or RED with what failed.
- **size and quality**: lines changed since `start` (code, tests and frontend apart), and the erosion and verbosity
  of the backend files you touched (SlopCodeBench's `scb-check`; lower is
  better).
- **one board line**, in `BOARD.md` and `board.csv`, with your harness, model and minutes, plus the cost: dollars
  at API prices for Claude Code, premium requests for Copilot CLI. Paste it where the trainer asks.

The frontend counts separately: at the end, show the trainer in the running app that you can set a product hidden when you create it, that the product shows it is hidden, and that someone who may not see it doesn't find it in the list.

To see the app, run `make run` and open port 3000: in a Codespace from the Ports tab, locally at http://localhost:3000.
There is no login: you start as Jane, and **Switch user** in the user menu (top right) lets you be someone else. The API
docs (Swagger) are at `/api/docs` on the same port. After a backend change, stop it (Ctrl-C) and run it again. The sample
data stays between runs; `make run RESET=1` loads it fresh.

At the end, `make reveal` shows which real bug each group stands for and which tests you missed.

## Credits

`portal/` is [Data Product Portal](https://github.com/conveyordata/data-product-portal) by Conveyor and its
contributors, Apache-2.0 (see `LICENSE` and `NOTICE`). The scoring, guard and sealed tests come from Data Minded's
Agentic SDLC course.
