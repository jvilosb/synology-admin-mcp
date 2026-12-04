"""Active Backup: Business, Microsoft 365 y Google Workspace."""

from __future__ import annotations

import json
import time
from typing import Any

from ..client import SynoClient, SynoError
from ..fmt import human_bytes, ts

ABB_TASK_API = "SYNO.ActiveBackup.Task"
ABB_LOG_API = "SYNO.ActiveBackup.Log"
ABB_VERSION_API = "SYNO.ActiveBackup.Version"
M365_API = "SYNO.ActiveBackupOffice365"

# El paquete de Google Workspace se llamó "G Suite" y no está en synology-api.
# Descubrimos el namespace real con SYNO.API.Info.
GWS_CANDIDATES = (
    "SYNO.ActiveBackupGSuite",
    "SYNO.ActiveBackupGoogleWorkspace",
    "SYNO.ActiveBackup.GoogleWorkspace",
    "SYNO.ActiveBackup.GSuite",
    "SYNO.ActiveBackup.GWS",
    "SYNO.ActiveBackupGoogle",
)

BACKUP_TYPE = {1: "vm", 2: "pc", 3: "physical_server", 4: "file_server", 5: "nas"}
LOG_LEVEL = {0: "error", 1: "warning", 2: "info"}
RESULT_LABEL = {2: "success", 3: "partial_success", 4: "fail", 5: "cancel", 6: "no_backup"}


def _epoch(hours: int | None) -> int:
    if not hours:
        return 0
    return int(time.time()) - hours * 3600


# --------------------------------------------------------------------- ABB Business

def abb_tasks(client: SynoClient, include_versions: bool = False) -> list[dict[str, Any]]:
    if not client.has_api(ABB_TASK_API):
        return []
    # ABB solo acepta estos parámetros en v1 (v2 devuelve error 103).
    data = client.call(
        ABB_TASK_API, "list", version=1,
        load_status=True, load_result=True, load_devices=True,
        load_versions=include_versions, filter=json.dumps({}),
    ) or {}
    out = []
    for task in data.get("tasks") or []:
        versions = task.get("versions") or []
        last = task.get("last_result") or {}
        last_time = None
        if isinstance(last, dict):
            last_time = last.get("time_end") or last.get("time_start")
            result = RESULT_LABEL.get(last.get("status"), last.get("status"))
        else:
            result = last
        out.append({
            "product": "abb",
            "id": task.get("task_id"),
            "name": task.get("task_name"),
            "type": BACKUP_TYPE.get(task.get("backup_type"), task.get("backup_type")),
            "status": task.get("status") or result,
            "last_result": result,
            "last_backup": ts(last_time) or ts(task.get("last_backup_time")),
            "next_run": ts(task.get("next_trigger_time")),
            "devices": len(task.get("devices") or []),
            "versions": task.get("version_count") or len(versions) or None,
            "repository": task.get("share_name"),
            "target_status": task.get("target_status"),
            "errors_last_run": last.get("error_count") if isinstance(last, dict) else None,
            "warnings_last_run": last.get("warning_count") if isinstance(last, dict) else None,
            "transferred_last_run": human_bytes(last.get("transfered_bytes")) if isinstance(last, dict) else None,
        })
    return out


# --------------------------------------------------------------------- Microsoft 365

def _service_usage(entries: Any) -> list[dict[str, Any]]:
    """Uso por servicio tal como lo devuelve ABM/ABG (sin inventar etiquetas)."""
    out = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        item = {
            "service_type": entry.get("service_type"),
            "storage": human_bytes(entry.get("storage_usage")),
        }
        if "mydrive_storage" in entry:
            item["mydrive"] = human_bytes(entry.get("mydrive_storage"))
            item["teamdrive"] = human_bytes(entry.get("teamdrive_storage"))
        out.append(item)
    return out


def _m365_snapshot(client: SynoClient) -> dict[str, Any] | None:
    if not client.has_api(M365_API):
        return None
    data = client.call(M365_API, "list_tasks", version=1) or {}
    tasks = []
    for task in data.get("tasks") or []:
        tasks.append({
            "product": "m365",
            "id": task.get("task_id"),
            "name": task.get("task_name") or task.get("name"),
            "status": task.get("status"),
            "last_backup": ts(task.get("last_execution_time") or task.get("last_backup_time")),
            "next_run": ts(task.get("next_execution_time")),
            "attention": task.get("attention_count"),
            "duration_s": task.get("duration"),
            "users": task.get("user_count") or task.get("account_count"),
            "storage": {
                "drive": human_bytes(task.get("drive_used_storage")),
                "mail": human_bytes(task.get("mail_used_storage")),
                "archive": human_bytes(task.get("archive_mail_used_storage")),
                "onedrive": human_bytes(task.get("onedrive_used_storage")),
                "sharepoint": human_bytes(task.get("sharepoint_used_storage")),
            },
        })
    return {
        "tasks": tasks,
        "usage": _service_usage(data.get("service_usage")),
        "event_log": len(data.get("event_log") or []),
        "accounts": len(data.get("users") or []),
    }


