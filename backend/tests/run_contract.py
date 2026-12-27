"""Run the Node contract suite against a disposable, loopback-only FastAPI server."""

import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx


def wait_until_ready(server):
    deadline = time.monotonic() + 30
    with httpx.Client(timeout=1, trust_env=False) as client:
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise SystemExit(f"Contract server exited before readiness ({server.returncode})")
            try:
                health = client.get("http://127.0.0.1:8765/health")
                if health.status_code == 200 and health.json() == {"status": "ok"}:
                    return
            except httpx.TransportError:
                pass
            time.sleep(0.2)
    raise SystemExit("Contract server readiness timed out")


def run():
    server = subprocess.Popen([sys.executable, str(Path(__file__).with_name("contract_server.py"))])
    try:
        wait_until_ready(server)
        result = subprocess.run(["npm", "--prefix", "../frontend", "run", "test:contract"])
        if server.poll() is not None:
            raise SystemExit(f"Contract server exited during tests ({server.returncode})")
        return result.returncode
    finally:
        if server.poll() is None:
            server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    sys.exit(run())
