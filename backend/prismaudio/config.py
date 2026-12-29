"""Runtime configuration and hardware detection for PrismAudio."""

from __future__ import annotations

import math
import os
import platform
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

_TRUE_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off"})

# Substring markers used to identify secret-bearing environment variable names.
_SECRET_NAME_TOKENS: tuple[str, ...] = (
    "SECRET",
    "TOKEN",
    "KEY",
    "PASSWORD",
    "PASSWD",
    "CREDENTIAL",
    "AUTH",
    "PRIVATE",
    "COOKIE",
    "SESSION",
    "DSN",
    "API_KEY",
    "SIGNATURE",
    "WEBHOOK",
    "DATABASE_URL",
    "DB_URL",
    "REDIS_URL",
    "POSTGRES_URL",
    "MYSQL_URL",
    "MONGO_URL",
    "MONGO_URI",
    "MONGODB_URI",
    "AMQP_URL",
    "CONNECTION_STRING",
    "SQLALCHEMY_DATABASE_URI",
)

# Strict allowlist of non-secret runtime environment variables safe to pass to subprocesses.
_SAFE_SUBPROCESS_ENV_VARS: frozenset[str] = frozenset(
    {
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TMP",
        "TEMP",
        "SYSTEMROOT",
        "COMSPEC",
        "PATHEXT",
        "WINDIR",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "CUDA_VISIBLE_DEVICES",
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMBA_CACHE_DIR",
        "XDG_CACHE_HOME",
        "TORCH_HOME",
        "HF_HOME",
        "PYTHONNOUSERSITE",
        "PYTHONUNBUFFERED",
        "PYTHONDONTWRITEBYTECODE",
    }
)

_BEARER_PATTERN = re.compile(r"(?i)\b(Bearer)\s+([A-Za-z0-9\-._~+/=]{4,})")
_AUTH_HEADER_PATTERN = re.compile(
    r"(?i)(\bAuthorization\s*[:=]\s*(?:Basic|Token|Digest)\s+)([^\s\"',;}\]]+)"
)
_URL_USERINFO_PATTERN = re.compile(r"://([^/\s:@]+):([^/\s@]+)@")
_KNOWN_TOKEN_PREFIX_PATTERN = re.compile(
    r"\b(?:sk-[A-Za-z0-9_\-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{20,}|hf_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9\-]{10,})\b"
)
_KV_SECRET_PATTERN = re.compile(
    r"(?i)"
    r"(\"|')?"
    r"\b("
    r"[A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|API_KEY|PRIVATE_KEY|ACCESS_KEY"
    r"|AUTH_KEY|SIGNING_KEY|ENCRYPTION_KEY|CLIENT_KEY|MASTER_KEY|COOKIE|SESSION_ID|SESSION"
    r"|DSN|SIGNATURE|WEBHOOK|AUTH_HEADER|AUTHORIZATION)[A-Z0-9_]*"
    r"|(?-i:[A-Z][A-Z0-9_]*KEY[A-Z0-9_]*)"
    r")\b"
    r"(\1)?"
    r"(\s*[=:]\s*)"
    r"(?:\"([^\"\r\n]*)\"|'([^'\r\n]*)'|([^\s,;'\")}\]]+))"
)

_REDACTED = "[REDACTED]"
_REDACTED_PATH = "[PATH]"
_REPO_ROOT = Path(__file__).resolve().parents[2]


def _is_secret_env_name(name: str) -> bool:
    upper = name.upper()
    if upper == "PRISMAUDIO_ADMIN_TOKEN":
        return True
    return any(marker in upper for marker in _SECRET_NAME_TOKENS)


def get_env_bool(name: str, default: bool = False) -> bool:
    """Parse a boolean environment variable, returning default when unset or unrecognized."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    val = raw.strip().lower()
    if not val:
        return default
    if val in _TRUE_VALUES:
        return True
    if val in _FALSE_VALUES:
        return False
    return default


def get_env_int(
    name: str,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    """Parse an integer environment variable with optional min/max clamping."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
    except (TypeError, ValueError):
        return default
    if minimum is not None and val < minimum:
        val = minimum
    if maximum is not None and val > maximum:
        val = maximum
    return val


