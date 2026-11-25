#!/bin/bash
# Deploys the live agent worker to LiveKit Cloud's agent hosting (serverless: billed per agent
# session minute; on the free plan it sleeps when idle and wakes in 10 to 20 s). Run from the repo root:
#   infra/livekit-agent/deploy.sh          # first run creates the agent in eu-central; later runs deploy
#   infra/livekit-agent/deploy.sh status   # or: logs, secrets (names only)
# The build context is assembled in a temp folder from committed files, so nothing else in the repo
# (renders, Blender files, .env.local) is uploaded. LiveKit injects its own URL and keys; only the
# other keys the worker reads go up as secrets, from .env.local through a temp file, never printed.
set -euo pipefail

REGION=eu-central
HERE=infra/livekit-agent
# VOICE_URL and VOICE_TOKEN: our own speech GPU for Luganda and Swahili (infra/modal/voice_app.py).
SECRET_KEYS="SUPABASE_URL SUPABASE_SECRET_KEY LLM_CHAIN GROQ_API_KEY GEMINI_API_KEY GEMINI_MODEL SUNBIRD_KEY VOICE_URL VOICE_TOKEN"
LK=${LK:-lk}

# The CLI reads the project's URL and keys from these; set them here without echoing.
eval "$(python - <<'EOF'
import shlex
for line in open(".env.local", encoding="utf-8").read().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = (s.strip() for s in line.split("=", 1))
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
            print(f"export {k}={shlex.quote(v)}")
EOF
)"

if [ "${1:-}" = "status" ] || [ "${1:-}" = "logs" ] || [ "${1:-}" = "secrets" ]; then
  cd "$HERE" && exec "$LK" agent "$1" --yes
fi

CTX=$(mktemp -d)
SECRETS=$(mktemp)
trap 'rm -rf "$CTX" "$SECRETS"' EXIT
git ls-files -z services/agent avatar-assets/scripts/blender/lib avatar-assets/specs \
  | grep -zv -e '/tests/' -e '\.md$' | xargs -0 tar --force-local -cf - | tar -xf - -C "$CTX"
cp "$HERE/Dockerfile" "$CTX/Dockerfile"
# lk only accepts a folder with a Python or Node project at its root; the build uses services/agent.
cp services/agent/pyproject.toml services/agent/uv.lock "$CTX/"
printf '**/__pycache__\n**/.venv\n**/.pytest_cache\n' > "$CTX/.dockerignore"
[ -f "$HERE/livekit.toml" ] && cp "$HERE/livekit.toml" "$CTX/livekit.toml"

python - "$SECRETS" $SECRET_KEYS <<'EOF'
import sys
out, keys = sys.argv[1], sys.argv[2:]
values = {}
for line in open(".env.local", encoding="utf-8").read().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = (s.strip() for s in line.split("=", 1))
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if k in keys:
            values[k] = v
missing = [k for k in keys if not values.get(k)]
if missing:
    sys.exit("missing in .env.local: " + ", ".join(missing))
open(out, "w", encoding="utf-8", newline="\n").write("".join(f"{k}={values[k]}\n" for k in keys))
EOF

cd "$CTX"
if [ -f livekit.toml ]; then
  "$LK" agent update-secrets --secrets-file "$SECRETS" --overwrite --yes
  "$LK" agent deploy --yes
else
  "$LK" agent create --region "$REGION" --secrets-file "$SECRETS" --no-default-attributes --yes
  # Keep the agent's ID for later deploys (no secrets in it).
  cp livekit.toml "$OLDPWD/$HERE/livekit.toml"
fi
echo "deployed from $(git -C "$OLDPWD" rev-parse --short HEAD) (plus uncommitted edits to the files above, if any)"
