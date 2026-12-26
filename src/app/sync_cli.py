#!/usr/bin/env python3
"""Knowledge incremental sync CLI: mirror a directory of docs into a library.

Standard library only (no ``app.*`` imports, no third-party packages), so it can
be run directly from a checkout::

    uv run python src/app/sync_cli.py ./docs --library "My Project" --dry-run

The server compares the SHA-256 of each file's stripped content per
``(library_id, source_path)``: new files are added, changed files re-embedded,
unchanged files skipped with zero embedding calls. ``--prune`` removes synced
documents whose file disappeared (manual documents are never touched). Only
relative POSIX paths are uploaded; absolute local paths never leave the machine.

Environment variables:

- ``KNOWLEDGE_API_URL``          Base URL of the Knowledge API (default ``http://localhost:8000``).
- ``KNOWLEDGE_API_KEY``          ``kb_...`` API key (sent as ``X-API-Key``); any other value is
                                 sent as ``Authorization: Bearer`` (useful for a JWT).
- ``KNOWLEDGE_TIMEOUT_SECONDS``  HTTP timeout in seconds (default ``120``).

Exit codes: ``0`` success, ``1`` API / network error, ``2`` usage or config error.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, TextIO

DEFAULT_API_URL = "http://localhost:8000"
DEFAULT_TIMEOUT_SECONDS = 120.0
DEFAULT_EXTENSIONS = (".txt", ".md", ".markdown", ".json", ".csv")
# Directories that are never synced (hidden directories are skipped as well).
SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "dist", "build", "__pycache__"})
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_BATCH_FILES = 200
MAX_BATCH_BYTES = 8 * 1024 * 1024

EXIT_OK = 0
EXIT_API_ERROR = 1
EXIT_USAGE_ERROR = 2

_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_ACTION_MARKERS = {"added": "+", "updated": "~", "skipped": "=", "pruned": "-"}

# (method, url, headers, body_or_none, timeout) -> (status_code, body_bytes)
Transport = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


class SyncCliError(Exception):
    """Base error for the sync CLI."""


class ConfigError(SyncCliError):
    """Invalid arguments, missing API key, unreadable directory, unknown library."""


class ApiError(SyncCliError):
    """The Knowledge API could not be reached or answered with an error."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ScannedFile:
    """One text file ready to upload. ``source_path`` is always relative POSIX."""

    source_path: str
    title: str
    content: str
    content_bytes: int


# --------------------------------------------------------------------- scanning


def normalize_extensions(values: Sequence[str] | None) -> tuple[str, ...]:
    """Normalize ``--include-ext`` values to lowercase dotted extensions."""
    if not values:
        return DEFAULT_EXTENSIONS
    normalized: list[str] = []
    for raw in values:
        for token in str(raw).split(","):
            item = token.strip().lower()
            if not item:
                continue
            if "/" in item or "\\" in item or " " in item:
                raise ConfigError(f"invalid extension: {token!r}")
            ext = item if item.startswith(".") else f".{item}"
            if len(ext) < 2 or ext == "..":
                raise ConfigError(f"invalid extension: {token!r}")
            if ext not in normalized:
                normalized.append(ext)
    if not normalized:
        raise ConfigError("--include-ext needs at least one extension")
    return tuple(normalized)


def _is_ignored(rel_posix: str, name: str, patterns: Sequence[str]) -> bool:
    for raw in patterns:
        pattern = str(raw).strip().replace("\\", "/").removeprefix("./")
        pattern = pattern.rstrip("/")
        if not pattern:
            continue
        if "/" in pattern:
            if (
                rel_posix == pattern
                or rel_posix.startswith(pattern + "/")
                or fnmatch.fnmatchcase(rel_posix, pattern)
            ):
                return True
        elif fnmatch.fnmatchcase(name, pattern):
            return True
    return False


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _safe_source_path(relative: Path | str) -> str:
    """Convert a path relative to the scan root to a POSIX path, refusing escapes."""
    raw = relative.as_posix() if isinstance(relative, Path) else str(relative)
    if "\\" in raw or "\x00" in raw:
        raise ConfigError("internal error: refusing to upload a non-POSIX path")
    posix = PurePosixPath(raw).as_posix()
    if (
        posix in ("", ".")
        or posix.startswith("/")
        or _DRIVE_RE.match(posix)
        or ".." in PurePosixPath(posix).parts
    ):
        raise ConfigError("internal error: refusing to upload a non-relative path")
    return posix


