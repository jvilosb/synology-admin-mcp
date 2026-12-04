"""Almacenamiento: discos, grupos RAID, volúmenes, eMMC/USB y SMART."""

from __future__ import annotations

from typing import Any

from ..client import SynoClient
from ..fmt import g, human_bytes, pct

RAID_TYPES = {
    "raid_0": "RAID 0",
    "raid_1": "RAID 1",
    "raid_5": "RAID 5",
    "raid_6": "RAID 6",
    "raid_10": "RAID 10",
    "raid_f1": "SHR",
    "shr": "SHR",
    "shr_2": "SHR-2",
    "single": "Basic",
    "jbod": "JBOD",
    "raid_linear": "Linear",
}


def _size_pair(obj: dict[str, Any]) -> tuple[Any, Any]:
    size = obj.get("size")
    if isinstance(size, dict):
        return size.get("total"), size.get("used")
    return obj.get("size_total"), obj.get("size_used") or obj.get("used_size")


def _norm_disk(disk: dict[str, Any]) -> dict[str, Any]:
    total, _ = _size_pair(disk)
    return {
        "id": disk.get("id"),
        "device": disk.get("device"),
        "slot": disk.get("slot_id") or disk.get("num_id"),
        "model": disk.get("model"),
        "vendor": (disk.get("vendor") or "").strip() or None,
        "type": disk.get("diskType") or disk.get("type") or disk.get("disk_type"),
        "size": human_bytes(total),
        "status": disk.get("status") or disk.get("overview_status"),
        "smart_status": disk.get("smart_status"),
        "temperature_c": disk.get("temp"),
        "used_by": disk.get("used_by") or disk.get("container_id"),
        "firmware": disk.get("firm") or disk.get("fw_ver"),
    }


DEVICE_TYPES = {
    "shr": "SHR",
    "shr_without_disk_protect": "SHR (sin protección de disco)",
    "shr_2": "SHR-2",
    "raid": "RAID",
    "single": "Basic",
    "jbod": "JBOD",
}


def _norm_pool(pool: dict[str, Any]) -> dict[str, Any]:
    total, used = _size_pair(pool)
    raid = pool.get("raidType") or pool.get("raid_type")
    device_type = pool.get("device_type")
    label = DEVICE_TYPES.get(str(device_type), RAID_TYPES.get(str(raid), raid))
    return {
        "id": pool.get("id"),
        "raid_type": label,
        "device_type": device_type,
        "status": pool.get("status"),
        "disks": pool.get("disks") or pool.get("disk_id") or [],
        "total": human_bytes(total),
        "used": human_bytes(used),
        "used_pct": pct(used, total),
        "progress": g(pool, "progress", "percent"),
        "description": pool.get("desc"),
    }


def _norm_volume(vol: dict[str, Any]) -> dict[str, Any]:
    total, used = _size_pair(vol)
    return {
        "id": vol.get("id"),
        "display_name": vol.get("display_name") or vol.get("id"),
        "filesystem": vol.get("fs_type") or vol.get("filesystem"),
        "type": DEVICE_TYPES.get(str(vol.get("device_type")), vol.get("device_type")),
        "status": vol.get("status"),
        "pool": vol.get("pool_path") or vol.get("pool_id"),
        "total": human_bytes(total),
        "used": human_bytes(used),
        "free": human_bytes((float(total) - float(used)) if total and used else None),
        "used_pct": pct(used, total),
    }


def storage_status(client: SynoClient) -> dict[str, Any]:
    """Vista única de discos, pools y volúmenes.

    Usa `SYNO.Storage.CGI.Storage.load_info`, que es lo que pinta DSM en
    "Administrador de almacenamiento" y trae todo en una sola llamada.
    Si no existe, cae a las APIs Core por separado.
    """
    data = client.try_call("SYNO.Storage.CGI.Storage", "load_info")
    source = "SYNO.Storage.CGI.Storage.load_info"

    if not data:
        source = "SYNO.Core.Storage.*"
        data = {
            "disks": (client.try_call("SYNO.Core.Storage.Disk", "list") or {}).get("disks", []),
            "pools": (client.try_call("SYNO.Core.Storage.Pool", "list") or {}).get("pools", []),
            "volumes": (client.try_call("SYNO.Core.Storage.Volume", "list") or {}).get("volumes", []),
        }

    disks = [_norm_disk(d) for d in (data.get("disks") or []) if isinstance(d, dict)]
    pools = [
        _norm_pool(p)
        for p in (data.get("storagePools") or data.get("pools") or [])
        if isinstance(p, dict)
    ]
    volumes = [_norm_volume(v) for v in (data.get("volumes") or []) if isinstance(v, dict)]

    unhealthy_disks = [
        d for d in disks
        if (d.get("status") or "").lower() not in {"normal", "healthy", ""}
        or (d.get("smart_status") or "normal").lower() not in {"normal", "good", ""}
    ]
    degraded = [
        p for p in pools
        if (p.get("status") or "").lower() not in {"normal", "healthy", ""}
    ]

    return {
        "source": source,
        "health": {
            "ok": not unhealthy_disks and not degraded,
            "unhealthy_disks": len(unhealthy_disks),
            "degraded_pools": len(degraded),
        },
        "disks": disks,
        "pools": pools,
        "volumes": volumes,
        # USB/eSATA y eMMC internos también aparecen aquí.
        "external": (data.get("env") or {}).get("usb_devices") if isinstance(data.get("env"), dict) else None,
    }


def storage_disks(client: SynoClient) -> dict[str, Any]:
    """Detalle por disco, incluidos SMART y temperatura."""
    data = client.try_call("SYNO.Storage.CGI.Storage", "load_info") or {}
    disks = data.get("disks")
    if not disks:
        disks = (client.try_call("SYNO.Core.Storage.Disk", "list") or {}).get("disks", [])
    out = []
    for disk in disks or []:
        if not isinstance(disk, dict):
            continue
        item = _norm_disk(disk)
        item.update({
            "serial": disk.get("serial"),
            "smart_test_status": disk.get("smart_test_status"),
            "bad_sector": disk.get("bad_sector"),
            "max_temp_c": disk.get("max_disk_temp"),
            "read_only": disk.get("read_only"),
        })
        out.append(item)
    return {"count": len(out), "disks": out}


def volume_usage(client: SynoClient) -> dict[str, Any]:
    """Uso por volumen y por carpeta compartida (cuotas)."""
    status = storage_status(client)
    volumes = status["volumes"]
    shares = (client.try_call("SYNO.Core.Share", "list", additional=["share_quota"]) or {}).get("shares", [])
    return {
        "volumes": volumes,
        "shares_with_quota": [
            {
                "name": s.get("name"),
                "volume": s.get("vol_path"),
                "quota": human_bytes(s.get("share_quota")) if s.get("share_quota") else None,
            }
            for s in shares if s.get("share_quota")
        ],
    }
