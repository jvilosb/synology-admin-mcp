# Synology Admin MCP

[![CI](https://github.com/jvilosb/synology-admin-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/jvilosb/synology-admin-mcp/actions/workflows/ci.yml)

**Servidor [MCP](https://modelcontextprotocol.io) de solo lectura para Synology NAS (DSM 7.x).**
Da a Claude, Cursor, OpenCode o cualquier cliente MCP acceso al NAS: usuarios,
carpetas compartidas, permisos, discos y RAID, tareas de Active Backup
(Business, Microsoft 365 y Google Workspace), tareas programadas y logs — sin
darle al modelo la capacidad de cambiar nada.

> Synology no tiene MCP oficial ni documentación pública de la mayoría de estas
> APIs. Este proyecto envuelve la API web interna de DSM (`/webapi`) y devuelve
> JSON compacto y legible para el modelo, en lugar de volcar las respuestas
> crudas de DSM.

```text
Tú:   "¿cómo está el NAS?"
LLM → nas_overview, storage_status, backup_status, recent_errors
    → "DS923+, DSM 7.2.1, 38 °C, 2 volúmenes al 41 %. RAID SHR sin degradar.
       La tarea ABB 'Servidores VMware' falló anoche."
```

## ¿Por qué otro MCP de Synology?

Existen envoltorios genéricos que exponen todos los métodos de `synology-api`
como herramientas (cientos). Eso llena la ventana de contexto, mezcla lectura y
escritura y aun así se deja fuera el paquete que Synology no envuelve:
**Active Backup for Google Workspace**.

Este servidor hace lo contrario:

| | Envoltorios genéricos | Synology Admin MCP |
|---|---|---|
| Herramientas | 600+, una por método | ~20 curadas, orientadas a preguntas |
| Acciones destructivas | presentes (con flag) | **ninguna, por diseño** |
| Salida | payloads crudos de DSM | normalizada y con unidades legibles |
| Backup de Google Workspace | ✗ | ✓ (autodescubrimiento del namespace) |
| Modo diagnóstico | ✗ | `api_catalog`, `raw_api_call` (opt-in) |

## Herramientas

### Salud y recursos
| Herramienta | Qué responde |
|---|---|
| `nas_overview` | Modelo, versión de DSM, uptime, temperatura, CPU/RAM/almacenamiento |
| `system_utilization` | CPU, memoria, red y discos en vivo |
| `installed_packages` | Paquetes de backup, snapshots y logs instalados |

### Almacenamiento
| Herramienta | Qué responde |
|---|---|
| `storage_status` | Discos, pools RAID y volúmenes con salud y ocupación |
| `storage_disks` | Modelo, tamaño, SMART, temperatura y sectores malos por disco |
| `volume_usage` | Ocupación por volumen y cuotas de carpetas compartidas |

### Usuarios, carpetas y permisos
| Herramienta | Qué responde |
|---|---|
| `list_users` / `list_groups` | Cuentas locales y grupos, con pertenencia |
| `list_shares` | Carpetas compartidas, cifrado, ACL y cuota |
| `share_permissions(share)` | ACEs de usuarios y grupos sobre una carpeta |
| `user_access(username)` | A qué carpetas accede un usuario, uniendo sus grupos |

### Backups
| Herramienta | Qué responde |
|---|---|
| `backup_status(product)` | Tareas de ABB / Microsoft 365 / Google Workspace y problemas |
| `backup_versions(task_id)` | Restore points de una tarea |
| `backup_logs(...)` | Errores y avisos de backup en una ventana temporal |

### Automatización e incidentes
| Herramienta | Qué responde |
|---|---|
| `scheduled_tasks` / `task_history` / `failing_tasks` | Tareas programadas y códigos de salida |
| `dsm_logs` / `recent_errors` | Logs del sistema y vista unificada de errores |

### Diagnóstico
| Herramienta | Qué responde |
|---|---|
| `api_catalog(filter)` | APIs que expone tu DSM, con versiones |
| `raw_api_call(...)` | Cualquier endpoint de lectura — requiere `SYNO_MCP_ALLOW_RAW=1` |

## Instalación

Requiere Python 3.10 o superior.

```bash
git clone https://github.com/jvilosb/synology-admin-mcp.git
cd synology-admin-mcp
python -m venv .venv
. .venv/bin/activate
pip install -e .
```

### Configuración

```bash
cp .env.example .env
$EDITOR .env
```

| Variable | Defecto | Notas |
|---|---|---|
| `SYNO_HOST` | — | IP o hostname |
| `SYNO_PORT` | `5001` | `5000` solo con `SYNO_ALLOW_INSECURE_HTTP=1` |
| `SYNO_USER` | — | Debe pertenecer al grupo **administrators** |
| `SYNO_PASSWORD` | — | |
| `SYNO_HTTPS` | `true` | |
| `SYNO_VERIFY_SSL` | `true` | Mejor `SYNO_CA_BUNDLE` que desactivar |
| `SYNO_CA_BUNDLE` | — | PEM de tu CA interna |
| `SYNO_OTP_CODE` | — | Código 2FA (caduca en ~30 s) |
| `SYNO_MCP_ALLOW_RAW` | `false` | Habilita `raw_api_call` |
| `SYNO_ENV_FILE` | — | Ruta a un archivo de variables (modo 600) |

El servidor no carga `.env` por su cuenta (los clientes MCP no siempre heredan
la shell). Exporta las variables en la configuración del cliente o apunta
`SYNO_ENV_FILE` a un archivo con permisos `600`.

### Comprobar la conexión

```bash
synology-admin-probe
```

Imprime qué APIs relevantes expone tu NAS, prueba los endpoints de logs y el
namespace de Google Workspace, y con `--json informe.json` escribe un informe
sin datos sensibles. **Si algo no funciona en tu versión de DSM, ese informe es
lo que hay que adjuntar a un issue.**

## Conectar con tu cliente MCP

### OpenCode (`opencode.json`)

```json
{
  "mcp": {
    "synology": {
      "type": "local",
      "command": ["/ruta/al/.venv/bin/synology-admin-mcp"],
      "environment": {
        "SYNO_HOST": "192.168.1.10",
        "SYNO_PORT": "5001",
        "SYNO_USER": "api-readonly",
        "SYNO_PASSWORD": "...",
        "SYNO_CA_BUNDLE": "/etc/ssl/certs/synology-ca.pem"
      }
    }
  }
}
```

### Claude Desktop / Cursor

```json
{
  "mcpServers": {
    "synology": {
      "command": "/ruta/al/.venv/bin/synology-admin-mcp",
      "env": {
        "SYNO_HOST": "192.168.1.10",
        "SYNO_PORT": "5001",
        "SYNO_USER": "api-readonly",
        "SYNO_PASSWORD": "..."
      }
    }
  }
}
```

### Docker

```bash
docker build -t synology-admin-mcp .
docker run --rm -i \
  -e SYNO_HOST=192.168.1.10 -e SYNO_USER=api-readonly \
  -e SYNO_PASSWORD=... -e SYNO_CA_BUNDLE=/certs/ca.pem \
  -v /etc/ssl/certs/synology-ca.pem:/certs/ca.pem:ro \
  synology-admin-mcp
```

### Transporte HTTP remoto

```bash
SYNO_MCP_TRANSPORT=http SYNO_MCP_HOST=127.0.0.1 SYNO_MCP_PORT=8765 synology-admin-mcp
```

Ponlo detrás de un proxy inverso con autenticación: el servidor no tiene capa
de autenticación propia y guarda credenciales de administrador del NAS.

## Modelo de seguridad

- **Solo lectura.** No existe ninguna ruta para crear, modificar, borrar,
  restaurar o reiniciar.
- **Hoy no se puede aplicar mínimo privilegio.** DSM exige una cuenta del grupo
  `administrators` para casi todos estos endpoints. Crea una cuenta dedicada,
  con contraseña larga y aleatoria, y guárdala en el llavero del sistema o en un
  gestor de secretos, no en un archivo que se suba al repositorio.
- Las credenciales viajan en el cuerpo del POST sobre HTTPS. La verificación TLS
  está activada por defecto; con certificado autofirmado usa `SYNO_CA_BUNDLE`
  (o un opt-out explícito que registra un aviso).
- El servidor nunca escribe en logs la contraseña, el SID ni el token.
- `raw_api_call` está desactivado por defecto y no puede saltarse los permisos
  de DSM.

## Google Workspace: autodescubrimiento

El paquete de Synology cambió de nombre dos veces (G Suite → Google Workspace) y
su namespace no está en ningún envoltorio público. El servidor lo busca en
`SYNO.API.Info`:

```text
SYNO.ActiveBackupGoogleWorkspace
SYNO.ActiveBackup.GoogleWorkspace
SYNO.ActiveBackup.GSuite
SYNO.ActiveBackup.GWS
```

Si ninguno coincide, busca cualquier API `SYNO.ActiveBackup*` cuyo nombre
contenga `google`, `gsuite` o `gws`. La normalización acepta las formas
habituales de DSM.

> **Estado:** en DSM 7.1.1 el paquete usa el namespace histórico
> `SYNO.ActiveBackupGSuite` y responde a `list_tasks` y `get_general_log`. Se
> detecta y consulta correctamente. Para validar la normalización de tareas hace
> falta al menos una tarea de backup creada; con el paquete recién instalado la
> API devuelve `tasks: []`.

## Compatibilidad

| DSM | Estado |
|---|---|
| 7.1.1 | **Verificado** — ver `docs/COMPATIBILITY.md` |
| 7.2 | Debería funcionar |
| 7.3 | Sin probar |
| 6.2 | No soportado (otra autenticación y otro layout de API) |

Probado contra un NAS real con DSM 7.1.1 (usuarios, shares, permisos,
almacenamiento, tareas/versiones/logs de ABB, logs del sistema y paquetes).
### Estado de verificación

| Parte | API comprobada | Pruebas con datos reales |
|---|---|---|
| Usuarios, grupos, shares y permisos | Sí | Sí |
| Discos, pools, volúmenes y SMART | Sí | Sí |
| Tareas, versiones y logs de ABB | Sí | Sí |
| Logs del sistema y tareas programadas | Sí | Sí |
| ABB Microsoft 365 | Sí (namespace y métodos) | **No**: hay información de la API y el código está implementado, pero no hay tareas ni cuentas creadas con las que probar |
| ABB Google Workspace | Sí (`SYNO.ActiveBackupGSuite`) | **No**: misma situación |

En resumen: **hay información de la API y soporte implementado para Microsoft 365
y Google Workspace, pero las pruebas con tareas reales no se hicieron.** La
herramienta `backup_status` devuelve los campos `verification` y `notes` para
dejarlo claro en cada consulta.

Todo depende de APIs no documentadas: Synology puede cambiarlas en cualquier
actualización. Por eso existen `api_catalog`, el probe y
[`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md), que recoge las particularidades
de cada versión.

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

Los tests usan fixtures grabados y un transporte falso; no hace falta un NAS.

## Hoja de ruta

- [ ] Estado de Hyper Backup y Snapshot Replication
- [ ] Inventario de Docker / Container Manager
- [ ] Permisos ACL por subcarpeta (no solo por share)
- [ ] `/metrics` estilo Prometheus en modo HTTP
- [ ] Validar Google Workspace contra más versiones de DSM

## Créditos

El cliente de DSM nació como [`SynoABB`](https://github.com/jvilosb/api-synology-abb-birman),
del mismo autor. Los nombres de API y las formas de los payloads se contrastaron
con [`synology-api`](https://github.com/N4S4/synology-api) (MIT).

## Licencia

MIT