def scan_directory(
    root: str | os.PathLike[str],
    *,
    extensions: Sequence[str] = DEFAULT_EXTENSIONS,
    ignore: Sequence[str] = (),
) -> tuple[list[ScannedFile], list[str]]:
    """Collect syncable files under ``root``. Returns ``(files, warnings)``.

    Files are sorted by ``source_path``. Hidden directories/files, dependency and
    build directories, symlinks escaping the root, files over 2 MB, binary/NUL
    content, invalid UTF-8, and empty files are skipped; skippable problems become
    warnings instead of aborting the run.
    """
    root_path = Path(root)
    if not root_path.exists() or not root_path.is_dir():
        raise ConfigError(f"directory not found: {root}")
    root_resolved = root_path.resolve()
    ext_set = {ext.lower() for ext in extensions}
    patterns = [str(pattern) for pattern in ignore if str(pattern).strip()]

    files: list[ScannedFile] = []
    warnings: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        current = Path(dirpath)
        rel_dir = current.relative_to(root_path).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir
        kept_dirs: list[str] = []
        for name in sorted(dirnames):
            if name in SKIP_DIRS or name.startswith("."):
                continue
            rel = f"{rel_dir}/{name}" if rel_dir else name
            if _is_ignored(rel, name, patterns):
                continue
            kept_dirs.append(name)
        dirnames[:] = kept_dirs

        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            if os.path.splitext(filename)[1].lower() not in ext_set:
                continue
            rel = f"{rel_dir}/{filename}" if rel_dir else filename
            if _is_ignored(rel, filename, patterns):
                continue
            file_path = current / filename
            try:
                resolved = file_path.resolve()
            except OSError:
                warnings.append(f"skipped {rel}: cannot resolve path")
                continue
            if not _is_within(resolved, root_resolved):
                warnings.append(f"skipped {rel}: symlink points outside the synced directory")
                continue
            if not resolved.is_file():
                continue
            try:
                size = file_path.stat().st_size
            except OSError as exc:
                warnings.append(f"skipped {rel}: cannot read file ({exc})")
                continue
            if size > MAX_FILE_BYTES:
                warnings.append(f"skipped {rel}: exceeds the 2 MB limit")
                continue
            try:
                raw = file_path.read_bytes()
            except OSError as exc:
                warnings.append(f"skipped {rel}: cannot read file ({exc})")
                continue
            if len(raw) > MAX_FILE_BYTES:
                warnings.append(f"skipped {rel}: exceeds the 2 MB limit")
                continue
            if b"\x00" in raw:
                warnings.append(f"skipped {rel}: looks like binary data")
                continue
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                warnings.append(f"skipped {rel}: not valid UTF-8")
                continue
            stripped = text.strip()
            if not stripped:
                warnings.append(f"skipped {rel}: empty file")
                continue
            source_path = _safe_source_path(file_path.relative_to(root_path))
            files.append(
                ScannedFile(
                    source_path=source_path,
                    title=source_path,
                    content=text,
                    content_bytes=len(stripped.encode("utf-8")),
                )
            )

    files.sort(key=lambda item: item.source_path)
    return files, warnings


# --------------------------------------------------------------------- payloads


def plan_batches(
    files: Sequence[ScannedFile],
    *,
    max_files: int | None = None,
    max_bytes: int | None = None,
) -> list[list[ScannedFile]]:
    """Split files into request-sized batches (file count and content bytes)."""
    file_limit = MAX_BATCH_FILES if max_files is None else max_files
    byte_limit = MAX_BATCH_BYTES if max_bytes is None else max_bytes
    batches: list[list[ScannedFile]] = []
    current: list[ScannedFile] = []
    current_bytes = 0
    for item in files:
        if current and (
            len(current) >= file_limit or current_bytes + item.content_bytes > byte_limit
        ):
            batches.append(current)
            current = []
            current_bytes = 0
        current.append(item)
        current_bytes += item.content_bytes
    if current:
        batches.append(current)
    return batches


