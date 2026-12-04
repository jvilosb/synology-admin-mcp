"""Sonda de compatibilidad: descubre qué APIs expone tu DSM.

Uso:
    synology-admin-probe                # resumen legible
    synology-admin-probe --json out.json

No modifica nada: solo llama a métodos de lectura.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from .client import SynoClient, SynoError
from .config import Settings
from .tools import backups, logs, storage

GWS_METHODS = (
    "list_tasks", "get_tasks", "list", "get_general_log", "get_package_log",
    "list_log", "get_all_log", "list_versions", "get_versions", "get_setting",
    "get_worker_count",
)
LOG_VARIANTS = (
    {"offset": 0, "limit": 5},
    {"offset": 0, "limit": 5, "type": "all"},
    {"offset": 0, "limit": 5, "logtype": "all"},
    {"offset": 0, "limit": 5, "type": "error"},
)


def _shape(value: Any, depth: int = 0) -> Any:
    """Estructura sin datos: claves y tipos, para no volcar información sensible."""
    if depth >= 3:
        return type(value).__name__
    if isinstance(value, dict):
        return {k: _shape(v, depth + 1) for k, v in list(value.items())[:15]}
    if isinstance(value, list):
        return [_shape(value[0], depth + 1)] if value else []
    if isinstance(value, (str, int, float, bool)) or value is None:
        return type(value).__name__
    return type(value).__name__


def _try(client: SynoClient, api: str, method: str, **params: Any) -> dict[str, Any]:
    try:
        data = client.call(api, method, **params)
        return {"ok": True, "data": data}
    except SynoError as exc:
        return {"ok": False, "code": exc.code, "error": str(exc)}


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    out_path = None
    if "--json" in argv:
        idx = argv.index("--json")
        if idx + 1 < len(argv):
            out_path = argv[idx + 1]

    settings = Settings.from_env()
    client = SynoClient(
        host=settings.host, port=settings.port, user=settings.user,
        password=settings.password, https=settings.https, verify_ssl=settings.verify_ssl,
        ca_bundle=settings.ca_bundle, otp_code=settings.otp_code,
        timeout=settings.timeout, allow_http=settings.allow_insecure_http,
    )
    client.login()
    info = client.api_info()
    report: dict[str, Any] = {"host": settings.host, "api_count": len(info), "sections": {}}

    print(f"OK login en {settings.host} · {len(info)} APIs anunciadas\n")

    # 1) Namespaces relevantes
    print("== Namespaces relevantes ==")
    relevant = {}
    for needle in ("ActiveBackup", "Office365", "Google", "GSuite", "GWS",
                   "Storage", "Share", "Core.User", "Core.Group",
                   "TaskScheduler", "Log"):
        names = client.find_apis(needle)
        relevant[needle] = names
        print(f"  {needle:15} {len(names):3}  {', '.join(names[:8])}{' …' if len(names) > 8 else ''}")
    report["sections"]["namespaces"] = relevant

    # 2) Google Workspace / M365
    print("\n== Active Backup Google Workspace ==")
    ns = backups.gws_namespace(client)
    gws: dict[str, Any] = {"namespace": ns, "methods": {}}
    if ns:
        print(f"  namespace detectado: {ns}")
        for method in GWS_METHODS:
            result = _try(client, ns, method)
            gws["methods"][method] = {
                "ok": result["ok"],
                "code": result.get("code"),
                "shape": _shape(result.get("data")) if result["ok"] else None,
            }
            state = "OK" if result["ok"] else f"code={result.get('code')}"
            print(f"   - {method:18} {state}")
            if result["ok"]:
                print(f"     shape: {json.dumps(_shape(result['data']), ensure_ascii=False)[:300]}")
    else:
        print("  no detectado (¿paquete no instalado o nombre distinto?)")
    report["sections"]["gws"] = gws

    # 3) Logs del sistema
    print("\n== Logs del sistema ==")
    log_report = {}
    for api, method in logs.CANDIDATES:
        if not client.has_api(api):
            print(f"  {api}: no existe")
            log_report[api] = {"present": False}
            continue
        for variant in LOG_VARIANTS:
            result = _try(client, api, method, **variant)
            key = f"{api} {json.dumps(variant)}"
            log_report[key] = {
                "ok": result["ok"], "code": result.get("code"),
                "shape": _shape(result.get("data")) if result["ok"] else None,
            }
            if result["ok"]:
                print(f"  {api} {variant} → OK")
                print(f"     {json.dumps(_shape(result['data']), ensure_ascii=False)[:400]}")
                break
            print(f"  {api} {variant} → {result.get('code')}")
    report["sections"]["logs"] = log_report

    # 4) Almacenamiento y backups reales
    print("\n== Almacenamiento ==")
    try:
        st = storage.storage_status(client)
        print(f"  discos={len(st['disks'])} pools={len(st['pools'])} volúmenes={len(st['volumes'])} "
              f"salud={st['health']}")
        report["sections"]["storage"] = {
            "disks": st["disks"][:2], "pools": st["pools"][:2], "volumes": st["volumes"][:2],
        }
    except SynoError as exc:
        print(f"  ERROR: {exc}")
        report["sections"]["storage"] = {"error": str(exc)}

    print("\n== Backups ==")
    try:
        status = backups.backup_status(client)
        print(f"  paquetes={status['packages']} tareas={status['by_product']}")
        report["sections"]["backups"] = {
            "packages": status["packages"],
            "tasks": status["tasks"][:3],
        }
        for task in status["tasks"][:3]:
            print(f"   - [{task['product']}] {task.get('name')} status={task.get('status')} "
                  f"último={task.get('last_backup')}")
    except SynoError as exc:
        print(f"  ERROR: {exc}")
        report["sections"]["backups"] = {"error": str(exc)}

    print("\n== Muestra de logs de backup ==")
    try:
        blog = backups.backup_logs(client, hours=168, limit=5)
        print(f"  {blog['count']} entradas")
        for entry in blog["logs"][:3]:
            print(f"   - {entry.get('time')} [{entry.get('product')}/{entry.get('level')}] "
                  f"{(entry.get('message') or '')[:100]}")
        report["sections"]["backup_logs"] = blog["logs"][:5]
    except SynoError as exc:
        print(f"  ERROR: {exc}")

    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2, default=str)
        print(f"\nInforme escrito en {out_path}")
    client.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
