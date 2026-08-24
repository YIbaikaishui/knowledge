"""Count lines of code for the project. Used by ``make count``.

Reports the total backend (``src/app/`` + ``package/src/`` Python) and frontend
(``web/src/`` Vue/TS) line counts. Only meaningful (non-empty, non-comment)
lines count; binaries, caches, vendored deps and build artifacts are excluded.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Directories never counted: virtualenvs, caches, vendored deps, build output.
EXCLUDE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "dist-ssr",
    "build",
    "htmlcov",
    "eggs",
}

# Extension -> predicate selecting "meaningful" lines (whitespace/comments dropped).
EXT_MAP = {
    ".py": lambda s: bool(s) and not s.startswith(("#", '"""', "'''")),
    ".ts": bool,
    ".tsx": bool,
    ".vue": bool,
    ".js": bool,
    ".jsx": bool,
    ".css": bool,
    ".scss": bool,
    ".html": bool,
}

# Lines always skipped regardless of extension (shebang / encoding / reference markers).
_SKIP_RE = re.compile(r"^\s*(#!|# -\*-|# coding[:=])")


def _iter_files(root: Path):
    for path in root.rglob("*"):
        if path.is_file() and path.suffix in EXT_MAP:
            if any(part in EXCLUDE_DIRS for part in path.parts):
                continue
            yield path


def _count_file(path: Path) -> int:
    predicate = EXT_MAP.get(path.suffix)
    if predicate is None:
        return 0
    total = 0
    try:
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = raw.strip()
            if not stripped or _SKIP_RE.search(raw):
                continue
            if predicate(stripped):
                total += 1
    except OSError:
        return 0
    return total


def count_dir(root: Path) -> int:
    return sum(_count_file(path) for path in _iter_files(root))


def main() -> int:
    backend = count_dir(ROOT / "src" / "app") + count_dir(ROOT / "package" / "src")
    frontend = count_dir(ROOT / "web" / "src")
    print(f"backend:  {backend} lines")
    print(f"frontend: {frontend} lines")
    print(f"total:    {backend + frontend} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
