"""Tareas programadas y su historial de ejecución."""

from __future__ import annotations

from typing import Any

from ..client import SynoClient, SynoError

TASK_API = "SYNO.Core.TaskScheduler"


def list_tasks(client: SynoClient, include_disabled: bool = True,
               limit: int = 200) -> dict[str, Any]:
    # En DSM 7.1 el método solo existe en v1 (v3 devuelve error 103).
    data = client.call(
        TASK_API, "list", version=1, sort_by="next_trigger_time",
        sort_direction="ASC", offset=0, limit=limit,
    ) or {}
    tasks = []
    for task in data.get("tasks") or []:
        if not include_disabled and not task.get("enable"):
            continue
        tasks.append({
            "id": task.get("id"),
            "name": task.get("name"),
            "type": task.get("type"),
            "owner": task.get("owner") or task.get("real_owner"),
            "enabled": task.get("enable"),
            "next_run": task.get("next_trigger_time"),
            "action": (task.get("action") or "")[:300],
            "editable": task.get("can_edit"),
        })
    result = {"count": len(tasks), "tasks": tasks}
    if not tasks:
        result["note"] = "DSM no devolvió tareas programadas para esta cuenta."
    return result


def task_history(client: SynoClient, task_id: int, limit: int = 20) -> dict[str, Any]:
    try:
        data = client.call(TASK_API, "get_history_status_list", version=1, id=task_id) or {}
    except SynoError as exc:
        if exc.code in (101, 102, 103, 104, 4800):
            return {
                "task_id": task_id, "results": [],
                "note": "Este DSM no expone el historial de esta tarea por API.",
            }
        raise
    results = []
    for entry in (data if isinstance(data, list) else data.get("results") or [])[:limit]:
        if not isinstance(entry, dict):
            continue
        results.append({
            "start": entry.get("start_time"),
            "end": entry.get("stop_time"),
            "exit_code": entry.get("exit_code"),
            "exit_type": entry.get("exit_type"),
            "ok": entry.get("exit_code") in (0, "0"),
        })
    return {"task_id": task_id, "count": len(results), "results": results}


def failing_tasks(client: SynoClient, limit: int = 20) -> dict[str, Any]:
    """Tareas cuya última ejecución terminó con código != 0."""
    tasks = (client.call(TASK_API, "list", version=1, offset=0, limit=200) or {}).get("tasks") or []
    failures = []
    for task in tasks:
        if not task.get("enable"):
            continue
        history = task_history(client, int(task.get("id")), limit=1)
        last = (history.get("results") or [None])[0]
        if last and not last["ok"]:
            failures.append({
                "id": task.get("id"), "name": task.get("name"),
                "type": task.get("type"), "last_run": last,
            })
    return {"count": len(failures), "failures": failures[:limit]}
