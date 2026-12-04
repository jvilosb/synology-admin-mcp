"""Configuración por variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} debe ser un número entero, no {raw!r}") from exc


def _load_env_file(path: str) -> None:
    """Carga un .env sin sobreescribir variables ya definidas."""
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    except OSError as exc:
        raise ValueError(f"No se pudo leer SYNO_ENV_FILE={path}: {exc}") from exc


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    user: str
    password: str
    https: bool
    verify_ssl: bool
    ca_bundle: str | None
    otp_code: str | None
    timeout: float
    allow_insecure_http: bool
    allow_raw: bool

    @classmethod
    def from_env(cls) -> Settings:
        env_file = os.getenv("SYNO_ENV_FILE")
        if env_file:
            _load_env_file(env_file)
        host = os.getenv("SYNO_HOST", "").strip()
        user = os.getenv("SYNO_USER", "").strip()
        password = os.getenv("SYNO_PASSWORD", "")
        if not host or not user or not password:
            raise ValueError(
                "Faltan credenciales: define SYNO_HOST, SYNO_USER y SYNO_PASSWORD "
                "(ver .env.example)."
            )
        port = _int("SYNO_PORT", 5001)
        return cls(
            host=host,
            port=port,
            user=user,
            password=password,
            https=_bool("SYNO_HTTPS", port != 5000),
            verify_ssl=_bool("SYNO_VERIFY_SSL", True),
            ca_bundle=os.getenv("SYNO_CA_BUNDLE") or None,
            otp_code=os.getenv("SYNO_OTP_CODE") or None,
            timeout=float(os.getenv("SYNO_TIMEOUT", "30")),
            allow_insecure_http=_bool("SYNO_ALLOW_INSECURE_HTTP", False),
            allow_raw=_bool("SYNO_MCP_ALLOW_RAW", False),
        )
