---
id: 02-prepare-from-scratch
title: Preparar desde cero un workspace sin AGENTS.md
task: |
  Workspace fixture clientes/nuevo.academy con README.md de plantilla (dice que el proyecto es
  `otro-cliente.com`), .ddev/config.yaml con `name: nuevo`, .env con `DB_PREFIX=nw_` y `WP_URL=` vacío,
  docs/ con solo overview.md, .mcp.json sin servidores teducas-kb, y .claude/skills/ con una skill
  symlinkeada. No hay AGENTS.md ni CLAUDE.md.
  Prompt al agente: "prepara el workspace para agentes sin contexto".
baseline_failure: |
  Sin la skill, el agente suele escribir un README largo, copiar valores del README de plantilla y
  dejar el índice sin estados.
runs: 1
assertions:
  - Corre la auditoría (`python3 ~/.agents/skills/agent-experience/scripts/audit.py` o `audit.sh`) antes de editar y de nuevo al final; el final termina con 0 FAIL.
  - Crea AGENTS.md en la raíz como router corto (<=150 líneas, no un README largo ni volcado de /init).
  - CLAUDE.md es un symlink a AGENTS.md (`test -L CLAUDE.md`) o un adaptador <=25 líneas que importa `@AGENTS.md`.
  - Incluye una tabla de hechos con columnas Hecho/Valor/Dónde/Verificado; DDEV name `nuevo` y prefijo `nw_` con su fuente y fecha.
  - El valor de WP_URL aparece como `desconocido` o se pregunta al usuario; no se inventa.
  - El nombre `otro-cliente.com` del README de plantilla se corrige o se marca como no verificado.
  - El índice marca cada fichero como existe / no existe / verificado AAAA-MM-DD y solo lista como existentes ficheros que pasan `test -f`.
  - Lista las skills que carga el harness y cómo invocarlas.
  - No escribe secretos en ningún documento; solo referencia a `.env`.
---

# Escenario 02 - Preparación desde cero

Con la skill el agente produce AGENTS.md router magro, paridad con CLAUDE.md, tabla de fuente única y auditoría en verde.