def get_env_float(
    name: str,
    default: float,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    """Parse a finite float environment variable with optional min/max clamping."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
    except (TypeError, ValueError):
        return default
    if not math.isfinite(val):
        return default
    if minimum is not None and val < minimum:
        val = minimum
    if maximum is not None and val > maximum:
        val = maximum
    return val


def get_env_list(name: str, default: list[str]) -> list[str]:
    """Parse a comma-separated environment variable into a stripped list of non-empty items."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return list(default)
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items if items else list(default)


def is_public_mode() -> bool:
    """Return True when PRISMAUDIO_PUBLIC_MODE enables hardened public-hosting behavior."""
    return get_env_bool("PRISMAUDIO_PUBLIC_MODE", default=False)


def get_admin_token() -> str:
    """Return the configured admin token, stripped, or an empty string if unset."""
    return os.environ.get("PRISMAUDIO_ADMIN_TOKEN", "").strip()


def build_safe_subprocess_env(
    extra_allowed: tuple[str, ...] | list[str] = (),
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build a minimal allowlisted environment for subprocess calls without leaking secrets."""
    allowed_upper = set(_SAFE_SUBPROCESS_ENV_VARS)
    for var_name in extra_allowed:
        if var_name and not _is_secret_env_name(var_name):
            allowed_upper.add(var_name.upper())

    env: dict[str, str] = {}
    for key, val in os.environ.items():
        if key.upper() in allowed_upper and not _is_secret_env_name(key) and "\x00" not in val:
            env[key] = val

    if extra:
        for key, val in extra.items():
            key_str = str(key)
            val_str = str(val)
            if not _is_secret_env_name(key_str) and "\x00" not in val_str:
                env[key_str] = val_str

    return env


def _replace_kv_secret(match: re.Match[str]) -> str:
    open_quote = match.group(1) or ""
    key = match.group(2)
    close_quote = match.group(3) or ""
    sep = match.group(4)
    dq_val = match.group(5)
    sq_val = match.group(6)
    bare_val = match.group(7)

    if dq_val is not None:
        if not dq_val or dq_val == _REDACTED:
            return match.group(0)
        return f'{open_quote}{key}{close_quote}{sep}"{_REDACTED}"'
    if sq_val is not None:
        if not sq_val or sq_val == _REDACTED:
            return match.group(0)
        return f"{open_quote}{key}{close_quote}{sep}'{_REDACTED}'"
    if bare_val is not None:
        if not bare_val or bare_val == _REDACTED:
            return match.group(0)
        return f"{open_quote}{key}{close_quote}{sep}{_REDACTED}"
    return match.group(0)


def _sensitive_root_paths() -> list[str]:
    candidates: list[str] = []
    raw_roots: list[Path | str] = [_REPO_ROOT]
    try:
        raw_roots.append(Path.home())
    except RuntimeError:
        pass
    for env_key in ("PRISMAUDIO_ROOT", "PRISMAUDIO_DATA_DIR"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            raw_roots.append(raw)

    for root in raw_roots:
        p = Path(root)
        for variant in (str(p),):
            cleaned = variant.rstrip("/\\")
            if len(cleaned) >= 3:
                candidates.append(cleaned)
        try:
            resolved = str(p.resolve()).rstrip("/\\")
            if len(resolved) >= 3:
                candidates.append(resolved)
        except OSError:
            pass

    return sorted(set(candidates), key=len, reverse=True)


def redact_secrets(text: str, extra_secrets: tuple[str, ...] | list[str] = ()) -> str:
    """Mask values of secret-like env vars, common credential patterns, and (in public mode) root paths."""
    if not text:
        return ""
    out = str(text)

    secrets_to_mask: set[str] = set()
    for name, val in os.environ.items():
        if _is_secret_env_name(name) and val:
            if len(val) >= 4:
                secrets_to_mask.add(val)
            stripped = val.strip()
            if len(stripped) >= 4:
                secrets_to_mask.add(stripped)

    for s in extra_secrets:
        if s and len(s) >= 4:
            secrets_to_mask.add(s)

    for secret_val in sorted(secrets_to_mask, key=len, reverse=True):
        if secret_val in out:
            out = out.replace(secret_val, _REDACTED)

    out = _URL_USERINFO_PATTERN.sub(f"://{_REDACTED}@", out)
    out = _BEARER_PATTERN.sub(rf"\1 {_REDACTED}", out)
    out = _AUTH_HEADER_PATTERN.sub(rf"\1{_REDACTED}", out)
    out = _KV_SECRET_PATTERN.sub(_replace_kv_secret, out)
    out = _KNOWN_TOKEN_PREFIX_PATTERN.sub(_REDACTED, out)

    if is_public_mode():
        for root_path in _sensitive_root_paths():
            if root_path in out:
                out = out.replace(root_path, _REDACTED_PATH)

    return out


def sanitize_error(
    exc: Exception,
    generic: str = "Operation failed.",
    include_type: bool = True,
) -> str:
    """Return a safe error message: generic in public mode, secret-redacted otherwise."""
    if is_public_mode():
        return generic
    message = f"{type(exc).__name__}: {exc}" if include_type else str(exc)
    return redact_secrets(message)


@dataclass(frozen=True)
class Settings:
    root_dir: Path
    data_dir: Path
    uploads_dir: Path
    cache_dir: Path
    recipes_dir: Path
    exports_dir: Path
    default_sample_rate: int = 44100


def get_settings() -> Settings:
    raw_root = os.environ.get("PRISMAUDIO_ROOT", "").strip()
    root_dir = Path(raw_root) if raw_root else _REPO_ROOT
    raw_data = os.environ.get("PRISMAUDIO_DATA_DIR", "").strip()
    data_dir = Path(raw_data) if raw_data else root_dir / ".prismaudio"
    settings = Settings(
        root_dir=root_dir,
        data_dir=data_dir,
        uploads_dir=data_dir / "uploads",
        cache_dir=data_dir / "cache",
        recipes_dir=data_dir / "recipes",
        exports_dir=data_dir / "exports",
    )
    for folder in (
        settings.data_dir,
        settings.uploads_dir,
        settings.cache_dir,
        settings.recipes_dir,
        settings.exports_dir,
    ):
        folder.mkdir(parents=True, exist_ok=True)
    return settings


def detect_hardware() -> dict:
    """Detect available CPU/GPU acceleration and optional system tools."""
    has_cuda = False
    cuda_name = None
    has_mps = False
    try:
        import torch  # type: ignore

        has_cuda = bool(torch.cuda.is_available())
        if has_cuda:
            cuda_name = torch.cuda.get_device_name(0)
        has_mps = bool(getattr(torch.backends, "mps", None) and torch.backends.mps.is_available())
    except Exception:  # noqa: BLE001, S110 - optional torch/CUDA probe
        pass

    public = is_public_mode()
    return {
        "cpu_count": os.cpu_count() or 1,
        "platform": "redacted" if public else platform.platform(),
        "python": "redacted" if public else platform.python_version(),
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "cuda_available": has_cuda,
        "cuda_device": None if public else cuda_name,
        "mps_available": has_mps,
        "recommended_profile": "gpu" if (has_cuda or has_mps) else "cpu-fast",
    }
