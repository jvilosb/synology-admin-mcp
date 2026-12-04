# Notas de compatibilidad

Notas de campo de versiones reales de DSM. Añade una sección cuando verifiques
una versión nueva: es el conocimiento que le ahorra un día de pruebas al
siguiente colaborador.

## DSM 7.1.1 (verificado)

Paquetes instalados: Active Backup for Business, Active Backup for Microsoft
365, Active Backup for Google Workspace, Hyper Backup y Log Center.

| API | Hallazgo |
|---|---|
| `SYNO.Core.System.info` | El uptime es `up_time` en formato `"HH:MM:SS"` con horas acumuladas (`"100:30:00"`), no segundos. La RAM viene en **KB**. |
| `SYNO.Core.System.Utilization.get` | Los valores `memory_*` están en **KB**. `memory.real_usage` es un **porcentaje**, no bytes. Las cargas de CPU (`1min_load`, …) vienen multiplicadas por 100 (`188` → `1.88`). `space` es E/S de disco por volumen, **no** capacidad. |
| `SYNO.Storage.CGI.Storage.load_info` | Los pools están en `storagePools` (no en `pools`). El tipo de disco es `diskType`. El layout de pool/volumen es `raidType: "multiple"` + `device_type: "shr_without_disk_protect"`. |
| `SYNO.ActiveBackup.Task.list` | Solo la **versión 1** acepta `load_status/load_result/load_devices/load_versions`. La v2 devuelve error 103. El estado de la tarea es `null`; usa `last_result.status` (`2` éxito, `3` parcial, `4` fallo). |
| `SYNO.ActiveBackup.Log.list_log` | Solo **versión 1**. Devuelve `count` + `logs`; `log_level` es `0/1/2`. No hay `description`, solo `log_type` y `error_code`. |
| `SYNO.ActiveBackup.Version.list` | Solo **versión 1**. `used_size` es 0 cuando la deduplicación está activa. |
| `SYNO.ActiveBackup.Overview` | No expone `list` ni `get`; no confiar en ella. |
| `SYNO.Core.TaskScheduler.list` | Solo **versión 1**. La v3 devuelve error 103. `get_history_status_list` devuelve 4800 en esta versión. |
| `SYNO.Core.SyslogClient.Log.list` | El endpoint de logs que funciona. Respuesta: `items[{descr, level, logtype, orginalLogType, time, who}]` + `total/errorCount/warnCount/infoCount`. `SYNO.Core.System.Log` no existe aquí. |
| `SYNO.Core.User.get` | Devuelve `{"users": [...]}`, no un objeto de usuario. `additional=["groups"]` falla con 3106. |
| `SYNO.Core.Group.Member.list` | La única fuente fiable de pertenencia: `group=<nombre>` → `users[]`. |
| `SYNO.Core.Share.Permission.list` | Acepta `user_group_type=local_user/local_group`, `with_inherit`, `is_unite_permission`; devuelve ACEs, no permisos efectivos. |
| Login | `SYNO.API.Auth` v6, `session=webui`, `format=sid`, `enable_syno_token=yes`. Funciona con certificado autofirmado si fijas una CA. |

### Microsoft 365 y Google Workspace

| API | Hallazgo |
|---|---|
| `SYNO.ActiveBackupOffice365.list_tasks` | v1. Devuelve `tasks`, `users`, `event_log` y `service_usage[]` (10 tipos de servicio). |
| `SYNO.ActiveBackupOffice365.get_general_log` | v1, requiere `offset` y `limit`. Funciona con la instalación vacía (`logs: []`). |
| `SYNO.ActiveBackupOffice365.get_all_log` | Devuelve `114` sin tareas; no usar como fuente principal. |
| `SYNO.ActiveBackupGSuite` | Namespace real del paquete de Google Workspace (no `SYNO.ActiveBackup.GoogleWorkspace`). |
| `SYNO.ActiveBackupGSuite.list_tasks` | v1. Devuelve `tasks`, `users`, `event_log` y `service_usage[]` con `mydrive_storage` y `teamdrive_storage` (4 tipos). |
| `SYNO.ActiveBackupGSuite.get_general_log` | v1, requiere `offset` y `limit`. |
| `SYNO.ActiveBackupGSuite.list_log` / `list_versions` | No existen (error 103). |

**Limitación de la prueba:** ambos paquetes estaban recién instalados, sin
cuentas ni tareas configuradas (`tasks: []`). Hay información de la API y el
código está implementado: se validaron detección, namespace, listado, logs vacíos
y uso por servicio. **No se hicieron pruebas con tareas reales**, así que la
normalización de tareas y versiones no está verificada. `backup_status` lo
expone en `verification` y `notes`.

## Espera variaciones

DSM expone la misma función con nombres de método o versiones distintas según la
versión. Cuando una herramienta falle con código `103` (método no encontrado) o
`104` (versión no soportada), ejecuta `synology-admin-probe` y abre un issue con
el informe.
