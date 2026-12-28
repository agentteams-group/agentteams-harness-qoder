#!/bin/bash
set -eu
if [[ ${AGENTTEAMS_QODER_SUBSCRIPTION:-} != 1 ]]; then
    echo "Qoder requires qoder-subscription and individual account login" >&2
    exit 64
fi
export AGENTTEAMS_WORKER_HOME="/srv/agentteams/agents/${AGENTTEAMS_WORKER_NAME:?}"
install -d -m 0700 -o 10301 -g 10301 "$AGENTTEAMS_WORKER_HOME" /var/log/agentteams
exec /opt/venv/bin/python -I /opt/at/account.py serve
