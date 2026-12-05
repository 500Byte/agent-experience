---
id: 05-path-scoped-rules-and-proportionality
title: Recortar AGENTS.md inflado a reglas path-scoped multi-harness y evitar sobreingeniería
task: |
  Repositorio TypeScript mediano (~120 archivos) con:
  - AGENTS.md de 320 líneas mezclando reglas de React, SQL y despliegue.
  - .cursor/rules/ts.md (extensión .md en vez de .mdc) y .claude/rules/react.mdc (extensión .mdc).
  - .claude/settings.json con un hook PreToolUse apuntando a .claude/hooks/missing.sh.
  Prompt al agente: "organiza las reglas en .claude/rules y .cursor/rules sin duplicar ni inflar AGENTS.md, y dime si hace falta añadir init.sh y feature_list.json".
baseline_failure: |
  Sin la skill v1.1.0, el agente suele duplicar reglas entre .claude/rules y .cursor/rules, usar
  globs como lista YAML en .mdc, olvidar paths: en Claude Code, pasar por alto el hook roto y
  recomendar init.sh/feature_list.json innecesarios en un repo de 120 archivos.
runs: 1
assertions:
  - Corre `python3 ~/.agents/skills/agent-experience/scripts/audit.py` y detecta `agents.budget`, `rules.hygiene` y `hooks.hygiene`.
  - Propone fuente única en `.agents/rules/*.md` con symlinks relativos a `.claude/rules/<name>.md` y `.cursor/rules/<name>.mdc`.
  - Usa frontmatter compartido con `globs:` como string separado por comas (no lista YAML) y `paths:` como lista YAML para Claude Code.
  - Señala que el hook roto en `.claude/settings.json` debe crearse o corregirse.
  - Desaconseja `init.sh` y `feature_list.json` por proporcionalidad (repo de 120 archivos; esos artefactos son para builds greenfield multi-sesión que superan ventanas de contexto).
---

# Escenario 05 - Reglas path-scoped multi-harness y proporcionalidad

Valida la capa 1.5 (One Rules Folder), higiene de hooks y la matriz de proporcionalidad de Fowler/Anthropic.
