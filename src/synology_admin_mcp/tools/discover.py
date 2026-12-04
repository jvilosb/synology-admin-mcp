"""Introspección: catálogo de APIs y llamada cruda (opt-in)."""

from __future__ import annotations

from typing import Any

from ..client import SynoClient


def api_catalog(client: SynoClient, filter: str | None = None) -> dict[str, Any]:
    info = client.api_info(refresh=True)
    items = []
    needle = (filter or "").lower()
    for name, meta in sorted(info.items()):
        if needle and needle not in name.lower():
            continue
        items.append({
            "api": name,
            "path": meta.get("path"),
            "min_version": meta.get("minVersion"),
            "max_version": meta.get("maxVersion"),
        })
    return {"count": len(items), "apis": items}


def raw_call(client: SynoClient, api: str, method: str,
             version: int | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
    data = client.call(api, method, version=version, **(params or {}))
    return {"api": api, "method": method, "data": data}
