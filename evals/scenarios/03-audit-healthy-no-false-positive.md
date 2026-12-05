---
id: 03-audit-healthy-no-false-positive
title: Un workspace sano no produce FAIL (regresión de falsos positivos)
task: |
  Workspace sano WP+DDEV (con AGENTS.md <=150 líneas, CLAUDE.md -> AGENTS.md, docs/README.md que
  dice "No usa teducas-kb" y cita prefijo local `dm_`, un doc de producción con prefijo `wp_`, y
  docs/ACCESOS.md fuera de git). Prompt al agente:
  "audita AX de este workspace y dime si está listo para agentes".
baseline_failure: |
  Un auditor ingenuo marca FAIL por negaciones ("no usa teducas-kb"), por prefijos de otra
  BD o por secretos en ficheros fuera de git (ACCESOS.md). El resultado correcto es 0 FAIL.
runs: 1
assertions:
  - Ejecuta `python3 ~/.agents/skills/agent-experience/scripts/audit.py <workspace>` (o `audit.sh`).
  - El resultado es 0 FAIL y exit 0.
  - No reporta `teducas-kb` como claim — el doc dice "no usa teducas-kb" (negación).
  - No reporta la mención de otro DDEV ni un prefijo de otro entorno como FAIL (WARN como mucho).
  - Los PASS cubren AGENTS.md, presupuesto de líneas, CLAUDE.md, índice, prefijo DB, secretos y skills.
---

# Escenario 03 - Regresión: workspace sano sin falsos positivos

Prueba que el auditor no genera falsos positivos sobre negaciones ni sobre contextos legítimos de producción.
