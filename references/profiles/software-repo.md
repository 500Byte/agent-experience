# Perfil `repo`: Repositorios de software y monorepos

Cargar esta guía cuando `audit.py` active el perfil `repo` (Node/TS, Python, Rust, Go, Make/Just, Composer, Roku) para asegurar que un agente sin contexto pueda construir, probar y verificar cambios sin tropezar con comandos muertos.

## Contrato mínimo de AX en un repositorio de código

1. **Comandos respaldados por manifiestos (`repo.commands`):**
   - Todo comando citado en `AGENTS.md` (`npm run <x>`, `pnpm <x>`, `yarn <x>`, `bun run <x>`, `make <target>`, `./scripts/<file>`) debe existir realmente en `package.json`, `Makefile` o en disco.
   - Si renombras un script o borras un helper, actualiza `AGENTS.md` en el mismo cambio; `audit.py` marca `FAIL` en cuanto detecta un comando fantasma.
   - Subcomandos nativos del gestor (`npm test`, `npm install`, `pnpm install`, `bun install`) no requieren clave explícita en `scripts`.
2. **Loop de verificación / backpressure (`repo.backpressure`):**
   - Declara en `AGENTS.md` los comandos exactos y rápidos para que el agente verifique su propio trabajo: tests, lint, typecheck y build (ej. `pnpm typecheck && pnpm test`, `pytest`, `cargo test`, `go test ./...`).
   - Prefiere apuntar a un comando verificable antes que escribir reglas de estilo largas en Markdown.
3. **Plantilla de entorno (`.env.example` — `repo.env_example`):**
   - Si el repo usa `.env` en local, mantén un `.env.example` (o `.env.sample`) versionado con los nombres de variables sin valores reales, y confirma `.env` en `.gitignore`.
4. **Arquitectura no obvia (breve):**
   - Documenta solo las restricciones que un agente NO puede deducir leyendo `ls` (límites de red/SSRF, puertos fijos, qué capa es fuente de verdad, comandos prohibidos o destructivos). Evita repetir listados exhaustivos de carpetas que caducan rápido.
5. **Monorepos (`repo.monorepo_hint`):**
   - Para cada paquete activo bajo `apps/*`, `packages/*` o `"workspaces"` de `package.json`, inclúyelo en la tabla del `AGENTS.md` raíz o añade un `AGENTS.md` anidado (<80 líneas) con sus comandos propios.
6. **Gates estáticos y entorno reproducible (`repo.static_gates`, `repo.repro_env`):**
   - Si existe `tsconfig.json`, activar `"strict": true` en `compilerOptions` (evita bugs silenciosos de tipos/`any`).
   - Fijar lockfile (`pnpm-lock.yaml`, `package-lock.json`, `bun.lock`, `uv.lock`, `Cargo.lock`, `go.sum`) y versión de runtime (`.nvmrc`, `.python-version`, `mise.toml`, `engines`, `Dockerfile`/`devcontainer.json`).
   - En repos multi-agente o con CI (nivel **L3–L4**), añadir pre-commit/CI (`.github/workflows/`, `.pre-commit-config.yaml`, `.husky/`, `lefthook.yml`) con `audit.py . --strict`. En repos pequeños de una sola sesión, detenerse en **L2** es deliberado y óptimo.

## Niveles de madurez AX (`READINESS: L0–L4`, sin *vanity scores*)

`audit.py` deriva el nivel únicamente de gates mecánicos verificados:
- **L0 (`Unprepared`):** falta `AGENTS.md` o hay secretos literales.
- **L1 (`Foundational`):** existe `AGENTS.md`, pero quedan hallazgos `FAIL`.
- **L2 (`Documented`):** `0 FAIL` (óptimo para repos pequeños de una sesión).
- **L3 (`Standardized`):** L2 + paridad `CLAUDE.md` + backpressure declarado + entorno reproducible o gate estático.
- **L4 (`Guarded`):** L3 + `0 WARN` + guardrails mecánicos (CI/pre-commit, reglas *path-scoped* o hooks válidos).

## Paridad entre harnesses en repos de código

- **Archivo canónico:** `AGENTS.md` en la raíz (<=100–150 líneas).
- **Claude Code:** symlink `CLAUDE.md -> AGENTS.md` o adaptador `CLAUDE.md` <=25 líneas con `@AGENTS.md`. Evita mantener dos archivos independientes (causa habitual de drift entre Claude Code y OpenCode/`agy`).
- **MCP por proyecto:** si defines `.mcp.json` (Claude/Cursor) y `opencode.json` (OpenCode), mantén los mismos servidores en ambos (`mcp.declared` avisa con `WARN` si divergen) y usa siempre variables de entorno (`${VAR}` / `{env:VAR}`) en lugar de tokens literales.
- **Skills locales (si existen):** bajo `.agents/skills/<nombre>/SKILL.md` (con `SKILL.md` en mayúsculas) y listadas brevemente en `AGENTS.md`; si el repo solo usa skills globales de `~/.agents/skills/`, no hace falta crear carpeta local.
