"""Cliente mínimo de la Web API de Synology DSM.

Derivado del cliente `SynoABB` de https://github.com/jvilosb/api-synology-abb-birman
(MIT), ampliado con descubrimiento de APIs (`SYNO.API.Info`), negociación de
versión, OTP y clasificación de errores.

Solo usa la biblioteca estándar: no hay dependencias HTTP.
"""

from __future__ import annotations

import json
import logging
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

log = logging.getLogger("synology_admin_mcp.client")

# Códigos de error más habituales de la Web API de DSM.
ERROR_MESSAGES: dict[int, str] = {
    100: "error desconocido",
    101: "parámetro inválido",
    102: "la API no existe en este DSM",
    103: "el método no existe para esa API",
    104: "versión de API no soportada",
    105: "permiso denegado (¿la cuenta no es del grupo administradores?)",
    106: "sesión expirada",
    107: "sesión interrumpida (¿doble inicio de sesión?)",
    119: "SID no encontrado o caducado",
    400: "usuario o contraseña incorrectos",
    401: "cuenta deshabilitada",
    402: "permiso denegado",
    403: "se requiere código 2FA",
    404: "código 2FA incorrecto",
    407: "IP bloqueada por intentos fallidos",
}

RELOGIN_CODES = {105, 106, 107, 119}


class SynoError(Exception):
    """Error devuelto por DSM o por la capa de transporte."""

    def __init__(self, message: str, code: int | None = None, api: str | None = None,
                 method: str | None = None, payload: Any = None):
        self.code = code
        self.api = api
        self.method = method
        self.payload = payload
        where = f" [{api}.{method}]" if api else ""
        super().__init__(f"{message}{where}")


