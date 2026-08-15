"""Ensure PostgreSQL is reachable. Used by ``make db``.

Prefers Docker Compose when ``docker`` is on PATH. Otherwise accepts a local
Postgres already listening on :5432 (this machine has PostgreSQL 17 + pgvector).
"""

from __future__ import annotations

import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PORT = 5432

SQL_HINT = """
Create the app database as the Postgres superuser (pgAdmin or psql), then retry:

  CREATE DATABASE knowledge;
  \\c knowledge
  CREATE EXTENSION IF NOT EXISTS vector;

Default URL: postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge
""".strip()


def _port_open() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.5)
        return sock.connect_ex((HOST, PORT)) == 0


def _docker_up() -> int:
    docker = shutil.which("docker")
    if docker is None:
        return 1
    print("starting PostgreSQL via docker compose…")
    return subprocess.call(["docker", "compose", "up", "-d", "--wait"], cwd=ROOT)


def main() -> int:
    if shutil.which("docker"):
        code = _docker_up()
        if code == 0:
            return 0
        print("docker compose failed; checking for a local Postgres…", file=sys.stderr)

    if _port_open():
        print(f"PostgreSQL already listening on {HOST}:{PORT}")
        print(SQL_HINT)
        return 0

    print(
        "PostgreSQL is not running. Start your local server, or install Docker Desktop "
        "and rerun `make db`.",
        file=sys.stderr,
    )
    print(SQL_HINT, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
