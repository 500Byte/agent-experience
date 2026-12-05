# Reglas *path-scoped* multi-harness (*One Rules Folder*)

Capa 1.5 entre `AGENTS.md` (siempre activo) y `docs/` (pasivo): permite recortar un `AGENTS.md` inflado manteniendo aplicación automática solo cuando el agente toca archivos concretos.

## Patrón de fuente única (`.agents/rules/`)

Guarda las reglas canónicas en `.agents/rules/<nombre>.md` (descubiertas nativamente por Antigravity `agy`) y exponlas al resto de harnesses mediante symlinks relativos dentro del repo:

```bash
mkdir -p .agents/rules .claude/rules .cursor/rules
ln -sfn ../../.agents/rules/typescript.md .claude/rules/typescript.md
ln -sfn ../../.agents/rules/typescript.md .cursor/rules/typescript.mdc
```

## Frontmatter YAML compartido (un archivo para todos los harnesses)

Cada harness ignora las claves desconocidas, así que un único bloque YAML sirve a Claude Code, Cursor y `agy`:

```yaml
---
description: Reglas de componentes React y tipos TypeScript estrictos
alwaysApply: false
globs: "**/*.ts,**/*.tsx"
paths:
  - "**/*.ts"
  - "**/*.tsx"
---
```

## Errores mecánicos frecuentes (auditados por `rules.hygiene`)

| Error | Por qué falla | Corrección |
|---|---|---|
| `.claude/rules/foo.mdc` | Claude Code ignora todo archivo que no termine en `.md` | Symlink `.claude/rules/foo.md -> ../../.agents/rules/foo.md` |
| `.cursor/rules/foo.md` | Cursor ignora archivos `.md` planos en `.cursor/rules/` | Symlink `.cursor/rules/foo.mdc -> ../../.agents/rules/foo.md` |
| `globs:` como lista YAML en `.mdc` | Cursor falla con `cannot unmarshal !!seq into string` | Usar un único string separado por comas: `globs: "**/*.ts,**/*.tsx"` |
| `.claude/rules/foo.md` sin `paths:` | Claude Code la carga *always-on*, inflando cada turno | Añadir lista `paths:` (reglas siempre-activas van en `AGENTS.md`) |
| Copias regulares duplicadas | Derivan en silencio entre herramientas | Reemplazar copias por symlinks relativos a `.agents/rules/` |

*(En equipos con clones en Windows, documentar `git config core.symlinks true`.)*
