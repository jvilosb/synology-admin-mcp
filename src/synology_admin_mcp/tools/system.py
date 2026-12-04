"""Inventario de sistema: modelo, CPU, memoria, red y capacidad."""

from __future__ import annotations

from typing import Any

from ..client import SynoClient
from ..fmt import human_bytes, pct, uptime

KB = 1024


def _load_divider(value: Any) -> float | None:
    """DSM devuelve los valores de carga como porcentaje * 100 (188 → 1.88)."""
    try:
        return round(float(value) / 100, 2)
    except (TypeError, ValueError):
        return None


def _storage_totals(client: SynoClient) -> dict[str, Any]:
    data = client.try_call("SYNO.Storage.CGI.Storage", "load_info") or {}
    total = used = 0
    volumes = data.get("volumes") or []
    for volume in volumes:
        size = volume.get("size") if isinstance(volume, dict) else None
        if not isinstance(size, dict):
            continue
        try:
            total += int(size.get("total") or 0)
            used += int(size.get("used") or 0)
        except (TypeError, ValueError):
            continue
    return {
        "volumes": len(volumes),
        "total": human_bytes(total) if total else None,
        "used": human_bytes(used) if used else None,
        "used_pct": pct(used, total),
    }


def system_overview(client: SynoClient) -> dict[str, Any]:
    info = client.call("SYNO.Core.System", "info") or {}
    util = client.try_call("SYNO.Core.System.Utilization", "get") or {}

    cpu = util.get("cpu") or {}
    mem = util.get("memory") or {}

    # La memoria de DSM viene en KB; memory_size y total_real son lo mismo
    # salvo la reserva del sistema.
    mem_total = mem.get("memory_size") or mem.get("total_real")
    mem_used = None
    if mem_total is not None and mem.get("avail_real") is not None:
        try:
            mem_used = int(mem_total) - int(mem["avail_real"])
        except (TypeError, ValueError):
            mem_used = None

    return {
        "model": info.get("model"),
        "serial": info.get("serial"),
        "dsm_version": info.get("firmware_ver"),
        "uptime": uptime(info.get("up_time") or info.get("uptime")),
        "temperature_c": info.get("sys_temp"),
        "cpu": {
            "model": info.get("cpu_series") or info.get("cpu_vendor"),
            "cores": info.get("cpu_cores"),
            "clock_mhz": info.get("cpu_clock_speed"),
            "user_pct": cpu.get("user_load"),
            "system_pct": cpu.get("system_load"),
            "load_1m": _load_divider(cpu.get("1min_load")),
            "load_5m": _load_divider(cpu.get("5min_load")),
            "load_15m": _load_divider(cpu.get("15min_load")),
        },
        "memory": {
            "total": human_bytes(int(mem_total) * KB) if mem_total else None,
            "used": human_bytes(int(mem_used) * KB) if mem_used else None,
            "used_pct": pct(mem_used, mem_total),
            "swap_total": human_bytes(int(mem["total_swap"]) * KB) if mem.get("total_swap") else None,
            "swap_used_pct": mem.get("swap_usage"),
        },
        "storage": _storage_totals(client),
        "network": [
            {"interface": n.get("device"), "rx_bytes_s": n.get("rx"), "tx_bytes_s": n.get("tx")}
            for n in (util.get("network") or [])
            if isinstance(n, dict)
        ],
        "system_status": info.get("systempwarn"),
        "temperature_warning": info.get("temperature_warning"),
    }


def utilization_snapshot(client: SynoClient) -> dict[str, Any]:
    """Datos en crudo pero con unidades convertidas."""
    util = client.call("SYNO.Core.System.Utilization", "get") or {}
    out: dict[str, Any] = {}
    if "cpu" in util:
        cpu = dict(util["cpu"])
        for key in ("1min_load", "5min_load", "15min_load"):
            if key in cpu:
                cpu[key] = _load_divider(cpu[key])
        out["cpu"] = cpu
    if "memory" in util:
        mem = dict(util["memory"])
        for key in ("total_real", "avail_real", "memory_size", "total_swap", "avail_swap"):
            if key in mem:
                mem[f"{key}_human"] = human_bytes(int(mem[key]) * KB)
        out["memory"] = mem
    if "network" in util:
        out["network"] = util["network"]
    if "disk" in util:
        out["disk"] = util["disk"]
    return out


def packages(client: SynoClient, name_filter: str | None = None) -> dict[str, Any]:
    """Paquetes instalados relevantes (ABB, M365, GWS, Hyper Backup, Log Center)."""
    data = client.call("SYNO.Core.Package", "list") or {}
    items = data.get("packages") or []
    interesting = ("active", "backup", "hyper", "log", "snapshot", "replication")
    result = []
    for pkg in items:
        pkg_id = (pkg.get("id") or pkg.get("package") or "").lower()
        name = pkg.get("name") or pkg.get("dname") or ""
        if name_filter:
            if name_filter.lower() not in pkg_id and name_filter.lower() not in name.lower():
                continue
        elif not any(token in pkg_id for token in interesting):
            continue
        result.append({
            "id": pkg.get("id") or pkg.get("package"),
            "name": name,
            "version": pkg.get("version"),
        })
    return {"count": len(result), "packages": result}
