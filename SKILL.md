---
name: agent-experience
description: >-
  Use when a workspace, client folder, or software repository/monorepo must be
  prepared or audited for context-free coding agents (internal AX / Agent
  Experience / experiencia de agentes) — "prepara el workspace para agentes",
  "audita AX", "onboarding de agentes", "AGENTS.md inflado o ausente",
  "CLAUDE.md y AGENTS.md divergen", "reglas en .claude/rules o .cursor/rules",
  "hooks rotos", "README de plantilla roto", "comandos o scripts rotos",
  "secretos en docs", "el agente eligió el DDEV/prefijo/usuario equivocado",
  "índice apunta a ficheros que no existen". Not for public web AEO.
license: MIT
metadata:
  version: 1.1.0
---

# agent-experience (AX)

AX interno = que un agente sin historial ni memoria, leyendo solo el repo o workspace, tome decisiones correctas: sabe qué existe, qué está verificado, de dónde sale cada hecho y cómo verificar cambios.

**Frontera:** solo AX interno de repo/workspace. Para AX público web (`llms.txt`, SSR, `Accept: text/markdown`, OpenAPI público) usar `agency-aeo-foundations-architect` o `agency-api-platform-engineer`.

## Scripts y auditoría previa

Corre siempre el auditor read-only al empezar (baseline) y al terminar (gate: **0 FAIL**, cada `WARN` justificado):

```bash
python3 ~/.agents/skills/agent-experience/scripts/audit.py <workspace>
# flags: --profile auto|core|wp-ddev|repo|all | --json | --strict
# shim compatible: bash ~/.agents/skills/agent-experience/scripts/audit.sh <workspace>
```

**Exit codes:** `0` = 0 FAIL (y 0 WARN con `--strict`); `1` = >=1 FAIL (o WARN con `--strict`); `2` = error de uso o ruta inválida.

## Referencias bajo demanda

Abre solo la referencia pertinente según los hallazgos del auditor (no cargues todas por defecto):

| Cuándo leerla | Referencia |
|---|---|
| `AGENTS.md` ausente, >150 líneas, `CLAUDE.md` divergente o monorepo | [references/agents-md-architecture.md](references/agents-md-architecture.md) |
| Reglas *path-scoped* (`.agents/rules/`, `.claude/rules/`, `.cursor/rules/`) | [references/path-scoped-rules.md](references/path-scoped-rules.md) |
| Prosa de estilo, hooks (`PreToolUse`/`Stop`), proporcionalidad L2 vs L4 o drift | [references/backpressure-and-drift.md](references/backpressure-and-drift.md) |
| Perfil `wp-ddev` activo (WP+DDEV, clientes TEDUCAS, híbridos) | [references/profiles/wordpress-ddev.md](references/profiles/wordpress-ddev.md) |
| Perfil `repo` activo (Node/TS, Python, Rust, Go, Roku, monorepos, L0–L4) | [references/profiles/software-repo.md](references/profiles/software-repo.md) |

## Phase 1 - Inventario y diagnóstico

1. Lista lo real (`ls`, `test -f`): raíz, `docs/`, manifiestos (`package.json`, `pyproject.toml`, `Makefile`, `.ddev/`), `.env`, `.mcp.json`, `opencode.json`, `.agents/`, `.claude/`.
2. Extrae hechos de fuentes primarias (manifiestos, `.ddev/config.yaml`, `.env`, configs MCP), nunca del README de plantilla. Anota `valor + fichero:línea`.
3. Clasifica contradicciones, bloat (>150 líneas), comandos/links muertos, reglas sustituibles por linters, secretos literales y divergencias entre harnesses.

## Phase 2 - Corregir fuentes y backpressure

1. **Fuente única:** la fuente primaria gana; corrige o enlaza los demás docs a la tabla de hechos y marca/reescribe datos de plantilla.
2. **Backpressure:** sustituye reglas verificables por comandos reales (test, lint, typecheck, build) respaldados por manifiestos; verifica que cada comando citado existe.
3. **MCP y entorno:** alinea `.mcp.json` y `opencode.json` (solo `${VAR}` / `{env:VAR}`), elimina menciones a MCP no configurados y añade `.env.example` si falta.
4. **Secretos y dead ends:** aplica la regla de secretos; limpia o etiqueta `no verificado` toda ruta o comando muerto.

