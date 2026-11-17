#!/bin/bash
# Runs on the server through Session Manager: fetches the keys, then runs the worker and gatebot.
#   remote.sh <rounds> <asr-model> [<asr-model> ...]
set -uo pipefail
export HOME=/root PATH=/root/.local/bin:$PATH PYTHONIOENCODING=utf-8

rounds=$1; shift
cd /opt/avatar
aws ssm get-parameter --region eu-north-1 --name /avatar/cpu-test/env --with-decryption \
  --query Parameter.Value --output text | tr -d '\r' > .env.local
chmod 600 .env.local

command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
cd services/agent
uv sync --quiet || exit 1

for asr in "$@"; do
  echo "=== $asr"
  log=/opt/avatar/worker-${asr##*/}.log
  ASR_PROVIDER=$asr .venv/bin/python -m avatar_agent.worker start > "$log" 2>&1 &
  worker=$!
  for _ in $(seq 1 90); do grep -q 'registered worker' "$log" && break; sleep 1; done
  # About 60 s per round of 5 turns; 400 s flat cut a 10-round gate run short.
  timeout $((rounds * 90 + 120)) .venv/bin/python -u -W ignore ../../tools/gatebot/run.py \
    --audio ../../tools/gatebot/audio --rounds "$rounds" 2>&1 | grep -v AUDIO_CAPTURE | cut -c1-170
  kill "$worker"; wait "$worker" 2>/dev/null
  echo "worker warnings: $(grep -c '"level": "WARNING"' "$log"), errors: $(grep -c '"level": "ERROR"' "$log")"
  # The log stays on the stopped server's disk, so show what the errors were.
  grep '"level": "ERROR"' "$log" | cut -c1-300 | head -5
done