def m365_tasks(client: SynoClient) -> list[dict[str, Any]]:
    snapshot = _m365_snapshot(client)
    return snapshot["tasks"] if snapshot else []


# --------------------------------------------------------------------- Google Workspace

def gws_namespace(client: SynoClient) -> str | None:
    for name in GWS_CANDIDATES:
        if client.has_api(name):
            return name
    for name in client.find_apis("google", "gsuite", "gws"):
        if name.lower().startswith("syno.activebackup"):
            return name
    return None


def _gws_snapshot(client: SynoClient) -> dict[str, Any] | None:
    ns = gws_namespace(client)
    if not ns:
        return None
    for method in ("list_tasks", "get_tasks", "list"):
        try:
            data = client.call(ns, method, version=1) or {}
        except SynoError as exc:
            if exc.code in (102, 103, 104):
                continue
            raise
        tasks = data.get("tasks") if isinstance(data, dict) else None
        if tasks is None:
            continue
        normalized = []
        for task in tasks:
            normalized.append({
                "product": "gws",
                "id": task.get("task_id") or task.get("id"),
                "name": task.get("task_name") or task.get("name"),
                "status": task.get("status"),
                "last_backup": ts(task.get("last_execution_time") or task.get("last_backup_time")),
                "next_run": ts(task.get("next_execution_time")),
                "users": task.get("user_count") or task.get("account_count"),
                "storage": human_bytes(
                    task.get("used_storage") or task.get("total_used_storage")
                    or task.get("drive_used_storage")
                ),
                "attention": task.get("attention_count"),
            })
        return {
            "namespace": ns,
            "tasks": normalized,
            "usage": _service_usage(data.get("service_usage")),
            "event_log": len(data.get("event_log") or []),
            "accounts": len(data.get("users") or []),
        }
    return None


def gws_tasks(client: SynoClient) -> list[dict[str, Any]]:
    snapshot = _gws_snapshot(client)
    return snapshot["tasks"] if snapshot else []


# --------------------------------------------------------------------- estado conjunto

def backup_status(client: SynoClient, product: str = "all") -> dict[str, Any]:
    product = (product or "all").lower()
    tasks: list[dict[str, Any]] = []
    usage: dict[str, Any] = {}
    configured: dict[str, int] = {}
    notes: list[str] = []

    if product in ("all", "abb"):
        abb = abb_tasks(client)
        tasks += abb
        configured["abb"] = len(abb)

    if product in ("all", "m365"):
        snap = _m365_snapshot(client)
        if snap is not None:
            tasks += snap["tasks"]
            configured["m365"] = len(snap["tasks"])
            usage["m365"] = snap["usage"]
            if not snap["tasks"]:
                notes.append(
                    "Microsoft 365 está instalado y su API responde, pero no se han "
                    "hecho pruebas con tareas reales (no hay tareas configuradas)."
                )

    if product in ("all", "gws"):
        snap = _gws_snapshot(client)
        if snap is not None:
            tasks += snap["tasks"]
            configured["gws"] = len(snap["tasks"])
            usage["gws"] = snap["usage"]
            if not snap["tasks"]:
                notes.append(
                    "Google Workspace está instalado y su API responde, pero no se han "
                    "hecho pruebas con tareas reales (no hay tareas configuradas)."
                )

    by_product: dict[str, int] = {}
    problems = []
    problem_tokens = ("error", "fail", "partial", "abort", "cancel", "warn", "degraded")
    for task in tasks:
        by_product[task["product"]] = by_product.get(task["product"], 0) + 1
        status = str(task.get("status") or task.get("last_result") or "").lower()
        if any(token in status for token in problem_tokens):
            problems.append(task)

    verification = {"abb": "probado con tareas reales" if configured.get("abb") else "sin tareas"}
    if "m365" in configured:
        verification["m365"] = "API comprobada; sin pruebas con tareas reales"
    if "gws" in configured:
        verification["gws"] = "API comprobada; sin pruebas con tareas reales"

    return {
        "count": len(tasks),
        "by_product": by_product,
        "configured": configured,
        "verification": verification,
        "packages": {
            "abb": client.has_api(ABB_TASK_API),
            "m365": client.has_api(M365_API),
            "gws": gws_namespace(client),
        },
        "service_usage": usage,
        "problems": problems,
        "notes": notes,
        "tasks": tasks,
    }


