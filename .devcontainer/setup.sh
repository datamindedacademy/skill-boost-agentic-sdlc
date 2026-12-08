#!/usr/bin/env bash
# Runs once, when the container is created. Every step runs even if an earlier one fails, and the summary at the
# end names what failed. Versions are pinned so every participant gets the same setup.
set -u
cd "$(dirname "$0")/.."

failed=()
step() {
  echo "==> $1"
  shift
  "$@" || failed+=("$*")
}

# The workspace is mounted from the host: let git (used by make score) trust it.
git config --global --get-all safe.directory | grep -qxF "$PWD" || git config --global --add safe.directory "$PWD"

# Single ref: participants never need the remote-tracking refs (origin/*), and they are the only other refs an agent
# could read. main and the start tag stay; the remote stays configured, so a `git pull` the trainer asks for works.
git for-each-ref --format='%(refname)' refs/remotes | while read -r ref; do git update-ref -d "$ref"; done

step "backend (poetry, python 3.13) and frontend (npm ci)" make setup
step "claude code and copilot cli" npm install -g @anthropic-ai/claude-code@2.1.337 @github/copilot@1.0.122
# Copilot CLI only loads the repo's hooks (the guard) in a folder it trusts: trust the workspace up front.
if [ ! -f ~/.copilot/config.json ]; then
  mkdir -p ~/.copilot && printf '{"trustedFolders": ["%s"]}\n' "$PWD" > ~/.copilot/config.json
fi
uvx scb-check==0.1.3 --version >/dev/null 2>&1 || echo "scb-check warm-up failed (make score retries it)"

if [ ${#failed[@]} -gt 0 ]; then
  echo
  echo "These setup steps failed; rerun them by hand:"
  printf '  %s\n' "${failed[@]}"
  exit 1
fi
echo
echo "Setup done. Check with: make test   (Portal's backend suite, ~1 minute)"
echo "Then log in to your agent (claude, or copilot) and run: make start"
