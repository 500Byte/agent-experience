# agent-experience — Agent Router

Cross-harness Agent Skill (`SKILL.md` + `references/` + `scripts/audit.py` + `evals/`) for internal workspace/repository Agent Experience (AX).

## Hard Constraints

- `scripts/audit.py` must stay **Python 3.11+ stdlib only** (zero third-party deps), strictly **read-only**, offline, and never print matched secret values in stdout or `--json`.
- Keep `SKILL.md` lean (`<=150` lines, `<=950` words, trigger-only frontmatter `description <= 1024` chars).
- Never add static `SKILL.md` files under `evals/` (all fixtures must be created ephemerally in temp dirs so recursive scanners like Hermes never index fake skills).

## Verification Commands

```bash
bash evals/check.sh
python3 scripts/audit.py . --strict
```

## Repository Map

| Path | Purpose | Status |
|---|---|---|
| [SKILL.md](SKILL.md) | Core skill router and 3-phase workflow | verificado 2026-12-04 |
| [scripts/audit.py](scripts/audit.py) | Read-only multi-profile AX auditor | verificado 2026-12-04 |
| [scripts/audit.sh](scripts/audit.sh) | Bash compatibility shim for `scripts/audit.py` | verificado 2026-12-04 |
| [evals/check.sh](evals/check.sh) | Full regression suite (unittest + ephemeral CLI checks) | verificado 2026-12-04 |
| [evals/test_audit.py](evals/test_audit.py) | Stdlib unittest coverage (38 tests) | verificado 2026-12-04 |
| [references/agents-md-architecture.md](references/agents-md-architecture.md) | Context budgets, L0/L1/L2 hierarchy, `CLAUDE.md` parity | verificado 2026-12-04 |
| [references/path-scoped-rules.md](references/path-scoped-rules.md) | Layer 1.5 One Rules Folder (`.agents/rules` -> Claude/Cursor symlinks) | verificado 2026-12-04 |
| [references/backpressure-and-drift.md](references/backpressure-and-drift.md) | Hooks/linters vs prose, proportionality (L2 vs L4), anti-drift | verificado 2026-12-04 |
| [references/profiles/software-repo.md](references/profiles/software-repo.md) | Software repo & monorepo AX profile | verificado 2026-12-04 |
| [references/profiles/wordpress-ddev.md](references/profiles/wordpress-ddev.md) | WordPress + DDEV + hybrid monorepo profile | verificado 2026-12-04 |
