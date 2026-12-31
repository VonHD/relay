#!/bin/bash
# Used by the workflow in the jobs that hold the key. These jobs never run or check out anything from a task.
set -euo pipefail
umask 077
at="$RUNNER_TEMP/relay"
mkdir -p "$at"
printf '%s\n' "$RELAY_DEPLOY_KEY" > "$at/key"
unset RELAY_DEPLOY_KEY
ssh-keygen -y -P '' -f "$at/key" >/dev/null || { echo "::error::RELAY_DEPLOY_KEY is damaged or has a passphrase. Make a new key without one (docs/setup.md)."; exit 1; }
curl -fsS --retry 3 -H @- https://api.github.com/meta <<<"Authorization: Bearer $GITHUB_TOKEN" | python3 -c 'import json,sys; [print("github.com", k) for k in json.load(sys.stdin)["ssh_keys"]]' > "$at/known_hosts"
export RELAY_ATTEMPT="$GITHUB_RUN_ATTEMPT" RELAY_DIR="$at/ledger.git" RELAY_REMOTE="git@github.com:$GITHUB_REPOSITORY.git"
export GIT_SSH_COMMAND="ssh -i $at/key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$at/known_hosts"
exec python3 -m relay.github "$1" "$GITHUB_EVENT_PATH"
