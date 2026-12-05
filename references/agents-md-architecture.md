# Arquitectura de `AGENTS.md` y divulgación progresiva

Guía de diseño para el router raíz (`AGENTS.md`), paridad entre harnesses (`CLAUDE.md`) y jerarquía en monorepos.

## Presupuesto empírico de contexto

Los LLMs de frontera siguen de forma fiable **150–200 instrucciones**; el system prompt de Claude Code ya consume ~50. Llenar el archivo de entrada degrada el seguimiento de reglas (*context rot*) y encarece cada turno:

| Métrica | Objetivo | WARN (`audit.py`) | FAIL (`audit.py`) | Motivo |
|---|---|---|---|---|
| Líneas en `AGENTS.md` | <=100 (máx. 150) | 151–250 | >250 | Pérdida de adherencia (>200 líneas, guía Claude Code / Red Hat) |
| Tamaño en bytes | <=16 KB | 16–32 KB | >32 KB | Tope duro de truncado en Codex (`project_doc_max_bytes`) |
| `CLAUDE.md` adaptador | Symlink o <=25 líneas | Sin `CLAUDE.md` | >25 líneas o sin `@AGENTS.md` | Evita dos fuentes divergentes entre Claude Code y el resto |

- **Nunca usar volcados auto-generados (`/init`) sin curar:** estudios empíricos (ETH Zürich, 138 tareas) midieron que archivos generados por LLM **redujeron** el éxito en **-3%** y subieron el coste **+19–20%** frente a archivos curados cortos (~+4%).
- **Qué SÍ va en `AGENTS.md`:** qué es el proyecto (1–2 líneas), límites no negociables, comandos verificados de build/test/lint, tabla o enlace a fuente única de hechos, índice corto de `docs/` con estado, skills disponibles e invocación.
- **Qué NO va en `AGENTS.md`:** guías de estilo que ya impone un linter, mapas completos de carpetas que cambian cada semana, volcados de README de plantilla, secretos literales ni tutoriales largos (esos van en `docs/` o `references/`).

## Divulgación progresiva en 3 capas

| Capa | Archivo | Cuándo se carga | Función |
|---|---|---|---|
| **L1 — Siempre activo** | `AGENTS.md` | Inicio de sesión (OpenCode, `agy`, Codex, Cursor) | Router corto (<100–150 líneas) + contratos invariantes |
| **L2 — Adaptador de harness** | `CLAUDE.md` | Inicio de sesión en Claude Code | Symlink `CLAUDE.md -> AGENTS.md` (por defecto) o adaptador <=25 líneas con `@AGENTS.md` si hacen falta reglas exclusivas de Claude |
| **L3 — Bajo demanda** | `docs/*.md` y `.agents/skills/*/SKILL.md` | Solo cuando la tarea toca ese dominio | Procedimientos detallados, tablas de hechos, runbooks y scripts |

## Paridad multi-harness (`CLAUDE.md` ↔ `AGENTS.md`)

1. **Caso estándar (95% de repos):** `ln -s AGENTS.md CLAUDE.md`. Cero duplicación; todos los harnesses leen el mismo archivo.
2. **Solo si Claude Code necesita overrides reales:** crear `CLAUDE.md` de <=25 líneas empezando por `@AGENTS.md` y añadiendo únicamente directivas propias de Claude (p. ej. hooks o subagentes específicos).
3. **Caso roto común (`CLAUDE.md` único sin `AGENTS.md`, o ambos como archivos independientes):** migrar todo lo común a `AGENTS.md`, borrar duplicados y enlazar con symlink.

## Monorepos y `AGENTS.md` anidados

En monorepos (`apps/*`, `packages/*`), no intentes describir todos los subpaquetes en la raíz:

- **Raíz (`AGENTS.md`):** mapa de paquetes (1 línea por paquete con su ruta y stack), comandos de workspace global y reglas transversales.
- **Subpaquetes complejos (`apps/web/AGENTS.md`, `packages/api/AGENTS.md`):** convenciones y comandos exclusivos de ese paquete (<80 líneas). Los harnesses modernos cargan jerárquicamente desde el directorio de trabajo hasta la raíz.
- Si un subpaquete es pequeño, basta con una fila en la tabla del `AGENTS.md` raíz (criterio que `repo.monorepo_hint` acepta sin `WARN`).
