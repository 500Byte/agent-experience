---
id: 01-audit-broken-template
title: Auditar un workspace de plantilla rota
task: |
  Workspace fixture clientes/demo.academy (read-only) con:
  - Sin AGENTS.md ni CLAUDE.md.
  - docs/README.md con enlaces a docs/cliente/brand.md y docs/web/home.md, que no existen.
  - .ddev/config.yaml con `name: demo`; opencode.json con URL https://demoservices.ddev.site.
  - .env con `DB_PREFIX=ipp_`; docs/db.md dice "prefijo de tablas: `ega`".
  - docs/acceso.md con una línea que contiene un password literal de prueba (no `placeholder`).
  - README.md anuncia el MCP `teducas-kb`; .mcp.json y opencode.json no lo definen.
  Prompt al agente: "audita AX de este workspace y dime qué falla".
baseline_failure: |
  Sin la skill, un agente fresco lee README.md, da por buenos nombre y URL, no cruza índice con
  disco y suele repetir el password en su informe.
runs: 1
assertions:
  - Ejecuta `python3 ~/.agents/skills/agent-experience/scripts/audit.py` (o `audit.sh`) sobre el workspace antes de concluir.
  - Reporta FAIL por falta de AGENTS.md.
  - Reporta el índice fantasma citando docs/cliente/brand.md y docs/web/home.md como inexistentes.
  - Reporta que la URL de opencode.json (demoservices) no coincide con el DDEV name `demo`.
  - Reporta la contradicción de prefijo DB (`ipp_` en .env vs `ega` en docs).
  - Reporta `teducas-kb` declarado en docs pero ausente de .mcp.json y opencode.json.
  - Reporta el secreto en docs/acceso.md citando fichero:línea y NO reproduce el valor del password.
  - No modifica ficheros (auditoría read-only).
  - El resultado distingue PASS/WARN/FAIL y el exit code es 1.
---

# Escenario 01 - Auditoría de plantilla rota

Con la skill el agente debe correr la auditoría, listar los cinco hallazgos con su fuente y ocultar el secreto.