def build_payload(
    files: Sequence[ScannedFile],
    *,
    library_id: int | None = None,
    prune: bool = False,
    dry_run: bool = False,
    manifest: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Build the ``POST /documents/sync`` JSON body for one batch.

    ``manifest`` is the full list of source paths for the run; it is only needed
    when ``prune`` is true, so a batched upload can prune against the whole repo.
    """
    payload: dict[str, Any] = {
        "files": [
            {
                "source_path": _safe_source_path(item.source_path),
                "title": item.title or item.source_path,
                "content": item.content,
            }
            for item in files
        ],
        "prune": prune,
        "dry_run": dry_run,
    }
    if library_id is not None:
        payload["library_id"] = library_id
    if manifest is not None:
        payload["manifest"] = [_safe_source_path(path) for path in manifest]
    return payload


# --------------------------------------------------------------------- HTTP client


def _extract_detail(raw: bytes, fallback: str) -> str:
    """Pull a readable message out of a FastAPI error response."""
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        text = raw.decode("utf-8", errors="replace").strip()
        return text[:300] if text else fallback
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, str):
            return detail
        if isinstance(detail, list):
            messages = [
                item["msg"]
                for item in detail
                if isinstance(item, dict) and isinstance(item.get("msg"), str)
            ]
            if messages:
                return "; ".join(messages)
    return json.dumps(body, ensure_ascii=False)[:300]


def _urllib_transport(
    method: str, url: str, headers: dict[str, str], data: bytes | None, timeout: float
) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            return status, response.read()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except OSError:
            body = b""
        return int(exc.code), body
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ApiError(f"cannot reach the Knowledge API: {reason}") from exc


class KnowledgeClient:
    """Minimal synchronous client for the two endpoints the sync CLI needs."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: Transport | None = None,
    ) -> None:
        self._base_url = (base_url or DEFAULT_API_URL).rstrip("/")
        self._api_key = (api_key or "").strip()
        if not self._api_key:
            raise ConfigError(
                "KNOWLEDGE_API_KEY is not configured; pass --api-key or set KNOWLEDGE_API_KEY"
            )
        self._timeout = timeout
        self._transport: Transport = transport or _urllib_transport

    def _auth_headers(self) -> dict[str, str]:
        if self._api_key.startswith("kb_"):
            return {"X-API-Key": self._api_key}
        return {"Authorization": f"Bearer {self._api_key}"}

    def request(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> Any:
        headers = {"Accept": "application/json", **self._auth_headers()}
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        url = f"{self._base_url}{path}"
        try:
            status, raw = self._transport(method, url, headers, data, self._timeout)
        except ApiError as exc:
            raise ApiError(f"{exc} ({self._base_url})") from exc
        except OSError as exc:
            raise ApiError(f"cannot reach the Knowledge API at {self._base_url}: {exc}") from exc
        if status >= 400:
            detail = _extract_detail(raw, f"HTTP {status}")
            raise ApiError(f"Knowledge API returned HTTP {status}: {detail}", status_code=status)
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiError("Knowledge API returned a non-JSON response") from exc

    def list_libraries(self) -> list[dict[str, Any]]:
        body = self.request("GET", "/libraries")
        if not isinstance(body, list):
            raise ApiError("Knowledge API returned an unexpected libraries payload")
        return [item for item in body if isinstance(item, dict)]

    def sync(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        body = self.request("POST", "/documents/sync", payload)
        if not isinstance(body, dict):
            raise ApiError("Knowledge API returned an unexpected sync payload")
        return body


def resolve_library_id(client: KnowledgeClient, value: str | None) -> int | None:
    """Resolve ``--library``: digits are an id, anything else is an exact name."""
    raw = (value or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        library_id = int(raw)
        if library_id < 1:
            raise ConfigError("--library id must be a positive integer")
        return library_id
    libraries = client.list_libraries()
    for library in libraries:
        if library.get("name") == raw:
            library_id = library.get("id")
            if isinstance(library_id, int) and not isinstance(library_id, bool):
                return library_id
    names = ", ".join(str(library.get("name")) for library in libraries) or "none"
    raise ConfigError(f"library not found: {raw} (available: {names})")


def run_sync(
    client: KnowledgeClient,
    files: Sequence[ScannedFile],
    *,
    library_id: int | None = None,
    prune: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Upload files in batches and aggregate counts/results.

    ``prune`` is only ever sent on a final request with an empty ``files`` list
    and the full ``manifest`` of source paths, so it is evaluated against the
    whole repository instead of a single batch.
    """
    totals = {"added": 0, "updated": 0, "skipped": 0, "pruned": 0}
    results: list[dict[str, Any]] = []
    resolved_library_id = library_id
    manifest = [item.source_path for item in files]

    def consume(response: dict[str, Any]) -> None:
        nonlocal resolved_library_id
        if resolved_library_id is None:
            returned = response.get("library_id")
            if isinstance(returned, int) and not isinstance(returned, bool):
                resolved_library_id = returned
        for key in totals:
            value = response.get(key, 0)
            if isinstance(value, int) and not isinstance(value, bool):
                totals[key] += value
        items = response.get("results")
        if isinstance(items, list):
            results.extend(item for item in items if isinstance(item, dict))

    batches = plan_batches(files)
    for batch in batches:
        consume(
            client.sync(
                build_payload(batch, library_id=resolved_library_id, prune=False, dry_run=dry_run)
            )
        )
    if prune:
        consume(
            client.sync(
                build_payload(
                    [],
                    library_id=resolved_library_id,
                    prune=True,
                    dry_run=dry_run,
                    manifest=manifest,
                )
            )
        )
    elif not batches:
        consume(
            client.sync(
                build_payload([], library_id=resolved_library_id, prune=False, dry_run=dry_run)
            )
        )

    return {
        "library_id": resolved_library_id,
        "dry_run": dry_run,
        "added": totals["added"],
        "updated": totals["updated"],
        "skipped": totals["skipped"],
        "pruned": totals["pruned"],
        "results": results,
    }


# --------------------------------------------------------------------- output


def format_human(summary: Mapping[str, Any]) -> str:
    lines: list[str] = []
    for item in summary.get("results", []):
        action = str(item.get("action", "?"))
        marker = _ACTION_MARKERS.get(action, "?")
        lines.append(f"{marker} {item.get('source_path', '')}")
    library = summary.get("library_id")
    label = f"library {library}" if library is not None else "library (default)"
    if summary.get("dry_run"):
        label += " (dry-run)"
    lines.append(
        f"{label}: added={summary.get('added', 0)} updated={summary.get('updated', 0)} "
        f"skipped={summary.get('skipped', 0)} pruned={summary.get('pruned', 0)}"
    )
    return "\n".join(lines)


def _report_error(message: str, stream: TextIO, *, as_json: bool) -> None:
    if as_json:
        stream.write(json.dumps({"error": message}, ensure_ascii=False) + "\n")
    else:
        stream.write(f"error: {message}\n")


def _timeout_from_env(env: Mapping[str, str]) -> float:
    raw = str(env.get("KNOWLEDGE_TIMEOUT_SECONDS", "")).strip()
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_TIMEOUT_SECONDS


def _force_utf8(stream: TextIO) -> None:
    reconfigure = getattr(stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", errors="replace", newline="\n")
        except (ValueError, OSError):  # pragma: no cover - exotic stream wrappers
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sync_cli.py",
        description=(
            "Incrementally sync a directory of project docs into a Knowledge library. "
            "Only relative POSIX paths are uploaded; unchanged files cost zero embeddings."
        ),
    )
    parser.add_argument("directory", help="Root directory to scan")
    parser.add_argument(
        "--url",
        default=None,
        help="Knowledge API base URL (default: KNOWLEDGE_API_URL or http://localhost:8000)",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="API key or JWT (default: KNOWLEDGE_API_KEY; kb_... sent as X-API-Key)",
    )
    parser.add_argument(
        "--library",
        default=None,
        help="Library id or exact name (default: the caller's default library)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Return the plan without writing anything"
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="Delete synced documents whose source_path is no longer present",
    )
    parser.add_argument(
        "--json", dest="as_json", action="store_true", help="Print one JSON summary to stdout"
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Glob pattern to skip, relative to the root (repeatable)",
    )
    parser.add_argument(
        "--include-ext",
        action="append",
        default=[],
        metavar="EXT[,EXT...]",
        help="Extensions to include (default: .txt,.md,.markdown,.json,.csv)",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    transport: Transport | None = None,
) -> int:
    env_map: Mapping[str, str] = os.environ if env is None else env
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    if stdout is None:
        _force_utf8(out)
    if stderr is None:
        _force_utf8(err)

    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE_ERROR

    try:
        extensions = normalize_extensions(args.include_ext)
        files, warnings = scan_directory(args.directory, extensions=extensions, ignore=args.ignore)
        for warning in warnings:
            err.write(f"warning: {warning}\n")
        url = (args.url if args.url is not None else env_map.get("KNOWLEDGE_API_URL", "")).strip()
        api_key = args.api_key if args.api_key is not None else env_map.get("KNOWLEDGE_API_KEY", "")
        client = KnowledgeClient(
            url or DEFAULT_API_URL,
            api_key,
            timeout=_timeout_from_env(env_map),
            transport=transport,
        )
        library_id = resolve_library_id(client, args.library)
        summary = run_sync(
            client, files, library_id=library_id, prune=args.prune, dry_run=args.dry_run
        )
    except ConfigError as exc:
        _report_error(str(exc), err, as_json=getattr(args, "as_json", False))
        return EXIT_USAGE_ERROR
    except ApiError as exc:
        _report_error(str(exc), err, as_json=getattr(args, "as_json", False))
        return EXIT_API_ERROR

    if args.as_json:
        payload = {
            "library_id": summary["library_id"],
            "dry_run": summary["dry_run"],
            "added": summary["added"],
            "updated": summary["updated"],
            "skipped": summary["skipped"],
            "pruned": summary["pruned"],
            "results": summary["results"],
            "warnings": warnings,
        }
        out.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        out.write(format_human(summary) + "\n")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
