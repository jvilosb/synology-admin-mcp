"""Helpers de formato: bytes, fechas, porcentajes y accesos seguros a dicts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def g(obj: Any, *path: str, default: Any = None) -> Any:
    """Acceso tolerante a dicts anidados: g(d, "a", "b", default=0)."""
    cur = obj
    for key in path:
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return default
    return cur


def human_bytes(value: Any) -> str | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num < 0:
        return None
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if num < 1024 or unit == "PB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return None


def pct(used: Any, total: Any) -> float | None:
    try:
        used_f, total_f = float(used), float(total)
    except (TypeError, ValueError):
        return None
    if total_f <= 0:
        return None
    return round(used_f / total_f * 100, 1)


def ts(value: Any) -> str | None:
    """Epoch (s o ms) → ISO-8601 en UTC."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num <= 0:
        return None
    if num > 1e12:  # milisegundos
        num /= 1000
    try:
        return datetime.fromtimestamp(num, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except (OverflowError, OSError, ValueError):
        return None


def uptime(seconds: Any) -> str | None:
    """Acepta segundos o el formato de DSM "HH:MM:SS" (horas acumuladas)."""
    if isinstance(seconds, str) and ":" in seconds:
        try:
            parts = [int(part) for part in seconds.split(":")]
        except ValueError:
            return None
        if len(parts) != 3:
            return None
        hours, minutes, secs = parts
        total = hours * 3600 + minutes * 60 + secs
    else:
        try:
            total = int(float(seconds))
        except (TypeError, ValueError):
            return None
    if total <= 0:
        return None
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts_out = []
    if days:
        parts_out.append(f"{days}d")
    if hours or days:
        parts_out.append(f"{hours}h")
    parts_out.append(f"{minutes}m")
    return " ".join(parts_out)


def clip(items: list[Any] | None, limit: int) -> list[Any]:
    return (items or [])[: max(0, limit)]


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]
