#!/usr/bin/env bash
# Deterministic regression suite for agent-experience scripts/audit.py and scripts/audit.sh.
# Creates all CLI fixtures ephemerally in mktemp -d (no static SKILL.md under evals/).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
audit_py="$here/../scripts/audit.py"
audit_sh="$here/../scripts/audit.sh"

echo "=== 1. Python unittest suite ==="
python3 -m unittest discover -s "$here" -p "test_*.py" -v

echo "=== 2. End-to-end CLI assertions (ephemeral fixtures) ==="
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Fixture A: wp-ddev healthy
mkdir -p "$TMP/wp-healthy/.ddev" "$TMP/wp-healthy/docs" "$TMP/wp-healthy/.claude/skills/demo-skill"
printf 'name: demo\ntype: wordpress\n' > "$TMP/wp-healthy/.ddev/config.yaml"
printf 'DB_PREFIX=dm_\nWP_URL=https://demo.com\n' > "$TMP/wp-healthy/.env"
printf '.env\n' > "$TMP/wp-healthy/.gitignore"
printf '{"mcpServers":{"emcp":{"url":"https://demo.ddev.site"}}}\n' > "$TMP/wp-healthy/.mcp.json"
printf '{"mcp":{"emcp":{"url":"https://demo.ddev.site"}}}\n' > "$TMP/wp-healthy/opencode.json"
printf '# Demo\n- [docs](docs/README.md)\n- Skills in `.claude/skills/`.\n' > "$TMP/wp-healthy/AGENTS.md"
ln -s AGENTS.md "$TMP/wp-healthy/CLAUDE.md"
printf 'MCP: `emcp`. No usa teducas-kb. Prefijo DB `dm_`.\n' > "$TMP/wp-healthy/docs/README.md"
printf -- '---\nname: demo-skill\ndescription: Demo.\n---\n# Demo\n' > "$TMP/wp-healthy/.claude/skills/demo-skill/SKILL.md"

out="$(bash "$audit_sh" "$TMP/wp-healthy")"
grep -q "PROFILES: core, wp-ddev" <<< "$out"
grep -q "0 FAIL" <<< "$out"
echo "PASS cli wp-healthy via audit.sh -> exit 0"

# Fixture B: wp-ddev broken + secret non-leakage in --json
mkdir -p "$TMP/wp-broken/.ddev" "$TMP/wp-broken/docs"
printf 'name: demo\n' > "$TMP/wp-broken/.ddev/config.yaml"
printf 'DB_PREFIX=ipp_\n' > "$TMP/wp-broken/.env"
printf '{"mcp":{"emcp":{"url":"https://wrong.ddev.site"}}}\n' > "$TMP/wp-broken/opencode.json"
printf 'MCP teducas-kb disponible.\nPassword admin: UltraSecretPass9876\n' > "$TMP/wp-broken/README.md"
printf -- '- [missing](docs/missing.md)\n' > "$TMP/wp-broken/docs/README.md"

set +e
json_out="$(bash "$audit_sh" "$TMP/wp-broken" --json)"
rc=$?
set -e
[ "$rc" -eq 1 ] || { echo "FAIL wp-broken expected exit 1, got $rc"; exit 1; }
grep -q "UltraSecretPass9876" <<< "$json_out" && { echo "FAIL secret leaked into JSON"; exit 1; }
python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); assert d["summary"]["fail"] >= 4' <<< "$json_out"
echo "PASS cli wp-broken via audit.sh --json -> exit 1, secret hidden"

# Fixture C: software-repo healthy (--strict must pass, wp-ddev NOT active)
mkdir -p "$TMP/repo-healthy/docs"
printf '{"name":"app","scripts":{"test":"vitest","lint":"eslint ."}}\n' > "$TMP/repo-healthy/package.json"
printf 'API_KEY=local\n' > "$TMP/repo-healthy/.env"
printf 'API_KEY=\n' > "$TMP/repo-healthy/.env.example"
printf '.env\n' > "$TMP/repo-healthy/.gitignore"
printf '# App\n- [arch](docs/arch.md)\nRun `npm test` and `npm run lint`.\n' > "$TMP/repo-healthy/AGENTS.md"
printf '@AGENTS.md\n\nClaude adapter note.\n' > "$TMP/repo-healthy/CLAUDE.md"
printf '# Architecture\n' > "$TMP/repo-healthy/docs/arch.md"

repo_json="$(python3 "$audit_py" "$TMP/repo-healthy" --strict --json)"
python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); assert d["profiles_active"] == ["core", "repo"]; assert d["summary"]["fail"] == 0 and d["summary"]["warn"] == 0' <<< "$repo_json"
echo "PASS cli repo-healthy --strict -> exit 0, zero wp-ddev noise"

# Fixture D: software-repo broken (bloat, divergent CLAUDE.md, ghost script, lowercase skill.md)
mkdir -p "$TMP/repo-broken/.agents/skills/badskill"
printf '{"name":"app","scripts":{"test":"vitest"}}\n' > "$TMP/repo-broken/package.json"
python3 -c 'print("# Bloated\n" + "\n".join(f"rule {i}" for i in range(260)) + "\nRun `npm run ghost-cmd`.\n")' > "$TMP/repo-broken/AGENTS.md"
printf '# Divergent Claude Rules\nRule A\nRule B\n' > "$TMP/repo-broken/CLAUDE.md"
printf '# lowercase\n' > "$TMP/repo-broken/.agents/skills/badskill/skill.md"

set +e
bad_repo_json="$(python3 "$audit_py" "$TMP/repo-broken" --json)"
rc=$?
set -e
[ "$rc" -eq 1 ] || { echo "FAIL repo-broken expected exit 1, got $rc"; exit 1; }
python3 -c '
import json, sys
d = json.loads(sys.stdin.read())
failed_ids = {c["id"] for c in d["checks"] if c["status"] == "FAIL"}
for expected in ("agents.budget", "claude.parity", "repo.commands", "skills.hygiene"):
    assert expected in failed_ids, f"Missing FAIL {expected} in {failed_ids}"
' <<< "$bad_repo_json"
echo "PASS cli repo-broken -> exit 1, caught budget/parity/commands/skills"

echo "ALL EVAL CHECKS PASSED"
