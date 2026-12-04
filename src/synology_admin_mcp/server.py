"""Servidor MCP de solo lectura para Synology DSM.

Transporte por defecto: stdio (Claude Desktop, Cursor, OpenCode…).
Para HTTP: SYNO_MCP_TRANSPORT=http SYNO_MCP_HOST=127.0.0.1 SYNO_MCP_PORT=8765
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fastmcp import FastMCP
from pydantic import Field

from .client import SynoError
from .config import Settings
from .runtime import get_client
from .tools import backups, discover, identity, logs, storage, system, tasks

INSTRUCTIONS = """\
Acceso de solo lectura a un Synology NAS (DSM 7.x) mediante su API web interna.

Usa estas herramientas para responder sobre el NAS en lugar de improvisar:
- salud y recursos: nas_overview, system_utilization, storage_status, storage_disks
- personas y accesos: list_users, list_groups, list_shares, share_permissions, user_access
- backups: backup_status, backup_versions, backup_logs  (ABB, Microsoft 365, Google Workspace)
- automatización: scheduled_tasks, task_history, failing_tasks
- incidentes: recent_errors, dsm_logs, installed_packages
- diagnóstico: api_catalog, raw_api_call (solo si el administrador lo habilitó)

Todas las herramientas son de solo lectura: no hay forma de cambiar, borrar ni
restaurar nada. Si una herramienta devuelve {"ok": false, ...}, informa del error
y de la API/método que falló en lugar de reintentar a ciegas.
"""

mcp = FastMCP(name="synology-admin", instructions=INSTRUCTIONS)


def _run(fn, *args, **kwargs) -> dict[str, Any]:
    """Ejecuta y convierte errores de DSM en resultados estructurados."""
    try:
        return {"ok": True, **fn(*args, **kwargs)}
    except SynoError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "code": exc.code,
            "api": exc.api,
            "method": exc.method,
        }
    except ValueError as exc:  # configuración incompleta
        return {"ok": False, "error": str(exc)}


def _client():
    return get_client()


# --------------------------------------------------------------------- sistema

@mcp.tool
def nas_overview() -> dict[str, Any]:
    """Modelo, versión de DSM, uptime, temperatura, CPU, memoria y espacio.

    Úsala como primera llamada para saber con qué NAS estás hablando.
    """
    return _run(system.system_overview, _client())


@mcp.tool
def system_utilization() -> dict[str, Any]:
    """Uso actual de CPU, memoria, red, discos y espacio (incluye valores legibles)."""
    return _run(system.utilization_snapshot, _client())


@mcp.tool
def installed_packages(
    name_filter: Annotated[str | None, Field(description="Filtro por nombre, p. ej. 'backup'")] = None,
) -> dict[str, Any]:
    """Paquetes instalados relacionados con backup, snapshots y logs."""
    return _run(system.packages, _client(), name_filter=name_filter)


# --------------------------------------------------------------------- almacenamiento

@mcp.tool
def storage_status() -> dict[str, Any]:
    """Discos, grupos RAID/pools y volúmenes en una sola vista, con salud y ocupación."""
    return _run(storage.storage_status, _client())


@mcp.tool
def storage_disks() -> dict[str, Any]:
    """Detalle por disco: modelo, tamaño, estado SMART, temperatura y sectores malos."""
    return _run(storage.storage_disks, _client())


@mcp.tool
def volume_usage() -> dict[str, Any]:
    """Ocupación por volumen y cuotas de carpetas compartidas."""
    return _run(storage.volume_usage, _client())


# --------------------------------------------------------------------- identidad

@mcp.tool
def list_users() -> dict[str, Any]:
    """Usuarios locales: nombre, descripción, email, estado y grupos."""
    return _run(identity.list_users, _client())


@mcp.tool
def list_groups() -> dict[str, Any]:
    """Grupos locales del NAS."""
    return _run(identity.list_groups, _client())


@mcp.tool
def list_shares() -> dict[str, Any]:
    """Carpetas compartidas: volumen, cifrado, ACL, papelera y cuota."""
    return _run(identity.list_shares, _client())


@mcp.tool
def share_permissions(
    share: Annotated[str, Field(description="Nombre exacto de la carpeta compartida")],
    include_groups: Annotated[bool, Field(description="Incluir ACEs de grupos")] = True,
) -> dict[str, Any]:
    """Permisos (ACEs) de usuarios y grupos sobre una carpeta compartida."""
    return _run(identity.share_permissions, _client(), share=share, include_groups=include_groups)


@mcp.tool
def user_access(
    username: Annotated[str, Field(description="Usuario local, p. ej. 'ana'")],
) -> dict[str, Any]:
    """A qué carpetas accede un usuario y con qué nivel, uniendo sus grupos."""
    return _run(identity.user_access, _client(), username=username)


# --------------------------------------------------------------------- backups

@mcp.tool
def backup_status(
    product: Annotated[str, Field(description="abb | m365 | gws | all")] = "all",
) -> dict[str, Any]:
    """Tareas de Active Backup (Business, Microsoft 365, Google Workspace) y su estado.

    ABB está probado con tareas reales. En Microsoft 365 y Google Workspace la
    API está comprobada (namespace, listado y logs), pero no se han hecho
    pruebas con tareas reales: el campo `verification` y `notes` lo indican.
    """
    return _run(backups.backup_status, _client(), product=product)


@mcp.tool
def backup_versions(
    task_id: Annotated[int, Field(description="ID de tarea (ver backup_status)")],
    product: Annotated[str, Field(description="abb | m365 | gws")] = "abb",
    limit: Annotated[int, Field(description="Máximo de versiones")] = 50,
) -> dict[str, Any]:
    """Versiones/restore points de una tarea de backup."""
    return _run(backups.backup_versions, _client(), task_id=task_id, product=product, limit=limit)


@mcp.tool
def backup_logs(
    product: Annotated[str, Field(description="abb | m365 | gws | all")] = "all",
    level: Annotated[str, Field(description="error | warning | info")] = "error",
    hours: Annotated[int, Field(description="Ventana en horas (0 = sin límite)")] = 24,
    limit: Annotated[int, Field(description="Máximo de entradas")] = 50,
    task_id: Annotated[int | None, Field(description="Limitar a una tarea")] = None,
) -> dict[str, Any]:
    """Logs de Active Backup filtrados por nivel y ventana temporal."""
    return _run(
        backups.backup_logs, _client(), product=product, level=level,
        hours=hours or None, limit=limit, task_id=task_id,
    )


# --------------------------------------------------------------------- tareas

@mcp.tool
def scheduled_tasks(
    include_disabled: Annotated[bool, Field(description="Incluir tareas deshabilitadas")] = True,
    limit: Annotated[int, Field(description="Máximo de tareas")] = 200,
) -> dict[str, Any]:
    """Tareas programadas y activadas por evento: tipo, dueño, próxima ejecución."""
    return _run(tasks.list_tasks, _client(), include_disabled=include_disabled, limit=limit)


@mcp.tool
def task_history(
    task_id: Annotated[int, Field(description="ID de la tarea programada")],
    limit: Annotated[int, Field(description="Máximo de ejecuciones")] = 20,
) -> dict[str, Any]:
    """Historial de ejecuciones de una tarea con código de salida."""
    return _run(tasks.task_history, _client(), task_id=task_id, limit=limit)


@mcp.tool
def failing_tasks() -> dict[str, Any]:
    """Tareas habilitadas cuya última ejecución falló."""
    return _run(tasks.failing_tasks, _client())


# --------------------------------------------------------------------- logs

@mcp.tool
def dsm_logs(
    limit: Annotated[int, Field(description="Máximo de entradas")] = 100,
    hours: Annotated[int, Field(description="Ventana en horas (0 = sin límite)")] = 24,
) -> dict[str, Any]:
    """Logs del sistema DSM (los más recientes primero)."""
    return _run(logs.dsm_logs, _client(), limit=limit, hours=hours or None)


@mcp.tool
def recent_errors(
    limit: Annotated[int, Field(description="Máximo de entradas por fuente")] = 30,
    hours: Annotated[int, Field(description="Ventana en horas")] = 24,
) -> dict[str, Any]:
    """Errores recientes del sistema y de los backups, en una sola llamada."""
    client = _client()
    system_logs = _run(logs.dsm_logs, client, limit=limit, hours=hours)
    backup_logs_result = _run(
        backups.backup_logs, client, product="all", level="error", hours=hours, limit=limit,
    )
    return {
        "ok": system_logs.get("ok") and backup_logs_result.get("ok"),
        "window_hours": hours,
        "system": logs.errors_only(system_logs) if system_logs.get("ok") else system_logs,
        "backups": backup_logs_result,
    }


# --------------------------------------------------------------------- introspección

@mcp.tool
def api_catalog(
    filter: Annotated[str | None, Field(description="Subcadena del nombre de API")] = None,
) -> dict[str, Any]:
    """APIs que expone este DSM con sus versiones (para diagnosticar compatibilidad)."""
    return _run(discover.api_catalog, _client(), filter=filter)


@mcp.tool
def raw_api_call(
    api: Annotated[str, Field(description="Nombre exacto, p. ej. SYNO.Core.System")],
    method: Annotated[str, Field(description="Método, p. ej. info")],
    version: Annotated[int | None, Field(description="Versión (por defecto, la máxima)")] = None,
    params: Annotated[dict[str, Any] | None, Field(description="Parámetros extra")] = None,
) -> dict[str, Any]:
    """Llamada cruda de solo lectura a la Web API. Requiere SYNO_MCP_ALLOW_RAW=1."""
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not settings.allow_raw:
        return {"ok": False, "error": "raw_api_call deshabilitado (define SYNO_MCP_ALLOW_RAW=1)"}
    return _run(discover.raw_call, _client(), api=api, method=method, version=version, params=params)


def main() -> None:
    transport = os.getenv("SYNO_MCP_TRANSPORT", "stdio").lower()
    if transport in {"http", "streamable-http", "streamable_http"}:
        mcp.run(
            transport="http",
            host=os.getenv("SYNO_MCP_HOST", "127.0.0.1"),
            port=int(os.getenv("SYNO_MCP_PORT", "8765")),
        )
    elif transport == "sse":
        mcp.run(transport="sse", host=os.getenv("SYNO_MCP_HOST", "127.0.0.1"),
                port=int(os.getenv("SYNO_MCP_PORT", "8765")))
    else:
        mcp.run()


if __name__ == "__main__":
    main()
