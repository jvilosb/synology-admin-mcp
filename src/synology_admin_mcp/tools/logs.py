"""Logs del sistema DSM y errores recientes.

DSM 7 responde en `SYNO.Core.SyslogClient.Log` con:
    {"items": [{"descr", "level", "logtype", "orginalLogType", "time", "who"}],
     "total", "errorCount", "warnCount", "infoCount"}
`SYNO.Core.System.Log` no existe en todas las builds; se prueba como respaldo.
"""

from __future__ import annotations

import time
from typing import Any

from ..client import SynoClient, SynoError
from ..fmt import ts

CANDIDATES = (
    ("SYNO.Core.SyslogClient.Log", "list"),
    ("SYNO.Core.System.Log", "list"),
    ("SYNO.LogCenter.Log", "list"),
)

LIST_KEYS = ("items", "logs", "entries", "records")
ERROR_LEVELS = {"error", "err", "critical", "crit", "alert", "emerg"}


def _first_list(data: Any) -> list[dict[str, Any]] | None:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return None
    for key in LIST_KEYS:
        value = data.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
    return None


def _norm_time(value: Any) -> str | None:
    if isinstance(value, (int, float)):
        return ts(value)
    if isinstance(value, str) and value:
        # DSM usa "2026/12/04 15:03:19"; normalizamos a ISO para poder comparar.
        return value.replace("/", "-")
    return None


def _norm(entry: dict[str, Any]) -> dict[str, Any]:
    level = entry.get("level") or entry.get("log_level") or entry.get("priority")
    if isinstance(level, int):
        level = {0: "error", 1: "warning", 2: "info", 3: "debug"}.get(level, level)
    return {
        "time": _norm_time(entry.get("time") or entry.get("timestamp") or entry.get("date")),
        "level": level,
        "message": entry.get("descr") or entry.get("msg") or entry.get("message")
        or entry.get("description") or entry.get("desc"),
        "category": entry.get("logtype") or entry.get("category")
        or entry.get("source") or entry.get("facility"),
        "user": entry.get("who") or entry.get("user") or entry.get("username"),
    }


def dsm_logs(client: SynoClient, limit: int = 100,
             hours: int | None = 24) -> dict[str, Any]:
    since = int(time.time()) - hours * 3600 if hours else 0
    attempts: list[str] = []

    for api, method in CANDIDATES:
        if not client.has_api(api):
            continue
        for params in (
            {"offset": 0, "limit": limit},
            {"offset": 0, "limit": limit, "type": "all"},
            {"offset": 0, "limit": limit, "logtype": "all"},
        ):
            try:
                data = client.call(api, method, **params)
            except SynoError as exc:
                attempts.append(f"{api}.{method}: {exc}")
                if exc.code in (101, 102, 103, 104, 400):
                    continue
                break
            items = _first_list(data)
            if items is None:
                attempts.append(f"{api}.{method}: respuesta sin lista de logs")
                break
            logs = [_norm(item) for item in items]
            if since:
                cutoff = ts(since)
                logs = [
                    log for log in logs
                    if not cutoff or not log.get("time") or str(log["time"])[:19] >= cutoff[:19]
                ]
            counters = {
                "total": data.get("total") if isinstance(data, dict) else None,
                "errors": data.get("errorCount") if isinstance(data, dict) else None,
                "warnings": data.get("warnCount") if isinstance(data, dict) else None,
                "info": data.get("infoCount") if isinstance(data, dict) else None,
            }
            return {
                "source": f"{api}.{method}",
                "count": len(logs),
                "counters": counters,
                "logs": logs[:limit],
            }

    return {
        "source": None,
        "count": 0,
        "logs": [],
        "attempts": attempts[:10],
        "note": "Ninguna API de logs respondió. Ejecuta `synology-admin-probe` y "
                "adjunta el informe a un issue.",
    }


def errors_only(logs: dict[str, Any]) -> dict[str, Any]:
    items = []
    for log in logs.get("logs") or []:
        level = str(log.get("level") or "").lower()
        message = str(log.get("message") or "").lower()
        if level in ERROR_LEVELS or "error" in message or "fail" in message:
            items.append(log)
    return {**logs, "count": len(items), "logs": items}