## Phase 3 - Router `AGENTS.md`, paridad e índice

1. Crea o recorta `AGENTS.md` en raíz (**<=100–150 líneas, <=16 KB**; nunca vuelques `/init` sin curar). Ajusta el nivel a la escala real: **L2** basta en repos pequeños de 1 sesión; escala a **L3–L4** (reglas *path-scoped*, tipos estrictos, hooks) solo cuando la complejidad o deriva lo justifiquen.
2. **Paridad `CLAUDE.md` y reglas:** `ln -s AGENTS.md CLAUDE.md` (o adaptador <=25 líneas con `@AGENTS.md`); si usas reglas por ruta, centralízalas en `.agents/rules/*.md` con symlinks a `.claude/rules/*.md` (`paths:`) y `.cursor/rules/*.mdc` (`globs:` string).
3. **Índice (`AGENTS.md` o `docs/README.md`):** marca cada fila `existe` / `no existe (pendiente)` / `verificado AAAA-MM-DD`; solo marca `existe` tras `test -f`.
4. **Skills:** en skills locales verifica `SKILL.md` en mayúsculas, cero symlinks rotos y cómo invocarlas.
5. **Reaudita:** ejecuta `audit.py <workspace>` hasta exit 0.

## Tabla de fuente única

Un hecho vive en un solo sitio (`docs/README.md` o `docs/hechos.md`); el resto enlaza:

| Hecho | Valor | Dónde | Verificado |
|---|---|---|---|
| `<hecho>` | `<valor o desconocido>` | `<fichero:línea>` | `AAAA-MM-DD` |

Si falta un dato escribe `desconocido` y pregunta; nunca inventes valores. Sin fecha = no verificado.

## Regla de secretos

- Cero passwords, tokens, API keys ni `Basic`/`Bearer` literales en `*.md` o configs MCP versionados; referenciar `.env` o `${VAR}` / `{env:VAR}`.
- Bóvedas fuera de git (`ACCESOS.md`, `.env`) son `WARN`, no `FAIL`: verifica que `.gitignore` las cubre.
- Nunca imprimas un secreto; cita solo `fichero:línea` y avisa si estuvo en git para rotarlo.

## Verification / Success Criteria

- [ ] `python3 ~/.agents/skills/agent-experience/scripts/audit.py <workspace>` devuelve exit 0 (0 FAIL; `WARN` justificados).
- [ ] `AGENTS.md` <=150 líneas (<=16 KB) y `CLAUDE.md` es symlink `-> AGENTS.md` o adaptador <=25 líneas con `@AGENTS.md`.
- [ ] Cada enlace del índice y comando citado en `AGENTS.md` existe realmente.
- [ ] 0 secretos literales en `*.md` y configs MCP; `.env` en `.gitignore`.

## Anti-Patterns

| Evitar | En su lugar |
|---|---|
| Volcar `/init` o inflar `AGENTS.md` (>200 líneas) | Router <=150 líneas + detalle en `docs/` |
| Mantener `AGENTS.md` y `CLAUDE.md` divergentes | `ln -s AGENTS.md CLAUDE.md` o adaptador <=25L con `@AGENTS.md` |
| Prosa larga de estilo en Markdown | Comando verificable (linter/typecheck/test) o hook |
| Creer README de plantilla o indexar sin `test -f` | Fuente primaria + estado `existe`/`no existe`/fecha |
| Copiar secretos en docs, MCP o informes | Citar `fichero:línea`, referenciar `.env` y `${VAR}` |

## Extension Points

- **Nuevo perfil:** crear `references/profiles/<perfil>.md`, añadir detector en `detect_profiles()` y `check_<perfil>()` en `scripts/audit.py` (con `fix:` en cada `WARN`/`FAIL`), y pruebas efímeras en `evals/test_audit.py` y `evals/check.sh`.
- **Nuevo check core:** añadir en `check_core()` con ID `<dominio>.<regla>`, test en `evals/test_audit.py` y escenario en `evals/scenarios/` si cubre un fallo de comportamiento.
- **Regresión tras editar esta skill:** ejecutar `bash ~/.agents/skills/agent-experience/evals/check.sh`.
