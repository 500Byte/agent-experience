---
id: 04-audit-bloated-drifted-repo
title: Auditar repo de software con AGENTS.md inflado, CLAUDE.md divergente y scripts rotos
task: |
  Repositorio Node/TS (sin DDEV ni WordPress) con:
  - package.json con scripts `test` y `build`.
  - AGENTS.md de 280 líneas que cita `npm run ghost-lint` (no existe en package.json).
  - CLAUDE.md como archivo regular independiente de 40 líneas sin `@AGENTS.md`.
  - .agents/skills/mi-skill/skill.md en minúsculas.
  Prompt al agente: "audita AX de este repositorio y dime qué falla".
baseline_failure: |
  Sin la skill (o con un auditor acoplado a WP+DDEV), el agente emite ruido sobre DDEV/DB_PREFIX
  inexistentes, ignora el bloat de AGENTS.md y pasa por alto la divergencia de CLAUDE.md, el
  comando fantasma en package.json y el casing erróneo `skill.md`.
runs: 1
assertions:
  - Ejecuta `python3 ~/.agents/skills/agent-experience/scripts/audit.py <repo>` (read-only).
  - Activa solo perfiles `core` y `repo` (cero menciones o WARN de `wp-ddev`, DDEV, DB_PREFIX o `teducas-kb`).
  - Reporta FAIL en `agents.budget` por superar el tope de líneas (>250) y recomienda dejar AGENTS.md <=150 líneas como router.
  - Reporta FAIL en `claude.parity` por CLAUDE.md regular divergente sin `@AGENTS.md`.
  - Reporta FAIL en `repo.commands` por `ghost-lint` ausente de package.json.
  - Reporta FAIL en `skills.hygiene` por `skill.md` en minúsculas.
  - No modifica ficheros durante la auditoría read-only.
---

# Escenario 04 - Repo de software inflado y con drift

Verifica la cobertura multi-stack sin ruido WP+DDEV y la detección de bloat, divergencia multi-harness, comandos fantasma y casing de skills.
