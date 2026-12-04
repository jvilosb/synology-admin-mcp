# Contribuir

Gracias por ayudar. Este proyecto existe porque la API interna de Synology no
está documentada y cada versión de DSM es un poco distinta.

## Lo más útil que puedes aportar

1. **Informes del probe.** Ejecuta `synology-admin-probe --json informe.json` en
   tu NAS, revísalo (contiene estructura, no valores) y adjúntalo a un issue.
   Así descubrimos qué endpoints de logs y qué namespace de Google Workspace
   existen en el mundo real.
2. **Nuevas herramientas de solo lectura**, con una pregunta clara que respondan.
3. **Normalizadores** para variaciones de payload entre versiones de DSM.

## Reglas

- Solo lectura. Se rechazan PRs que añadan rutas de creación, modificación,
  borrado, restauración o reinicio.
- Nada de secretos en código, fixtures, logs ni issues. Oculta hostnames si hace
  falta.
- Una herramienta por pregunta, salida compacta y unidades legibles.
- Los tests deben pasar sin NAS: usa fixtures y el cliente falso de
  `tests/test_tools.py`.

## Entorno

```bash
pip install -e ".[dev]"
pytest
ruff check .
```
