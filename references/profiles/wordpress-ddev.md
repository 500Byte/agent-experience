# Perfil `wp-ddev`: Workspaces WordPress + DDEV / Clientes TEDUCAS

Cargar esta guía cuando `audit.py` active el perfil `wp-ddev` o trabajes en un workspace de cliente (`clientes/<dominio>/`) o monorepo con WordPress+DDEV.

## Fuentes primarias (nunca el README de plantilla)

| Hecho | Fuente primaria autorizada | Error típico si se lee el README |
|---|---|---|
| DDEV project name | `.ddev/config.yaml` (`name:`) | Quedarse con el nombre de otro cliente copiado de plantilla |
| URL local DDEV | `https://<name>.ddev.site` (derivada del `name:` real) | Apuntar `opencode.json` / `.mcp.json` a un dominio inexistente |
| Prefijo de tablas DB | `.env` (`*DB_PREFIX` / `*TABLE_PREFIX`) o `wp-config.php` | Mezclar prefijo local con prefijo de otro cliente o de producción |
| Usuario WP admin | `.env` / fuente real del sitio | Usar un usuario deducido o caducado |
| MCP configurados | `.mcp.json` y `opencode.json` | Asumir `teducas-kb` o `emcp` anunciados en docs pero no definidos |

## Reglas específicas del perfil

1. **Paridad de URLs DDEV (`wp.ddev_urls`):** toda URL `*.ddev.site` en `.mcp.json` / `opencode.json` debe coincidir exactamente con `name:` de `.ddev/config.yaml` (`FAIL` si difiere). Si un doc histórico menciona otro `*.ddev.site`, corrígelo o etiquétalo explícitamente como histórico (`WARN`).
2. **Prefijo DB con contexto de entorno (`wp.db_prefix`):**
   - El prefijo local vive en `.env` y en la tabla de hechos; los demás docs enlazan allí.
   - Una línea que documenta explícitamente **producción** (`prod`, `producción`, `principal`, `live`, `servidor`) o **niega** un prefijo (`"¡no \`wp_\`!"`) es legítima y no cuenta como contradicción.
   - Si >=2 docs versionados contradicen el prefijo local de `.env` → `FAIL`.
3. **Regla `teducas-kb` (`wp.teducas_kb`):**
   - En TEDUCAS, `teducas-kb` vive **exclusivamente en la raíz** (`teducas/`), nunca en `clientes/<dominio>/`.
   - Si un doc de cliente afirma que `teducas-kb` está disponible y no existe en `.mcp.json`/`opencode.json` → `FAIL`.
   - Una negación explícita (`"Este cliente no usa teducas-kb"`) es válida (`PASS`).
4. **Credenciales vacías en `.env` (`wp.env_empty`):** si `WP_URL=` o `SSH_HOST=` están vacíos en `.env`, anota `desconocido` en la tabla de hechos y pregunta al usuario; nunca los inventes.
5. **Bóvedas fuera de git (`ACCESOS.md`, `.env`):** contener credenciales reales en archivos excluidos por `.gitignore` es válido (`WARN` informativo en `audit.py`, nunca `FAIL`). Verifica siempre que `.gitignore` los cubre y nunca copies valores a docs versionados ni informes.
6. **Dead ends frecuentes de hosting:** comandos `sshpass` sin variables, rutas `~/domains/<otro>/public_html/` o menciones a backups inexistentes deben comprobarse o marcarse como `no verificado`.

## Monorepos híbridos (ej. frontend Next.js en raíz + WordPress/DDEV en `apps/cms/`)

Cuando el repo combina manifiestos de código en raíz (`package.json`) con `.ddev/config.yaml` dentro de un subdirectorio (`apps/cms/`), `audit.py` activa `wp-ddev` y `repo` en conjunto:

- Sigue marcando `FAIL` ante cualquier contradicción real de URLs DDEV, `teducas-kb` fantasma o secretos.
- Omite `WARN` falsos por falta de `.env` con `DB_PREFIX` en raíz o por ausencia de `*.ddev.site` en `opencode.json` cuando el MCP local no es EMCP.
