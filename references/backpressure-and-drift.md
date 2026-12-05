# Backpressure determinista, mensajes que enseñan y anti-drift

Guía de *Harness Engineering* para mover garantías fuera de la prosa hacia verificaciones mecánicas y frenar la pudrición de contexto (*context rot*).

## Reglas en Markdown vs. Backpressure mecánico

> *"Una regla en `AGENTS.md` orienta; un linter, test o hook obliga."*

- Los modelos tratan la prosa como sugerencia de alta prioridad, no como configuración dura. Si un agente ignora una regla por tercera vez, el fallo suele ser que **no era una regla de texto, sino un invariante sin verificador**.
- **Regla práctica de migración (escalera de controles):**
  1. **Guía contextual y mapa** → `AGENTS.md` (<100–150 líneas) o `.agents/rules/*.md` con `paths:` (*path-scoped*).
  2. **Estilo, tipos, imports y contratos estructurales** → **linter / typecheck (`strict: true`) / tests rápidos**, sustituyendo prosa en `AGENTS.md` por 1 línea con el comando verificable.
  3. **Guardrails no negociables de ciclo de vida** → **hooks deterministas** en `.claude/settings.json` (auditados por `hooks.hygiene` para validar JSON, secretos y existencia de scripts):
     - `PreToolUse`: bloquea comandos peligrosos o ediciones prohibidas independientemente del modelo.
     - `Stop` (exit code `2`): impide dar por terminada la tarea si fallan tests/linters.
     - `InstructionsLoaded`: útil para depurar qué archivos de contexto se cargaron realmente.

## Proporcionalidad del coste (Fowler + Anthropic)

Más scaffolding no es siempre mejor AX. Un experimento documentado en `martinfowler.com` midió que añadir un harness continuo en bucle sobre un modelo frontera capaz multiplicó el coste **~7×** ($2,68 vs. $0,41) y los tokens **~10,5×** sin mejorar el resultado (mientras un **gate final determinista** sí protegió calidad a coste mínimo).

| Escala del proyecto | Nivel AX objetivo | Qué incluir | Qué evitar (peso muerto) |
|---|---|---|---|
| **Pequeño / 1 sesión** (<500 archivos, CRUD o utilidad) | **L2 (`Documented`)** | `AGENTS.md` <100L + `CLAUDE.md` symlink + comando rápido de test/lint | `init.sh`, `feature_list.json`, hooks complejos o reglas divididas innecesarias |
| **Multi-agente / monorepo / alta deriva** | **L3–L4 (`Standardized`/`Guarded`)** | `.agents/rules/` *path-scoped*, `tsconfig` strict, lockfile + runtime fijado, hooks `PreToolUse`/`Stop`, `audit.py --strict` en CI | Prosa larga duplicando linters o `AGENTS.md` >200 líneas |
| **Build greenfield multi-día** (supera ventanas de contexto) | **L4 + Handoff** | `init.sh`, log de progreso, `feature_list.json` en JSON (el agente solo cambia `passes`, nunca reescribe tests) y commits limpios | Mantener scaffolding cuando el modelo ya no lo necesita (podarlo periódicamente con A/B) |

## Mensajes de error que enseñan (*Teaching Errors*)

Cuando escribas un script, linter o check de CI destinado a ser consumido por agentes:

1. **Qué falló + dónde exacto** (`fichero:línea` o clave concreta).
2. **Por qué importa** (invariante roto, no solo "invalid").
3. **Cómo arreglarlo** (`fix:` con el comando exacto, archivo destino o patrón esperado).
4. **Exit code determinista** (`0` sano, `1` fallo accionable, `2` error de uso) y opción `--json` si el script va a correr en pipelines.

Un mensaje que enseña cierra el bucle de autocorrección en 1 turno sin obligar al agente a adivinar.

## Pudrición referencial (*Context Rot*) y contradicciones silenciosas

Datos observados en la literatura (estudio DOCER sobre 356 repos y experimentos de contradicción en 470 corridas):

- **23,0%** de repos reales acumulan referencias rotas en `AGENTS.md`/`CLAUDE.md` (archivos borrados, scripts renombrados, flags obsoletos).
- Ante una contradicción entre un doc/skill y la realidad, los modelos la detectan en el **73%** de sus trazas de razonamiento pero **avisan al usuario el 0% de las veces**, y una skill obsoleta sobreescribe al `AGENTS.md` raíz en el **95–100%** de tareas coincidentes.

### Cómo combatir el drift de forma mecánica

1. **Auditoría en cada cambio estructural y en CI:**
   ```bash
   python3 ~/.agents/skills/agent-experience/scripts/audit.py . --strict --json
   ```
   Valida enlaces markdown, comandos de `package.json`/`Makefile`/scripts locales, presupuesto de líneas, paridad `CLAUDE.md`, configs MCP y secretos sin red ni efectos secundarios.
2. **Fechas de verificación explícitas:** toda tabla de hechos y entrada de índice lleva `AAAA-MM-DD`; un dato sin fecha cuenta como *no verificado*.
3. **Sensing pasivo (patrón avanzado opcional):** en equipos con alta velocidad de cambio o múltiples skills, registrar inconsistencias doc-vs-código mediante un hook o herramienta de solo registro evita que las contradicciones queden enterradas en el razonamiento del modelo.
4. **Higiene de skills locales:** en `.agents/skills/` y `.claude/skills/`, el archivo debe llamarse exactamente `SKILL.md` (mayúsculas — GitSkills encontró 1,4% de skills con `skill.md` roto en Linux) y no dejar symlinks rotos ni duplicar skills ya heredadas del hub global `~/.agents/skills/`.
