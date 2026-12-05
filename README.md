# agent-experience (AX)

Cross-harness Agent Skill (`agentskills.io`) and zero-dependency Python 3 auditor for **internal Agent Experience (AX)** — preparing and auditing software repositories, monorepos, and client workspaces so context-free coding agents make reliable decisions from repository files alone.

> **Scope boundary:** Internal workspace/repo AX for coding agents. Public web AEO (`llms.txt`, SSR HTML, `Accept: text/markdown`, public OpenAPI) is intentionally out of scope.

## Structure

```text
agent-experience/
├── SKILL.md                              # Lean core router (<150 lines, <=950 words)
├── references/
│   ├── agents-md-architecture.md         # L0/L1/L2 budgets, CLAUDE.md parity, monorepos, anti-/init
│   ├── path-scoped-rules.md              # Layer 1.5 One Rules Folder (.agents/rules -> Claude/Cursor)
│   ├── backpressure-and-drift.md         # Rules vs hooks/linters, proportionality, anti-drift
│   └── profiles/
│       ├── software-repo.md              # Node/TS, Python, Rust, Go, Make, Roku, monorepos, L0-L4
│       └── wordpress-ddev.md             # WordPress + DDEV + client workspaces & hybrid monorepos
├── scripts/
│   ├── audit.py                          # Read-only Python 3.11+ stdlib AX auditor (with L0-L4 readiness)
│   └── audit.sh                          # Bash wrapper forwarding to audit.py
└── evals/
    ├── check.sh                          # Ephemeral regression runner (unittest + CLI fixtures)
    ├── test_audit.py                     # 38 stdlib unit tests (no static SKILL.md fixtures)
    ├── triggers.json                     # Positive, near-miss, and holdout trigger queries
    └── scenarios/                        # Behavioral evaluation scenarios
```

## Install (Global Hub)

Clone and symlink into `~/.agents/skills/agent-experience` (inherited by Claude Code via `~/.claude/skills`, OpenCode, Antigravity `agy`, and Hermes):

```bash
git clone https://github.com/500Byte/agent-experience.git ~/Documents/GitHub/agent-experience
ln -s ~/Documents/GitHub/agent-experience ~/.agents/skills/agent-experience
```

## Auditor CLI (`scripts/audit.py`)

Strictly read-only, offline, zero third-party dependencies (`python3 >= 3.11`):

```bash
python3 scripts/audit.py /path/to/workspace
python3 scripts/audit.py /path/to/workspace --profile auto|core|wp-ddev|repo|all
python3 scripts/audit.py /path/to/workspace --json
python3 scripts/audit.py /path/to/workspace --strict   # CI gate: exit 1 on WARN or FAIL
```

Exit codes: `0` = 0 FAIL (and 0 WARN with `--strict`), `1` = >=1 FAIL (or WARN with `--strict`), `2` = invalid CLI usage or target path.

### Auto-detected Profiles

- **`core` (always on):** `AGENTS.md` presence & context budget (`<=150` lines / `<=16 KB` target; `>250` lines or `>32 KB` FAIL), `CLAUDE.md` parity (symlink or `<=25`-line `@AGENTS.md` adapter), verified markdown/backtick/`file://` index links, MCP JSON validity & cross-harness parity, secret scanning (zero value leakage), `.gitignore` coverage of `.env`, local skills hygiene (`SKILL.md` casing & symlinks), path-scoped rules hygiene (`.agents/rules`, `.claude/rules`, `.cursor/rules`), and hooks hygiene (`.claude/settings.json` JSON/secrets/scripts).
- **`repo`:** Verifies commands cited in `AGENTS.md` against `package.json` (root + subpackages), `Makefile`, and local scripts; checks declared verification backpressure, `.env.example`, monorepo workspaces, static gates (`tsconfig.json` `strict`, CI/pre-commit), and reproducible env signals (lockfiles & pinned runtimes).
- **`wp-ddev`:** Verifies `.ddev/config.yaml` vs MCP/doc `*.ddev.site` URLs, `.env` DB prefix consistency (production-context and negation aware), empty `WP_URL`/`SSH_HOST`, and negation-aware MCP claims (hybrid monorepo aware).
- **Grounded readiness tier (`L0–L4`):** Reports `L0 Unprepared` → `L1 Foundational` → `L2 Documented` → `L3 Standardized` → `L4 Guarded` from deterministic check outcomes (no vanity percentages).

## Verification

```bash
bash evals/check.sh
python3 scripts/audit.py . --strict
```
