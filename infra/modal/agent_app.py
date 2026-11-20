"""The live agent worker (services/agent) hosted on Modal: one always-on CPU container.

Not in use: Aaron chose LiveKit Cloud's agent hosting on 2026-11-20 (infra/livekit-agent), which
bills per conversation minute instead of around the clock. Never deployed; its secret was deleted.

    cd infra/modal
    uv run python agent_app.py secret          # copy the worker's keys from .env.local to the Modal secret
    uv run modal deploy agent_app.py           # start (or update) the hosted worker
    uv run modal run agent_app.py::status      # is the worker process up?
    uv run modal app stop avatar-agent         # stop it, and its cost

A LiveKit worker connects out to LiveKit and waits for jobs, so it needs no web endpoint, only a
process that stays up. `min_containers=1` keeps one container running; `@modal.enter` starts the
worker in it and a watchdog exits the container if the worker dies, so Modal starts a new one.
`max_containers=1`: one worker takes several conversations at once (LiveKit balances by load).
On stop, the worker gets SIGTERM and drains live conversations first.

Dependencies come from services/agent/uv.lock, the same versions as the local worker. Only the
keys it reads go to Modal (see SECRET_KEYS); the database password and other keys stay local.
"""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[2] if modal.is_local() else Path("/app")
AGENT = ROOT / "services" / "agent"
# worker.py loads <repo>/.env.local from parents[4] of itself; keep the same depth so the path
# exists (the file does not, so the Modal secret's environment is all it reads).
REMOTE_AGENT = "/app/services/agent"
SECRET = "avatar-agent"
SECRET_KEYS = ["LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "SUPABASE_URL", "SUPABASE_SECRET_KEY",
               "LLM_CHAIN", "GROQ_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL"]
WORKER = ["python", "-m", "avatar_agent.worker"]

image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_sync(uv_project_dir=str(AGENT), frozen=True)
    .env({"PYTHONPATH": f"{REMOTE_AGENT}/src", "PYTHONUNBUFFERED": "1"})
    .add_local_dir(AGENT / "src", f"{REMOTE_AGENT}/src", copy=True, ignore=["**/__pycache__/**"])
    # visemes.py imports the shared lip-sync rules (plain Python) and reads specs/phonemes.yaml, at
    # the same paths relative to the repo as here.
    .add_local_dir(ROOT / "avatar-assets" / "scripts" / "blender" / "lib", "/app/avatar-assets/scripts/blender/lib",
                   copy=True, ignore=["**/__pycache__/**"])
    .add_local_dir(ROOT / "avatar-assets" / "specs", "/app/avatar-assets/specs", copy=True)
    # Model files the plugins fetch on first use (Silero VAD), baked in so a new container is ready at once.
    .run_commands(f"cd {REMOTE_AGENT} && python -m avatar_agent.worker download-files")
)

app = modal.App("avatar-agent", image=image)


@app.cls(secrets=[modal.Secret.from_name(SECRET)], cpu=1.0, memory=2048, min_containers=1, max_containers=1, region="eu",
         timeout=24 * 3600)
class Worker:
    @modal.enter()
    def start(self) -> None:
        self.stopping = False
        self.proc = subprocess.Popen([*WORKER, "start"], cwd=REMOTE_AGENT)
        self.started = time.time()
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self) -> None:
        code = self.proc.wait()
        if self.stopping:
            return
        print(f"agent worker exited with {code}; exiting the container so Modal starts a new one", flush=True)
        os._exit(1)

    @modal.method()
    def status(self) -> dict:
        return {"running": self.proc.poll() is None, "pid": self.proc.pid, "uptime_s": round(time.time() - self.started)}

    @modal.exit()
    def stop(self) -> None:
        self.stopping = True
        self.proc.terminate()  # SIGTERM: LiveKit drains live conversations before it exits
        try:
            self.proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@app.local_entrypoint()
def status(wait: int = 0):
    """With --wait N, asks again after N seconds (a first test run: is the worker still up?)."""
    print("AGENT_STATUS", Worker().status.remote(), flush=True)
    if wait:
        time.sleep(wait)
        print("AGENT_STATUS", Worker().status.remote(), flush=True)


def push_secret() -> None:
    """Writes SECRET_KEYS from the repo's .env.local to the Modal secret. Values are never printed."""
    import json
    import tempfile

    values = {}
    for line in (ROOT / ".env.local").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            if k.strip() in SECRET_KEYS:
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":  # quoted, as python-dotenv reads it
                    v = v[1:-1]
                values[k.strip()] = v
    missing = [k for k in SECRET_KEYS if not values.get(k)]
    if missing:
        raise SystemExit(f"missing in .env.local: {', '.join(missing)}")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "agent.json"
        source.write_text(json.dumps(values), encoding="utf-8")
        run = subprocess.run(["modal", "secret", "create", SECRET, "--from-json", str(source), "--force"],
                             capture_output=True, text=True)
    print(f"AGENT_SECRET {SECRET}: {len(values)} keys ({', '.join(values)}), exit {run.returncode}")
    if run.returncode:
        raise SystemExit(run.stderr[-500:])


if __name__ == "__main__" and sys.argv[1:] == ["secret"]:
    push_secret()