def _norm(value: Any) -> Any:
    """DSM espera JSON serializado para listas/dicts y 'true'/'false' para bool."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    return value


class SynoClient:
    """Sesión síncrona contra `/webapi`. Segura para varios hilos con un lock."""

    def __init__(self, *, host: str, port: int = 5001, user: str, password: str,
                 https: bool = True, verify_ssl: bool = True,
                 ca_bundle: str | None = None, otp_code: str | None = None,
                 timeout: float = 30.0, allow_http: bool = False):
        if not https and not allow_http:
            raise SynoError(
                "HTTP sin cifrar deshabilitado. Usa HTTPS o define "
                "SYNO_ALLOW_INSECURE_HTTP=1 de forma explícita."
            )
        self.host = host
        self.port = int(port)
        self.user = user
        self._password = password
        self.otp_code = otp_code
        self.scheme = "https" if https else "http"
        self.base = f"{self.scheme}://{self.host}:{self.port}"
        self.timeout = timeout
        self.verify_ssl = verify_ssl
        self.ca_bundle = ca_bundle
        self.sid: str | None = None
        self.token: str | None = None
        self._api_info: dict[str, dict[str, Any]] | None = None
        self._lock = threading.RLock()
        self._ssl_ctx = self._build_ssl_context()

    # ------------------------------------------------------------------ transporte

    def _build_ssl_context(self) -> ssl.SSLContext:
        if self.scheme != "https":
            return ssl.create_default_context()
        if self.verify_ssl:
            return ssl.create_default_context(cafile=self.ca_bundle or None)
        log.warning(
            "Verificación TLS deshabilitada para %s: riesgo de MITM. "
            "Preferible: SYNO_CA_BUNDLE=/ruta/ca.pem",
            self.host,
        )
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def _request(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = self.base + path
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "synology-admin-mcp/0.1",
        }
        if self.token:
            headers["X-SYNO-TOKEN"] = self.token
        body = urllib.parse.urlencode(
            {k: _norm(v) for k, v in params.items() if v is not None}
        ).encode()
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self._ssl_ctx) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:  # 4xx/5xx con cuerpo JSON de DSM
            raw = exc.read()
            if not raw:
                raise SynoError(f"HTTP {exc.code} desde {url}") from exc
        except (urllib.error.URLError, TimeoutError, ssl.SSLError) as exc:
            raise SynoError(
                f"no se pudo conectar con {self.base}: {exc}. "
                "Comprueba host/puerto, HTTPS y el certificado (SYNO_CA_BUNDLE)."
            ) from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            snippet = raw[:200].decode("utf-8", "replace")
            raise SynoError(f"respuesta no JSON de {url}: {snippet!r}") from exc
        if not isinstance(data, dict):
            raise SynoError(f"respuesta inesperada de {url}: {type(data).__name__}")
        return data

    # ------------------------------------------------------------------ sesión

    def login(self) -> None:
        payload = {
            "api": "SYNO.API.Auth",
            "version": 6,
            "method": "login",
            "account": self.user,
            "passwd": self._password,
            "session": "webui",
            "format": "sid",
            "enable_syno_token": "yes",
        }
        if self.otp_code:
            payload["otp_code"] = self.otp_code
        data = self._request("/webapi/auth.cgi", payload)
        if not data.get("success"):
            err = data.get("error") or {}
            code = err.get("code") if isinstance(err, dict) else None
            raise SynoError(
                ERROR_MESSAGES.get(code, f"login fallido (code={code})"),
                code=code, api="SYNO.API.Auth", method="login", payload=err,
            )
        self.sid = data["data"]["sid"]
        self.token = data["data"].get("synotoken")
        log.info("login OK en %s como %s", self.host, self.user)

    def logout(self) -> None:
        if not self.sid:
            return
        try:
            self._request("/webapi/auth.cgi", {
                "api": "SYNO.API.Auth", "version": 1, "method": "logout",
                "session": "webui", "_sid": self.sid,
            })
        except SynoError:
            pass
        finally:
            self.sid = None
            self.token = None

    def _ensure_login(self) -> None:
        if not self.sid:
            self.login()

    # ------------------------------------------------------------------ catálogo

    def api_info(self, refresh: bool = False) -> dict[str, dict[str, Any]]:
        with self._lock:
            if self._api_info is None or refresh:
                data = self._request("/webapi/query.cgi", {
                    "api": "SYNO.API.Info", "version": 1, "method": "query",
                    "query": "all",
                })
                if not data.get("success"):
                    raise SynoError("no se pudo obtener SYNO.API.Info", payload=data)
                self._api_info = data["data"]
            return self._api_info

    def has_api(self, api: str) -> bool:
        return api in self.api_info()

    def find_apis(self, *needles: str) -> list[str]:
        """APIs cuyo nombre contiene alguno de los fragmentos (case-insensitive)."""
        needles_l = [n.lower() for n in needles]
        return sorted(
            name for name in self.api_info()
            if any(n in name.lower() for n in needles_l)
        )

    # ------------------------------------------------------------------ llamadas

    def call(self, api: str, method: str, version: int | str | None = None,
             **params: Any) -> Any:
        """Llama a `api.method` y devuelve `data` (nunca el sobre completo).

        Si no se indica versión, usa la máxima anunciada por el NAS.
        """
        with self._lock:
            self._ensure_login()
            if version is None:
                version = self.max_version(api)
            payload = {"api": api, "version": version, "method": method, "_sid": self.sid}
            payload.update(params)

            for attempt in (0, 1):
                data = self._request("/webapi/entry.cgi", payload)
                if data.get("success"):
                    return data.get("data", {})

                err = data.get("error") or {}
                code = err.get("code") if isinstance(err, dict) else None
                if code in RELOGIN_CODES and attempt == 0:
                    log.info("sesión caducada (code=%s); reintentando login", code)
                    self.sid = None
                    self.login()
                    payload["_sid"] = self.sid
                    continue

                raise SynoError(
                    ERROR_MESSAGES.get(code, f"error de DSM (code={code})"),
                    code=code, api=api, method=method, payload=err,
                )
        raise SynoError("reintento de sesión agotado", api=api, method=method)

    def max_version(self, api: str) -> int:
        info = self.api_info().get(api)
        if not info:
            # No está en el catálogo: probamos v1 y dejamos que DSM decida.
            return 1
        return int(info.get("maxVersion") or 1)

    def try_call(self, api: str, method: str, **params: Any) -> Any | None:
        """Devuelve None si la API no existe o el método no está soportado."""
        if not self.has_api(api):
            return None
        try:
            return self.call(api, method, **params)
        except SynoError as exc:
            if exc.code in (102, 103, 104):
                log.debug("no soportado %s.%s: %s", api, method, exc)
                return None
            raise

    def first_working(self, candidates: list[tuple[str, str, dict[str, Any]]]) -> tuple[str, Any] | None:
        """Prueba combinaciones (api, method, params) y devuelve la primera que responde."""
        for api, method, params in candidates:
            data = self.try_call(api, method, **params)
            if data is not None:
                return api, data
        return None
