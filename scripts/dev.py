"""Start API + Vite together. Used by ``make dev``."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ensure_env(example: Path, dest: Path) -> None:
    pg_url = "DATABASE_URL=postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge"
    if not dest.exists():
        if not example.exists():
            return
        dest.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"created {dest.relative_to(ROOT)} from {example.name}")
        return
    text = dest.read_text(encoding="utf-8")
    if "sqlite" not in text.lower():
        return
    lines = [
        pg_url if line.startswith("DATABASE_URL=") else line
        for line in text.splitlines()
        if not line.startswith("TEST_DATABASE_URL=")
    ]
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"updated {dest.relative_to(ROOT)} to PostgreSQL")


def spawn(args: list[str]) -> subprocess.Popen[bytes]:
    env = os.environ.copy()
    env["UV_DEFAULT_INDEX"] = "https://pypi.org/simple"
    kwargs: dict[str, object] = {"cwd": ROOT, "env": env}
    if os.name == "nt":
        kwargs["shell"] = True
        return subprocess.Popen(subprocess.list2cmdline(args), **kwargs)
    executable = shutil.which(args[0])
    if executable is None:
        raise FileNotFoundError(f"command not found: {args[0]}")
    return subprocess.Popen([executable, *args[1:]], **kwargs)


def terminate(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        proc.kill()


def main() -> int:
    ensure_env(ROOT / ".env.example", ROOT / ".env")
    ensure_env(ROOT / "web" / ".env.example", ROOT / "web" / ".env")
    if "--env-only" in sys.argv:
        return 0

    print("API  http://localhost:8000")
    print("Web  http://localhost:5173")
    print("Ctrl+C 停止前后端\n")

    api = spawn(
        [
            "uv",
            "run",
            "--default-index",
            "https://pypi.org/simple",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            "src",
            "--reload",
            "--port",
            "8000",
        ]
    )
    web = spawn(["pnpm", "--dir", "web", "dev"])
    procs = [api, web]

    def handle_stop(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, handle_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_stop)

    try:
        while True:
            for proc in procs:
                code = proc.poll()
                if code is not None:
                    print(f"process exited with {code}")
                    return code or 1
            time.sleep(0.4)
    except KeyboardInterrupt:
        print("\nstopping…")
        return 0
    finally:
        for proc in procs:
            terminate(proc)


if __name__ == "__main__":
    sys.exit(main())
