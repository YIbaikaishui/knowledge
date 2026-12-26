"""Offline tests for the incremental sync CLI (fake transport, no network, no DB)."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app import sync_cli
from app.sync_cli import (
    MAX_FILE_BYTES,
    ApiError,
    ConfigError,
    KnowledgeClient,
    ScannedFile,
    build_payload,
    format_human,
    main,
    normalize_extensions,
    plan_batches,
    scan_directory,
)

SCRIPT = Path(sync_cli.__file__).resolve()
API_KEY = "kb_unit_test_key_123456"


@dataclass
class Call:
    method: str
    url: str
    headers: dict[str, str]
    body: Any
    timeout: float


class FakeTransport:
    """Scripted replacement for the urllib transport; records every request."""

    def __init__(self, responder: Any) -> None:
        self.responder = responder
        self.calls: list[Call] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        body = json.loads(data.decode("utf-8")) if data else None
        self.calls.append(Call(method, url, dict(headers), body, timeout))
        result = self.responder(method, url, body)
        if isinstance(result, Exception):
            raise result
        status, payload = result
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        return status, raw


def sync_responder(*, library_id: int = 1) -> Any:
    """Default API behaviour: GET /libraries plus a deterministic sync response."""

    def respond(method: str, url: str, body: Any) -> tuple[int, Any]:
        if method == "GET" and url.endswith("/libraries"):
            return 200, [{"id": 7, "name": "Docs"}, {"id": 3, "name": "Other"}]
        if method == "POST" and url.endswith("/documents/sync"):
            files = body.get("files", [])
            results = [
                {
                    "source_path": item["source_path"],
                    "action": "added",
                    "document_id": index + 1,
                    "title": item["title"],
                    "content_hash": f"hash-{index}",
                }
                for index, item in enumerate(files)
            ]
            counts = {"added": len(files), "updated": 0, "skipped": 0, "pruned": 0}
            if body.get("prune"):
                results.append(
                    {
                        "source_path": "old.md",
                        "action": "pruned",
                        "document_id": 99,
                        "title": "old.md",
                        "content_hash": "hash-old",
                    }
                )
                counts["pruned"] = 1
            return 200, {
                "library_id": body.get("library_id", library_id),
                "dry_run": body.get("dry_run", False),
                **counts,
                "results": results,
            }
        return 404, {"detail": "not found"}

    return respond


def run_cli(
    argv: list[str],
    transport: FakeTransport,
    *,
    env: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    import io

    out = io.StringIO()
    err = io.StringIO()
    code = main(argv, env=env or {}, stdout=out, stderr=err, transport=transport)
    return code, out.getvalue(), err.getvalue()


def write(root: Path, rel: str, content: str | bytes = "body") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


# --------------------------------------------------------------------- scanning


def test_scan_directory_filters_and_returns_posix_relative_paths(tmp_path: Path) -> None:
    write(tmp_path, "README.MD", "Root readme.")
    write(tmp_path, "docs/guide.md", "Guide.")
    write(tmp_path, "docs/sub/notes.txt", "Notes.")
    write(tmp_path, "data/config.json", "{}")
    write(tmp_path, "data/table.csv", "a,b\n1,2\n")
    write(tmp_path, "docs/extra.markdown", "Extra.")
    write(tmp_path, "script.py", "print('ignored extension')")
    write(tmp_path, "docs/image.png", b"\x89PNG")
    # Directories that must always be skipped.
    for skipped_dir in (
        ".git",
        "node_modules/pkg",
        ".venv/lib",
        "dist",
        "build",
        "src/__pycache__",
        ".hidden",
        "docs/.cache",
    ):
        write(tmp_path, f"{skipped_dir}/ignored.md", "must not be uploaded")
    # Hidden files are skipped too.
    write(tmp_path, "docs/.secret.md", "must not be uploaded")
    # Files skipped with a warning.
    write(tmp_path, "docs/big.md", "x" * (MAX_FILE_BYTES + 1))
    write(tmp_path, "docs/binary.md", b"abc\x00def")
    write(tmp_path, "docs/bad-utf8.md", b"\xff\xfe\xfa")
    write(tmp_path, "docs/empty.md", "  \n\t ")

    files, warnings = scan_directory(tmp_path)
    paths = [item.source_path for item in files]
    assert paths == [
        "README.MD",
        "data/config.json",
        "data/table.csv",
        "docs/extra.markdown",
        "docs/guide.md",
        "docs/sub/notes.txt",
    ]
    assert paths == sorted(paths)
    assert all("\\" not in path for path in paths)
    assert all(not path.startswith("/") for path in paths)
    assert all(".." not in path.split("/") for path in paths)
    assert all(item.title == item.source_path for item in files)
    assert str(tmp_path) not in json.dumps(paths)
    assert all("must not be uploaded" not in item.content for item in files)

    joined = "\n".join(warnings)
    assert "docs/big.md" in joined and "2 MB" in joined
    assert "docs/binary.md" in joined and "binary" in joined
    assert "docs/bad-utf8.md" in joined and "UTF-8" in joined
    assert "docs/empty.md" in joined and "empty" in joined


def test_scan_directory_accepts_utf8_bom_and_preserves_text(tmp_path: Path) -> None:
    write(tmp_path, "docs/bom.md", "\ufeff# Title\n正文内容\n".encode("utf-8"))
    files, warnings = scan_directory(tmp_path)
    assert warnings == []
    assert len(files) == 1
    assert files[0].content.startswith("# Title")
    assert files[0].content_bytes == len("# Title\n正文内容".encode())


def test_scan_directory_ignore_patterns_and_custom_extensions(tmp_path: Path) -> None:
    write(tmp_path, "docs/a.md", "a")
    write(tmp_path, "docs/b.txt", "b")
    write(tmp_path, "docs/drafts/draft.md", "draft")
    write(tmp_path, "docs/keep.log", "log")
    write(tmp_path, "src/code.py", "print(1)")
    write(tmp_path, "src/notes.md", "notes")
    write(tmp_path, "tmp/x.md", "tmp")

    files, warnings = scan_directory(
        tmp_path,
        extensions=normalize_extensions(["md,py"]),
        ignore=["drafts", "*.log", "tmp/", "./docs/a.md"],
    )
    assert warnings == []
    assert [item.source_path for item in files] == ["src/code.py", "src/notes.md"]


def test_normalize_extensions_and_plan_batches() -> None:
    assert normalize_extensions(None) == (".txt", ".md", ".markdown", ".json", ".csv")
    assert normalize_extensions([".MD, txt", "md"]) == (".md", ".txt")
    assert normalize_extensions(["markdown"]) == (".markdown",)
    with pytest.raises(ConfigError):
        normalize_extensions(["bad/ext"])
    with pytest.raises(ConfigError):
        normalize_extensions([" , "])

    def scanned(count: int, size: int = 5) -> list[ScannedFile]:
        return [
            ScannedFile(f"f{index}.md", f"f{index}.md", "x" * size, size) for index in range(count)
        ]

    assert [len(batch) for batch in plan_batches(scanned(5), max_files=2)] == [2, 2, 1]
    sized = [
        ScannedFile("a.md", "a.md", "x" * 6, 6),
        ScannedFile("b.md", "b.md", "x" * 6, 6),
        ScannedFile("c.md", "c.md", "x" * 4, 4),
    ]
    assert [
        [item.source_path for item in batch] for batch in plan_batches(sized, max_bytes=10)
    ] == [
        ["a.md"],
        ["b.md", "c.md"],
    ]
    assert plan_batches([]) == []


def test_build_payload_never_contains_absolute_paths(tmp_path: Path) -> None:
    write(tmp_path, "docs/nested/a.md", "Alpha.")
    files, _ = scan_directory(tmp_path)
    payload = build_payload(files, library_id=5, dry_run=True)
    serialized = json.dumps(payload, ensure_ascii=False)
    assert str(tmp_path) not in serialized
    assert tmp_path.as_posix() not in serialized
    assert "\\\\" not in serialized
    assert payload == {
        "files": [
            {"source_path": "docs/nested/a.md", "title": "docs/nested/a.md", "content": "Alpha."}
        ],
        "prune": False,
        "dry_run": True,
        "library_id": 5,
    }
    assert "library_id" not in build_payload(files)
    assert "manifest" not in payload
    pruned_payload = build_payload([], prune=True, manifest=["docs/nested/a.md"])
    assert pruned_payload["manifest"] == ["docs/nested/a.md"]

    for bad in ("/etc/passwd", "C:/Windows/notes.md", "../escape.md"):
        with pytest.raises(ConfigError):
            build_payload([ScannedFile(bad, bad, "x", 1)])
        with pytest.raises(ConfigError):
            build_payload([], manifest=[bad])


# --------------------------------------------------------------------- requests


def test_main_dry_run_and_prune_request_assembly(tmp_path: Path) -> None:
    write(tmp_path, "docs/b.md", "Beta.")
    write(tmp_path, "docs/a.md", "Alpha.")
    transport = FakeTransport(sync_responder())

    code, out, err = run_cli(
        [str(tmp_path), "--dry-run", "--prune", "--api-key", "kb_cli_key", "--library", "Docs"],
        transport,
    )

    assert code == 0, err
    assert err == ""
    assert transport.calls[0].method == "GET"
    assert transport.calls[0].url == "http://localhost:8000/libraries"
    assert transport.calls[0].headers["X-API-Key"] == "kb_cli_key"
    assert "Authorization" not in transport.calls[0].headers

    sync_calls = [call for call in transport.calls if call.method == "POST"]
    assert len(sync_calls) == 2
    first, second = sync_calls
    assert first.url == "http://localhost:8000/documents/sync"
    assert first.headers["X-API-Key"] == "kb_cli_key"
    assert first.headers["Content-Type"].startswith("application/json")
    assert first.body["library_id"] == 7
    assert first.body["dry_run"] is True
    assert first.body["prune"] is False
    assert [item["source_path"] for item in first.body["files"]] == ["docs/a.md", "docs/b.md"]
    assert all(item["title"] == item["source_path"] for item in first.body["files"])
    assert str(tmp_path) not in json.dumps(first.body)
    # prune is only sent as a final empty-files request with the full manifest,
    # so earlier batches are never mistaken for deleted files.
    assert second.body == {
        "files": [],
        "prune": True,
        "dry_run": True,
        "library_id": 7,
        "manifest": ["docs/a.md", "docs/b.md"],
    }

    assert "+ docs/a.md" in out
    assert "+ docs/b.md" in out
    assert "- old.md" in out
    assert "library 7 (dry-run): added=2 updated=0 skipped=0 pruned=1" in out


def test_main_numeric_library_json_output_and_bearer_auth(tmp_path: Path) -> None:
    write(tmp_path, "docs/a.md", "Alpha.")
    write(tmp_path, "docs/big.md", "x" * (MAX_FILE_BYTES + 1))
    transport = FakeTransport(sync_responder())

    code, out, err = run_cli(
        [str(tmp_path), "--json", "--library", "5", "--api-key", "jwt-token"],
        transport,
    )

    assert code == 0, err
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call.url == "http://localhost:8000/documents/sync"
    assert call.headers["Authorization"] == "Bearer jwt-token"
    assert "X-API-Key" not in call.headers
    assert call.body["library_id"] == 5
    assert call.body["dry_run"] is False
    assert call.body["prune"] is False
    assert [item["source_path"] for item in call.body["files"]] == ["docs/a.md"]

    summary = json.loads(out)
    assert summary["library_id"] == 5
    assert summary["dry_run"] is False
    assert (summary["added"], summary["updated"], summary["skipped"], summary["pruned"]) == (
        1,
        0,
        0,
        0,
    )
    assert summary["results"][0]["source_path"] == "docs/a.md"
    assert len(summary["warnings"]) == 1
    assert "docs/big.md" in summary["warnings"][0]
    assert "docs/big.md" in err  # warnings also go to stderr


def test_main_empty_directory_sends_one_request(tmp_path: Path) -> None:
    transport = FakeTransport(sync_responder())
    code, out, err = run_cli([str(tmp_path), "--api-key", API_KEY, "--json"], transport)
    assert code == 0, err
    assert len(transport.calls) == 1
    assert transport.calls[0].body == {"files": [], "prune": False, "dry_run": False}
    summary = json.loads(out)
    assert (summary["added"], summary["updated"], summary["skipped"], summary["pruned"]) == (
        0,
        0,
        0,
        0,
    )
    assert summary["results"] == []

    transport = FakeTransport(sync_responder())
    code, out, err = run_cli([str(tmp_path), "--api-key", API_KEY, "--prune", "--json"], transport)
    assert code == 0, err
    assert len(transport.calls) == 1
    assert transport.calls[0].body["files"] == []
    assert transport.calls[0].body["prune"] is True
    assert transport.calls[0].body["manifest"] == []
    assert json.loads(out)["pruned"] == 1


def test_main_batches_many_files_and_sends_prune_last(tmp_path: Path) -> None:
    for index in range(sync_cli.MAX_BATCH_FILES + 5):
        write(tmp_path, f"docs/{index:03d}.md", f"body {index}")
    transport = FakeTransport(sync_responder(library_id=9))

    code, out, err = run_cli([str(tmp_path), "--api-key", API_KEY, "--prune", "--json"], transport)

    assert code == 0, err
    assert [len(call.body["files"]) for call in transport.calls] == [200, 5, 0]
    assert [call.body["prune"] for call in transport.calls] == [False, False, True]
    assert transport.calls[0].body["dry_run"] is False
    # The first response resolves the default library; later calls echo it.
    assert "library_id" not in transport.calls[0].body
    assert transport.calls[1].body["library_id"] == 9
    assert transport.calls[2].body["library_id"] == 9
    assert transport.calls[2].body["files"] == []
    assert transport.calls[2].body["manifest"] == [f"docs/{index:03d}.md" for index in range(205)]
    assert all("manifest" not in call.body for call in transport.calls[:2])
    summary = json.loads(out)
    assert summary["library_id"] == 9
    assert summary["added"] == 205
    assert summary["pruned"] == 1
    assert len(summary["results"]) == 206


def test_main_splits_batches_by_total_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path, "a.md", "123456")
    write(tmp_path, "b.md", "123456")
    write(tmp_path, "c.md", "1234")
    monkeypatch.setattr(sync_cli, "MAX_BATCH_BYTES", 10)
    transport = FakeTransport(sync_responder())

    code, _, err = run_cli([str(tmp_path), "--api-key", API_KEY, "--json"], transport)

    assert code == 0, err
    assert [[item["source_path"] for item in call.body["files"]] for call in transport.calls] == [
        ["a.md"],
        ["b.md", "c.md"],
    ]


def test_main_uses_environment_defaults_and_timeout(tmp_path: Path) -> None:
    write(tmp_path, "a.md", "Alpha.")
    transport = FakeTransport(sync_responder())
    env = {
        "KNOWLEDGE_API_URL": "https://kb.example.test/",
        "KNOWLEDGE_API_KEY": "kb_from_env",
        "KNOWLEDGE_TIMEOUT_SECONDS": "33",
    }
    code, _, err = run_cli([str(tmp_path)], transport, env=env)
    assert code == 0, err
    call = transport.calls[0]
    assert call.url == "https://kb.example.test/documents/sync"
    assert call.headers["X-API-Key"] == "kb_from_env"
    assert call.timeout == 33.0

    transport = FakeTransport(sync_responder())
    code, _, _ = run_cli(
        [str(tmp_path)], transport, env={**env, "KNOWLEDGE_TIMEOUT_SECONDS": "not-a-number"}
    )
    assert code == 0
    assert transport.calls[0].timeout == sync_cli.DEFAULT_TIMEOUT_SECONDS


def test_unknown_library_name_lists_available_names(tmp_path: Path) -> None:
    write(tmp_path, "a.md", "Alpha.")
    transport = FakeTransport(sync_responder())
    code, out, err = run_cli(
        [str(tmp_path), "--api-key", API_KEY, "--library", "Missing"], transport
    )
    assert code == 2
    assert out == ""
    assert "library not found: Missing" in err
    assert "Docs" in err and "Other" in err
    assert [call.method for call in transport.calls] == ["GET"]


# --------------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("status", "payload", "needle"),
    [
        (401, {"detail": "Invalid or revoked API key"}, "HTTP 401: Invalid or revoked API key"),
        (404, {"detail": "Library not found"}, "HTTP 404: Library not found"),
        (409, {"detail": "embedding dimension 8 does not match"}, "HTTP 409"),
        (413, {"detail": "Batch exceeds the 8 MB sync limit"}, "HTTP 413"),
        (502, {"detail": "embedding request failed"}, "HTTP 502: embedding request failed"),
        (422, {"detail": [{"msg": "Field required"}]}, "Field required"),
    ],
)
def test_main_reports_api_errors_with_exit_code_1(
    tmp_path: Path, status: int, payload: Any, needle: str
) -> None:
    write(tmp_path, "a.md", "Alpha.")

    def respond(method: str, url: str, body: Any) -> tuple[int, Any]:
        return status, payload

    transport = FakeTransport(respond)
    code, out, err = run_cli([str(tmp_path), "--api-key", API_KEY], transport)
    assert code == 1
    assert out == ""
    assert needle in err

    transport = FakeTransport(respond)
    code, out, err = run_cli([str(tmp_path), "--api-key", API_KEY, "--json"], transport)
    assert code == 1
    assert out == ""
    assert json.loads(err)["error"].startswith(f"Knowledge API returned HTTP {status}")


def test_main_reports_network_and_non_json_failures(tmp_path: Path) -> None:
    write(tmp_path, "a.md", "Alpha.")

    def unreachable(method: str, url: str, body: Any) -> Any:
        return ApiError("cannot reach the Knowledge API: connection refused")

    code, out, err = run_cli([str(tmp_path), "--api-key", API_KEY], FakeTransport(unreachable))
    assert code == 1
    assert out == ""
    assert "cannot reach the Knowledge API" in err
    assert "http://localhost:8000" in err

    transport = FakeTransport(lambda method, url, body: (200, b"<html>not json</html>"))
    code, _, err = run_cli([str(tmp_path), "--api-key", API_KEY], transport)
    assert code == 1
    assert "non-JSON" in err

    transport = FakeTransport(lambda method, url, body: (200, ["unexpected"]))
    code, _, err = run_cli([str(tmp_path), "--api-key", API_KEY], transport)
    assert code == 1
    assert "unexpected sync payload" in err


@pytest.mark.parametrize(
    ("argv", "needle"),
    [
        (["--api-key", API_KEY], "directory not found"),
        (["--api-key", API_KEY, "--include-ext", "bad/ext"], "invalid extension"),
        (["--api-key", API_KEY, "--library", "0"], "positive integer"),
    ],
)
def test_main_usage_errors_exit_2(tmp_path: Path, argv: list[str], needle: str) -> None:
    missing = tmp_path / "does-not-exist"
    target = str(missing) if "directory not found" in needle else str(tmp_path)
    transport = FakeTransport(sync_responder())
    code, out, err = run_cli([target, *argv], transport)
    assert code == 2
    assert out == ""
    assert needle in err
    assert transport.calls == []


def test_main_missing_api_key_exits_2(tmp_path: Path) -> None:
    write(tmp_path, "a.md", "Alpha.")
    transport = FakeTransport(sync_responder())
    code, out, err = run_cli([str(tmp_path)], transport, env={})
    assert code == 2
    assert out == ""
    assert "KNOWLEDGE_API_KEY" in err
    assert transport.calls == []


def test_client_requires_api_key_and_formats_human_summary() -> None:
    with pytest.raises(ConfigError):
        KnowledgeClient("http://localhost:8000", "  ")
    text = format_human(
        {
            "library_id": None,
            "dry_run": False,
            "added": 1,
            "updated": 2,
            "skipped": 3,
            "pruned": 4,
            "results": [
                {"source_path": "a.md", "action": "added"},
                {"source_path": "b.md", "action": "updated"},
                {"source_path": "c.md", "action": "skipped"},
                {"source_path": "d.md", "action": "pruned"},
            ],
        }
    )
    assert text.splitlines() == [
        "+ a.md",
        "~ b.md",
        "= c.md",
        "- d.md",
        "library (default): added=1 updated=2 skipped=3 pruned=4",
    ]


def test_cli_runs_as_a_standalone_script() -> None:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "--dry-run" in completed.stdout
    assert "--prune" in completed.stdout
    assert "--include-ext" in completed.stdout
