"""Cliente compartido, creado de forma perezosa a partir del entorno."""

from __future__ import annotations

import threading

from .client import SynoClient
from .config import Settings

_client: SynoClient | None = None
_lock = threading.Lock()


def get_client() -> SynoClient:
    global _client
    with _lock:
        if _client is None:
            settings = Settings.from_env()
            _client = SynoClient(
                host=settings.host,
                port=settings.port,
                user=settings.user,
                password=settings.password,
                https=settings.https,
                verify_ssl=settings.verify_ssl,
                ca_bundle=settings.ca_bundle,
                otp_code=settings.otp_code,
                timeout=settings.timeout,
                allow_http=settings.allow_insecure_http,
            )
        return _client


def reset_client() -> None:
    global _client
    with _lock:
        if _client is not None:
            _client.logout()
        _client = None
