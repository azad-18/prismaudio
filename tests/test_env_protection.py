"""Tests for environment-variable protection, secret redaction, access control, and hygiene."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from prismaudio import audio_io
from prismaudio.config import (
    Settings,
    build_safe_subprocess_env,
    get_admin_token,
    get_env_bool,
    get_env_float,
    get_env_int,
    get_env_list,
    is_public_mode,
    redact_secrets,
    sanitize_error,
)
from prismaudio.dag import run_graph
from prismaudio.main import app
from prismaudio.models import GraphNode, GraphSpec
from prismaudio.processors.neural_adapters import DemucsV4Processor
from prismaudio.processors.source import AudioInputProcessor
from prismaudio.registry import ProcessContext, registry

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    s = Settings(
        root_dir=tmp_path,
        data_dir=data_dir,
        uploads_dir=data_dir / "uploads",
        cache_dir=data_dir / "cache",
        recipes_dir=data_dir / "recipes",
        exports_dir=data_dir / "exports",
    )
    for d in (s.data_dir, s.uploads_dir, s.cache_dir, s.recipes_dir, s.exports_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s


# ---------------------------------------------------------------------------
# Subprocess env allowlist & scrubbing
# ---------------------------------------------------------------------------


def test_build_safe_subprocess_env_strips_secrets_and_preserves_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("LANG", "C.UTF-8")
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", "admin-super-secret-value-123")
    monkeypatch.setenv("API_KEY", "api-key-super-secret-456")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret-value-789")
    monkeypatch.setenv("FIREBASE_TOKEN", "firebase-token-value-abc")
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@localhost/db")
    monkeypatch.setenv("MY_CUSTOM_TOKEN", "custom-token-value-xyz")
    monkeypatch.setenv("UNKNOWN_RANDOM_VAR", "should-not-leak")

    safe_env = build_safe_subprocess_env(
        extra_allowed=(
            "PRISMAUDIO_ADMIN_TOKEN",
            "API_KEY",
            "AWS_SECRET_ACCESS_KEY",
            "FIREBASE_TOKEN",
            "DATABASE_URL",
            "MY_CUSTOM_TOKEN",
        ),
        extra={"CUSTOM_RUNTIME_FLAG": "1", "EXTRA_SECRET_TOKEN": "nope"},
    )

    # Safe runtime vars preserved
    assert safe_env.get("PATH") == "/usr/bin:/bin"
    assert safe_env.get("LANG") == "C.UTF-8"

    # Secrets and unknown vars stripped even when passed in extra_allowed
    for forbidden in (
        "PRISMAUDIO_ADMIN_TOKEN",
        "API_KEY",
        "AWS_SECRET_ACCESS_KEY",
        "FIREBASE_TOKEN",
        "DATABASE_URL",
        "MY_CUSTOM_TOKEN",
        "UNKNOWN_RANDOM_VAR",
    ):
        assert forbidden not in safe_env, f"{forbidden} must be stripped from subprocess env"

    # Secret values must not appear anywhere in env values
    combined = "\n".join(safe_env.values())
    for secret_val in (
        "admin-super-secret-value-123",
        "api-key-super-secret-456",
        "aws-secret-value-789",
        "firebase-token-value-abc",
        "postgres://user:pass@localhost/db",
        "custom-token-value-xyz",
        "should-not-leak",
    ):
        assert secret_val not in combined

    # Non-secret explicit extra may be allowed (secret-like extra should still be blocked)
    assert "EXTRA_SECRET_TOKEN" not in safe_env


def test_build_safe_subprocess_env_extra_non_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin")
    env = build_safe_subprocess_env(extra={"OMP_NUM_THREADS": "2"})
    assert env["PATH"] == "/usr/bin"
    assert env["OMP_NUM_THREADS"] == "2"


# ---------------------------------------------------------------------------
# Secret redaction & error sanitization
# ---------------------------------------------------------------------------


def test_redact_secrets_masks_env_values_and_patterns(monkeypatch: pytest.MonkeyPatch) -> None:
    admin_secret = "adm_tok_Zx9QpLmN4vRt8Ws2"
    api_secret = "sk_live_AbCdEfGhIjKlMnOpQrSt"
    db_secret = "postgres://admin:s3cr3tP4ss@db.internal:5432/app"
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", admin_secret)
    monkeypatch.setenv("MY_SERVICE_API_KEY", api_secret)
    monkeypatch.setenv("DATABASE_URL", db_secret)
    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "false")

    raw = (
        f"Auth failed with token {admin_secret}; key={api_secret}; "
        f"db={db_secret}; Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig; "
        "SECRET=superdupersecretvalue; audio rate=44100 Hz ok"
    )
    redacted = redact_secrets(raw)

    assert admin_secret not in redacted
    assert api_secret not in redacted
    assert db_secret not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9.payload.sig" not in redacted
    assert "superdupersecretvalue" not in redacted
    # Unrelated normal text stays intact
    assert "audio rate=44100 Hz ok" in redacted
    assert "Auth failed" in redacted


def test_redact_secrets_preserves_normal_text_without_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PRISMAUDIO_ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "false")
    msg = "Loaded 2.5s stereo track at 44100 Hz (LUFS: -14.2)."
    assert redact_secrets(msg) == msg


def test_sanitize_error_public_vs_private_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "prism_super_secret_token_998877"
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", secret)
    exc = RuntimeError(f"Failed connecting with {secret} at /srv/app/secret.wav")

    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "true")
    pub_msg = sanitize_error(exc, generic="Operation failed.")
    assert pub_msg == "Operation failed."
    assert secret not in pub_msg
    assert "RuntimeError" not in pub_msg

    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "false")
    priv_msg = sanitize_error(exc, generic="Operation failed.")
    assert secret not in priv_msg
    assert "RuntimeError" in priv_msg


# ---------------------------------------------------------------------------
# Typed env parsers & bounds
# ---------------------------------------------------------------------------


def test_env_bool_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_BOOL", raising=False)
    assert get_env_bool("TEST_BOOL", default=False) is False
    assert get_env_bool("TEST_BOOL", default=True) is True

    for val in ("1", "true", "TRUE", " yes ", "on"):
        monkeypatch.setenv("TEST_BOOL", val)
        assert get_env_bool("TEST_BOOL", default=False) is True

    for val in ("0", "false", "FALSE", "no", "off"):
        monkeypatch.setenv("TEST_BOOL", val)
        assert get_env_bool("TEST_BOOL", default=True) is False

    monkeypatch.setenv("TEST_BOOL", "maybe-invalid")
    assert get_env_bool("TEST_BOOL", default=False) is False
    assert get_env_bool("TEST_BOOL", default=True) is True


def test_env_int_and_float_parsers_with_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_INT", "not-an-int")
    assert get_env_int("TEST_INT", 10, minimum=1, maximum=100) == 10

    monkeypatch.setenv("TEST_INT", "-5")
    assert get_env_int("TEST_INT", 10, minimum=1, maximum=100) == 1

    monkeypatch.setenv("TEST_INT", "500")
    assert get_env_int("TEST_INT", 10, minimum=1, maximum=100) == 100

    monkeypatch.setenv("TEST_INT", "42")
    assert get_env_int("TEST_INT", 10, minimum=1, maximum=100) == 42

    monkeypatch.setenv("TEST_FLOAT", "nan")
    assert get_env_float("TEST_FLOAT", 5.0, minimum=0.5, maximum=10.0) == 5.0

    monkeypatch.setenv("TEST_FLOAT", "inf")
    assert get_env_float("TEST_FLOAT", 5.0, minimum=0.5, maximum=10.0) == 5.0

    monkeypatch.setenv("TEST_FLOAT", "invalid")
    assert get_env_float("TEST_FLOAT", 5.0, minimum=0.5, maximum=10.0) == 5.0

    monkeypatch.setenv("TEST_FLOAT", "0.1")
    assert get_env_float("TEST_FLOAT", 5.0, minimum=0.5, maximum=10.0) == 0.5

    monkeypatch.setenv("TEST_FLOAT", "99.9")
    assert get_env_float("TEST_FLOAT", 5.0, minimum=0.5, maximum=10.0) == 10.0

    monkeypatch.setenv("TEST_FLOAT", "3.25")
    assert get_env_float("TEST_FLOAT", 5.0, minimum=0.5, maximum=10.0) == 3.25


def test_env_list_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_LIST", raising=False)
    assert get_env_list("TEST_LIST", ["http://localhost:5173"]) == ["http://localhost:5173"]

    monkeypatch.setenv("TEST_LIST", " ,  , ")
    assert get_env_list("TEST_LIST", ["fallback"]) == ["fallback"]

    monkeypatch.setenv("TEST_LIST", "https://a.example , https://b.example,")
    assert get_env_list("TEST_LIST", ["fallback"]) == ["https://a.example", "https://b.example"]


def test_is_public_mode_and_get_admin_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "true")
    assert is_public_mode() is True
    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "0")
    assert is_public_mode() is False

    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", "  tok_abc  ")
    assert get_admin_token() == "tok_abc"
    monkeypatch.delenv("PRISMAUDIO_ADMIN_TOKEN", raising=False)
    assert get_admin_token() == ""


# ---------------------------------------------------------------------------
# Subprocess call scrubbing in audio_io & neural_adapters
# ---------------------------------------------------------------------------


def test_load_audio_ffmpeg_fallback_passes_scrubbed_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", "secret-ffmpeg-admin-token")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret-aws-key-value")
    monkeypatch.setenv("API_KEY", "secret-api-key-value")

    src = tmp_path / "sample.m4a"
    src.write_bytes(b"fake-m4a")
    calls: list[dict[str, Any]] = []
    dummy_audio = np.zeros((16, 2), dtype=np.float32)
    read_calls = {"n": 0}

    def fake_sf_read(path_str: str, **kwargs: Any):
        read_calls["n"] += 1
        if read_calls["n"] == 1:
            raise RuntimeError("unsupported by soundfile")
        return dummy_audio, 44100

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append({"cmd": cmd, "kwargs": kwargs})
        # Touch the output decoded wav so cleanup works naturally
        Path(cmd[-1]).write_bytes(b"RIFF")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(audio_io.sf, "read", fake_sf_read)
    monkeypatch.setattr(audio_io.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(audio_io.subprocess, "run", fake_run)

    arr, sr = audio_io.load_audio(src)
    assert sr == 44100
    assert arr.shape == (16, 2)
    assert len(calls) == 1
    env = calls[0]["kwargs"].get("env")
    assert isinstance(env, dict), "ffmpeg subprocess.run must pass explicit scrubbed env="
    assert "PRISMAUDIO_ADMIN_TOKEN" not in env
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert "API_KEY" not in env


def test_demucs_processor_passes_scrubbed_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", "secret-demucs-admin-token")
    monkeypatch.setenv("FIREBASE_TOKEN", "secret-firebase-token")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-openai-key")

    settings = _make_settings(tmp_path)
    src_wav = tmp_path / "mix.wav"
    audio = np.zeros((4410, 2), dtype=np.float32)
    sf.write(str(src_wav), audio, 44100)

    calls: list[dict[str, Any]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append({"cmd": cmd, "kwargs": kwargs})
        out_dir = Path(cmd[cmd.index("-o") + 1])
        model = cmd[cmd.index("-n") + 1]
        stem_dir = out_dir / model / src_wav.stem
        stem_dir.mkdir(parents=True, exist_ok=True)
        sf.write(str(stem_dir / "vocals.wav"), audio, 44100)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr("prismaudio.processors.neural_adapters.subprocess.run", fake_run)

    proc = DemucsV4Processor()
    ctx = ProcessContext(node_id="n1", cache_dir=settings.cache_dir, settings=settings, cache_key="demucstest")
    out = proc.run(
        inputs={"audio": {"file_path": str(src_wav)}},
        params={"model": "htdemucs", "shifts": 1},
        ctx=ctx,
    )

    assert "vocals" in out
    assert len(calls) == 1
    env = calls[0]["kwargs"].get("env")
    assert isinstance(env, dict), "Demucs subprocess.run must pass explicit scrubbed env="
    assert "PRISMAUDIO_ADMIN_TOKEN" not in env
    assert "FIREBASE_TOKEN" not in env
    assert "OPENAI_API_KEY" not in env


# ---------------------------------------------------------------------------
# Path traversal protection in AudioInputProcessor
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_id",
    [
        "../../.env",
        "../secret",
        "/etc/passwd",
        "*",
        "foo/bar",
        "foo\\bar",
        ".env",
        "up_1234..wav",
    ],
)
def test_audio_input_blocks_path_traversal(tmp_path: Path, bad_id: str) -> None:
    settings = _make_settings(tmp_path)
    (tmp_path / ".env").write_text("PRISMAUDIO_ADMIN_TOKEN=topsecret\n", encoding="utf-8")
    (settings.uploads_dir / ".env").write_text("PRISMAUDIO_ADMIN_TOKEN=hidden\n", encoding="utf-8")

    proc = AudioInputProcessor()
    ctx = ProcessContext(node_id="src", cache_dir=settings.cache_dir, settings=settings, cache_key="src_bad")
    with pytest.raises((ValueError, FileNotFoundError)):
        proc.run(inputs={}, params={"file_id": bad_id, "target_sr": 44100}, ctx=ctx)


def test_audio_input_allows_valid_uploaded_id(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    file_id = "up_0123456789abcdef"
    wav_path = settings.uploads_dir / f"{file_id}.wav"
    sr = 22050
    t = np.linspace(0, 0.25, int(0.25 * sr), endpoint=False, dtype=np.float32)
    tone = 0.2 * np.sin(2.0 * np.pi * 440.0 * t)
    sf.write(str(wav_path), np.stack([tone, tone], axis=-1), sr)

    proc = AudioInputProcessor()
    ctx = ProcessContext(node_id="src", cache_dir=settings.cache_dir, settings=settings, cache_key="src_ok")
    out = proc.run(inputs={}, params={"file_id": file_id, "target_sr": 22050}, ctx=ctx)
    assert out["audio"].sample_rate == 22050
    assert out["audio"].artifact_id.startswith("src_ok_")


# ---------------------------------------------------------------------------
# FastAPI security, admin token, public mode, error handling & DAG redaction
# ---------------------------------------------------------------------------


def _minimal_graph() -> dict[str, Any]:
    return {
        "id": "env-test-graph",
        "name": "Env Test",
        "nodes": [
            {
                "id": "src",
                "type": "synthetic_demo",
                "params": {"preset": "clean_studio", "duration_sec": 2.0, "sample_rate": 22050},
            }
        ],
        "edges": [],
    }


def test_admin_token_dynamic_and_non_ascii(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRISMAUDIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "false")
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", "dyn-admin-token-42")
    client = TestClient(app)

    graph = _minimal_graph()

    # Non-ASCII X-Admin-Token must return 403 cleanly, never 500.
    # httpx rejects non-ASCII str header values client-side, so send raw
    # UTF-8/latin-1 bytes over the wire and also call the server guard directly.
    from fastapi import HTTPException

    from prismaudio.main import _require_admin_if_public

    with pytest.raises(HTTPException) as exc_info:
        _require_admin_if_public("tökén-🔥")
    assert exc_info.value.status_code == 403

    r_non_ascii_post = client.post(
        "/api/recipes",
        json=graph,
        headers=[(b"x-admin-token", "tökén-🔥".encode())],
    )
    assert r_non_ascii_post.status_code == 403

    r_non_ascii_del = client.delete(
        "/api/cache",
        headers=[(b"x-admin-token", b"\xe9\xe0\xfc")],
    )
    assert r_non_ascii_del.status_code == 403

    # Missing token -> 403
    assert client.post("/api/recipes", json=graph).status_code == 403
    assert client.delete("/api/cache").status_code == 403

    # Wrong token -> 403
    assert (
        client.post("/api/recipes", json=graph, headers={"X-Admin-Token": "wrong"}).status_code == 403
    )
    assert client.delete("/api/cache", headers={"X-Admin-Token": "wrong"}).status_code == 403

    # Exact token -> allowed
    r_ok_post = client.post(
        "/api/recipes", json=graph, headers={"X-Admin-Token": "dyn-admin-token-42"}
    )
    assert r_ok_post.status_code == 200
    assert r_ok_post.json()["saved"] is True

    r_ok_del = client.delete("/api/cache", headers={"X-Admin-Token": "dyn-admin-token-42"})
    assert r_ok_del.status_code == 200
    assert r_ok_del.json()["cleared"] is True


def test_public_mode_disables_mutations_sets_no_store_and_hides_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "public_mode_secret_XYZ987654"
    monkeypatch.setenv("PRISMAUDIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "true")
    monkeypatch.delenv("PRISMAUDIO_ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("MY_API_SECRET", secret)

    client = TestClient(app, raise_server_exceptions=False)

    # Cache-Control: no-store on /api/ responses
    h = client.get("/api/health")
    assert h.status_code == 200
    assert "no-store" in (h.headers.get("cache-control") or "").lower()

    # Unauthenticated mutating endpoints disabled
    r_post = client.post("/api/recipes", json=_minimal_graph())
    assert r_post.status_code == 403
    assert "no-store" in (r_post.headers.get("cache-control") or "").lower()

    r_del = client.delete("/api/cache")
    assert r_del.status_code == 403

    # Upload decode error hides raw exception details
    def boom_load(*args: Any, **kwargs: Any):
        raise RuntimeError(f"decoder crash secret={secret}")

    monkeypatch.setattr("prismaudio.main.load_audio", boom_load)
    r_up = client.post(
        "/api/upload", files={"file": ("bad.wav", b"not-a-valid-wav-payload", "audio/wav")}
    )
    assert r_up.status_code == 400
    assert secret not in r_up.text
    assert "decoder crash" not in r_up.text

    # SSE run-stream hides raw exception details
    def boom_run(*args: Any, **kwargs: Any):
        raise RuntimeError(f"stream boom secret={secret}")

    monkeypatch.setattr("prismaudio.main.run_graph", boom_run)
    r_stream = client.post("/api/graph/run-stream", json=_minimal_graph())
    assert r_stream.status_code == 200
    assert secret not in r_stream.text
    assert "stream boom" not in r_stream.text
    assert "error" in r_stream.text

    # Global exception handler returns generic 500 JSON without secrets or traceback
    r_500 = client.post("/api/graph/run", json=_minimal_graph())
    assert r_500.status_code == 500
    body = r_500.json()
    assert secret not in r_500.text
    assert "stream boom" not in r_500.text
    assert "Traceback" not in r_500.text
    assert body.get("detail")


def test_dag_run_graph_sanitizes_node_exceptions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "dag_node_secret_token_QWE123"
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", secret)
    monkeypatch.setenv("PRISMAUDIO_PUBLIC_MODE", "false")
    settings = _make_settings(tmp_path)

    proc = registry.get("synthetic_demo")
    orig_run = proc.run

    def failing_run(inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext):
        raise RuntimeError(f"Node crashed with token {secret} and Bearer zyxwvutsrqponmlkj")

    monkeypatch.setattr(proc, "run", failing_run)
    events: list[dict[str, Any]] = []
    graph = GraphSpec(
        id="fail-test",
        name="Fail Test",
        nodes=[GraphNode(id="src", type="synthetic_demo", params={})],
        edges=[],
    )
    try:
        result = run_graph(graph, settings=settings, progress_cb=events.append, bypass_cache=True)
    finally:
        monkeypatch.setattr(proc, "run", orig_run)

    assert result.status == "error"
    assert result.error is not None
    assert secret not in result.error
    assert "zyxwvutsrqponmlkj" not in result.error
    assert secret not in result.results["src"].error
    events_json = json.dumps(events)
    assert secret not in events_json
    assert "zyxwvutsrqponmlkj" not in events_json


def test_graph_run_strips_server_file_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRISMAUDIO_DATA_DIR", str(tmp_path / "data"))
    client = TestClient(app)

    r_run = client.post("/api/graph/run", json=_minimal_graph())
    assert r_run.status_code == 200
    assert "file_path" not in r_run.text
    assert str(tmp_path) not in r_run.text

    r_stream = client.post("/api/graph/run-stream", json=_minimal_graph())
    assert r_stream.status_code == 200
    assert "file_path" not in r_stream.text
    assert str(tmp_path) not in r_stream.text


# ---------------------------------------------------------------------------
# Ignore files & git hygiene
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "frontend/.env",
        ".env.local",
        "frontend/.env.local",
        ".env.production",
        "frontend/.env.production",
        "server.pem",
        "certs/private.key",
        "service-account.json",
        "service_account.json",
        "credentials.json",
        "frontend/credentials.json",
    ],
)
def test_gitignore_excludes_sensitive_files(path: str) -> None:
    proc = subprocess.run(
        ["git", "check-ignore", "--no-index", path],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f".gitignore must ignore {path}"


def test_gitignore_allows_env_example() -> None:
    for example in (".env.example", "frontend/.env.example"):
        proc = subprocess.run(
            ["git", "check-ignore", "--no-index", example],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode != 0, f".gitignore should allow {example}"


@pytest.mark.parametrize("ignore_file", [".dockerignore", ".gcloudignore"])
def test_container_and_cloud_ignore_files_cover_secrets(ignore_file: str) -> None:
    text = (REPO_ROOT / ignore_file).read_text(encoding="utf-8")
    lines = {line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")}
    assert ".env" in lines
    assert ".env.*" in lines
    assert "**/.env" in lines
    assert "**/.env.*" in lines
    assert any(".pem" in ln for ln in lines)
    assert any(".key" in ln for ln in lines)
    assert any("credentials" in ln for ln in lines)
    assert any("service-account" in ln or "service_account" in ln for ln in lines)


def test_no_env_files_tracked_in_git() -> None:
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    tracked = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    bad = []
    for f in tracked:
        name = Path(f).name
        if (name == ".env" or name.startswith(".env.")) and name != ".env.example":
            bad.append(f)
    assert not bad, f"Sensitive .env files tracked in git: {bad}"