def backup_logs(client: SynoClient, product: str = "all", level: str = "error",
                hours: int | None = 24, limit: int = 50,
                task_id: int | None = None) -> dict[str, Any]:
    product = (product or "all").lower()
    from_date = _epoch(hours)
    logs: list[dict[str, Any]] = []
    notes: list[str] = []

    if product in ("all", "abb") and client.has_api(ABB_LOG_API):
        filt: dict[str, Any] = {}
        if from_date:
            filt["from_timestamp"] = from_date
        if level in LOG_LEVEL.values():
            filt["log_level"] = {v: k for k, v in LOG_LEVEL.items()}[level]
        params: dict[str, Any] = {
            "offset": 0, "limit": limit, "filter": json.dumps(filt),
        }
        if task_id is not None:
            params["task_id"] = task_id
        data = client.call(ABB_LOG_API, "list_log", version=1, **params) or {}
        for entry in data.get("logs") or []:
            logs.append({
                "product": "abb",
                "time": ts(entry.get("log_time")),
                "level": LOG_LEVEL.get(entry.get("log_level"), entry.get("log_level")),
                "task": entry.get("task_name"),
                "task_id": entry.get("task_id"),
                "device": entry.get("device_name"),
                "error_code": entry.get("error_code"),
                "log_type": entry.get("log_type"),
                "message": entry.get("description") or entry.get("message"),
            })

    if product in ("all", "m365") and client.has_api(M365_API):
        data = client.call(M365_API, "get_general_log", version=1, offset=0, limit=limit) or {}
        for entry in data.get("logs") or []:
            if from_date and (entry.get("timestamp") or 0) < from_date:
                continue
            log_type = entry.get("log_type")
            derived = {0: "info", 1: "warning", 2: "error"}.get(log_type, log_type)
            if level and level != "all" and derived != level:
                continue
            logs.append({
                "product": "m365",
                "time": ts(entry.get("timestamp")),
                "level": derived,
                "task_id": entry.get("task_id"),
                "error_code": entry.get("error_code"),
                "message": entry.get("description"),
            })

    if product in ("all", "gws"):
        ns = gws_namespace(client)
        if ns:
            for method in ("get_general_log", "get_package_log", "list_log"):
                try:
                    data = client.call(ns, method, version=1, offset=0, limit=limit) or {}
                except SynoError as exc:
                    if exc.code in (101, 102, 103, 104):
                        continue
                    raise
                for entry in data.get("logs") or []:
                    logs.append({
                        "product": "gws",
                        "time": ts(entry.get("timestamp") or entry.get("log_time")),
                        "level": entry.get("level") or LOG_LEVEL.get(entry.get("log_level")),
                        "task_id": entry.get("task_id"),
                        "error_code": entry.get("error_code"),
                        "message": entry.get("description") or entry.get("message"),
                    })
                break
        elif product == "gws":
            notes.append("No se detectó el paquete Active Backup for Google Workspace.")

    logs.sort(key=lambda item: item.get("time") or "", reverse=True)
    return {"count": len(logs), "logs": logs[:limit], "notes": notes}


def backup_versions(client: SynoClient, task_id: int,
                    product: str = "abb", limit: int = 50) -> dict[str, Any]:
    product = (product or "abb").lower()
    if product == "abb":
        if not client.has_api(ABB_VERSION_API):
            return {"count": 0, "versions": [], "note": "ABB no instalado"}
        data = client.call(
            ABB_VERSION_API, "list", version=1, task_id=task_id, offset=0, limit=limit,
        ) or {}
        versions = [
            {
                "id": v.get("version_id"),
                "folder": v.get("folder_name"),
                "status": v.get("status"),
                "start": ts(v.get("time_start")),
                "end": ts(v.get("time_end")),
                "size": human_bytes(v.get("used_size")),
                "snapshot": v.get("is_snapshot"),
                "locked": v.get("locked"),
            }
            for v in data.get("versions") or []
        ]
        return {"count": len(versions), "versions": versions}

    if product == "m365":
        return {
            "count": 0,
            "versions": [],
            "note": "Active Backup for Microsoft 365 no expone restore points por esta API; "
                    "usa backup_logs o la consola de ABM.",
        }

    ns = gws_namespace(client)
    if product == "gws" and ns:
        for method in ("list_versions", "get_versions"):
            try:
                data = client.call(ns, method, version=1, task_id=task_id, limit=limit, offset=0) or {}
                return {"count": len(data.get("versions") or []), "versions": data.get("versions") or []}
            except SynoError as exc:
                if exc.code in (102, 103, 104):
                    continue
                raise
    return {"count": 0, "versions": [], "note": f"producto no soportado: {product}"}


def backup_summary(client: SynoClient) -> dict[str, Any]:
    """Resumen compacto: paquetes, tareas, problemas y errores de 24 h."""
    status = backup_status(client)
    errors = backup_logs(client, level="error", hours=24, limit=20)
    return {
        "packages": status["packages"],
        "totals": status["by_product"],
        "tasks_with_problems": status["problems"],
        "errors_last_24h": errors["logs"],
        "task_count": status["count"],
        "tasks": status["tasks"],
    }
