# Política de seguridad

## Cómo reportar

Abre un aviso privado de seguridad en GitHub o escribe al mantenedor. No abras
un issue público para una vulnerabilidad.

## Modelo de amenazas

Este servidor guarda credenciales de una cuenta **administradora de DSM**,
porque la API web de Synology exige ese grupo para almacenamiento, usuarios y
backups. Trata el proceso y su entorno como tratarías una shell de root en el
NAS.

- El servidor es de solo lectura por construcción: ninguna herramienta apunta a
  un endpoint que modifique estado.
- `raw_api_call` puede alcanzar cualquier endpoint *de lectura* y está
  desactivado por defecto. No puede escalar más allá de la cuenta configurada.
- Las credenciales nunca se escriben en logs ni se devuelven en las herramientas.
- Prefiere HTTPS con una CA fijada (`SYNO_CA_BUNDLE`). Desactivar la verificación
  (`SYNO_VERIFY_SSL=false`) abre la puerta a un MITM y registra un aviso en cada
  arranque.
- Si usas el transporte HTTP, termina TLS y autentica en un proxy inverso. El
  servidor MCP no tiene capa de autenticación propia.

## Fuera de alcance

Vulnerabilidades en el propio DSM, en la dependencia `fastmcp` o las
consecuencias de dar a la cuenta configurada más privilegios de los necesarios.
