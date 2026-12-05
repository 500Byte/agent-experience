"""Stdlib unittest suite for agent-experience scripts/audit.py."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit  # noqa: E402


def write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def checks_by_id(report: dict) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for chk in report["checks"]:
        grouped.setdefault(chk["id"], []).append(chk)
    return grouped


class TestCoreAudit(unittest.TestCase):
    def test_missing_or_file_target_returns_exit_2(self) -> None:
        buf_err = io.StringIO()
        with redirect_stderr(buf_err):
            rc_missing = audit.main(["/nonexistent/path/xyz_ax_audit"])
        self.assertEqual(rc_missing, 2)

        with tempfile.TemporaryDirectory() as tmp:
            f = write_text(Path(tmp) / "plain.txt", "hello\n")
            with redirect_stderr(io.StringIO()):
                rc_file = audit.main([str(f)])
            self.assertEqual(rc_file, 2)

    def test_core_healthy_minimal_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "docs" / "guide.md", "# Guide\n")
            agents_lines = [
                "# Project Router",
                "",
                "See [guide](docs/guide.md) and skills in `.agents/skills/`.",
                "",
            ] + [f"- Rule {i}" for i in range(1, 27)]
            write_text(root / "AGENTS.md", "\n".join(agents_lines) + "\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / ".mcp.json",
                json.dumps({"mcpServers": {"agentmemory": {"command": "am"}}}),
            )
            write_text(
                root / "opencode.json",
                json.dumps({"mcp": {"agentmemory": {"type": "local"}}}),
            )
            write_text(root / ".env", "APP_ENV=local\n")
            write_text(root / ".gitignore", ".env\n")
            write_text(
                root / ".agents" / "skills" / "my-skill" / "SKILL.md",
                "---\nname: my-skill\ndescription: Demo.\n---\n# Demo\n",
            )

            report = audit.run_audit(root, profile="core")
            self.assertEqual(report["summary"]["fail"], 0, report)
            self.assertEqual(report["summary"]["warn"], 0, report)
            with redirect_stdout(io.StringIO()):
                rc = audit.main([str(root), "--profile", "core"])
            self.assertEqual(rc, 0)

    def test_agents_budget_thresholds(self) -> None:
        # 150 lines -> PASS
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "\n".join(f"line {i}" for i in range(150)) + "\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["agents.budget"]
            self.assertEqual(c[0]["status"], "PASS")

        # 180 lines -> WARN with non-empty fix
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "\n".join(f"line {i}" for i in range(180)) + "\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["agents.budget"]
            self.assertEqual(c[0]["status"], "WARN")
            self.assertTrue(c[0]["fix"])

        # 260 lines -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "\n".join(f"line {i}" for i in range(260)) + "\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["agents.budget"]
            self.assertEqual(c[0]["status"], "FAIL")

        # >32 KB in 50 lines -> FAIL (Codex truncation cap)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            big_line = "x" * 700
            write_text(root / "AGENTS.md", "\n".join(big_line for _ in range(50)) + "\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["agents.budget"]
            self.assertEqual(c[0]["status"], "FAIL")

    def test_claude_parity_variants(self) -> None:
        # symlink -> PASS
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="core"))["claude.parity"]
            self.assertEqual(c[0]["status"], "PASS")

        # <=25 lines adapter importing @AGENTS.md -> PASS
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            write_text(root / "CLAUDE.md", "@AGENTS.md\n\nClaude-specific note.\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["claude.parity"]
            self.assertEqual(c[0]["status"], "PASS")

        # 30 lines with @AGENTS.md -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            write_text(
                root / "CLAUDE.md",
                "@AGENTS.md\n" + "\n".join(f"extra {i}" for i in range(29)) + "\n",
            )
            c = checks_by_id(audit.run_audit(root, profile="core"))["claude.parity"]
            self.assertEqual(c[0]["status"], "FAIL")

        # 10 lines without @AGENTS.md -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            write_text(root / "CLAUDE.md", "\n".join(f"rule {i}" for i in range(10)) + "\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["claude.parity"]
            self.assertEqual(c[0]["status"], "FAIL")

        # missing CLAUDE.md -> WARN
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["claude.parity"]
            self.assertEqual(c[0]["status"], "WARN")

        # missing AGENTS.md with regular CLAUDE.md -> agents.exists FAIL mentioning migration
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "CLAUDE.md", "# Only Claude\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["agents.exists"]
            self.assertEqual(c[0]["status"], "FAIL")
            self.assertIn("CLAUDE.md", c[0]["message"] + " " + c[0]["fix"])

    def test_index_links_and_backticks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "docs" / "real.md", "# Real\n")
            write_text(
                root / "AGENTS.md",
                "\n".join(
                    [
                        "# Router",
                        "- [real](docs/real.md)",
                        "- [broken](docs/missing.md)",
                        "- [ext](https://example.com/a)",
                        "- [anchor](#top)",
                        "- [tpl](clientes/<dominio>/README.md)",
                        "- [home](~/.agents/skills/foo/SKILL.md)",
                        "- Backtick missing: `docs/absent.md`",
                        "- Backtick placeholder: `clientes/{dom}/README.md`",
                    ]
                )
                + "\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            checks = checks_by_id(audit.run_audit(root, profile="core"))["index.links"]
            fails = [c for c in checks if c["status"] == "FAIL"]
            warns = [c for c in checks if c["status"] == "WARN"]
            self.assertEqual(len(fails), 1, fails)
            self.assertIn("docs/missing.md", fails[0]["message"])
            self.assertEqual(len(warns), 1, warns)
            self.assertIn("docs/absent.md", warns[0]["message"])

    def test_mcp_declared_json_error_and_cross_harness_drift(self) -> None:
        # Malformed JSON -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(root / ".mcp.json", "{bad json")
            c = checks_by_id(audit.run_audit(root, profile="core"))["mcp.declared"]
            self.assertTrue(any(x["status"] == "FAIL" for x in c), c)

        # Drift between .mcp.json and opencode.json -> WARN
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / ".mcp.json",
                json.dumps({"mcpServers": {"a": {}, "b": {}}}),
            )
            write_text(
                root / "opencode.json",
                json.dumps({"mcp": {"a": {}}}),
            )
            c = checks_by_id(audit.run_audit(root, profile="core"))["mcp.declared"]
            warns = [x for x in c if x["status"] == "WARN"]
            self.assertEqual(len(warns), 1, c)
            self.assertIn("b", warns[0]["message"])

        # Matching -> PASS
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(root / ".mcp.json", json.dumps({"mcpServers": {"a": {}}}))
            write_text(root / "opencode.json", json.dumps({"mcp": {"a": {}}}))
            c = checks_by_id(audit.run_audit(root, profile="core"))["mcp.declared"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

    def test_secrets_never_leaked_in_text_or_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / "docs" / "notes.md",
                "Password admin: Xk29!SecretToken99\nSafe ref: ver `.env` (`API_KEY`)\n",
            )
            write_text(
                root / "docs" / "ACCESOS.md",
                "password: VaultOnlyPass999\n",
            )
            write_text(
                root / ".mcp.json",
                json.dumps(
                    {
                        "mcpServers": {
                            "bad": {"headers": {"Authorization": "Bearer superSecretToken12345"}},
                            "good1": {"headers": {"Authorization": "Bearer ${MY_TOKEN}"}},
                            "good2": {"headers": {"Authorization": "Bearer {env:MY_TOKEN}"}},
                        }
                    }
                ),
            )
            report = audit.run_audit(root, profile="core")
            sec_checks = checks_by_id(report)["secrets.scan"]
            fails = [c for c in sec_checks if c["status"] == "FAIL"]
            warns = [c for c in sec_checks if c["status"] == "WARN"]
            self.assertEqual(len(fails), 2, sec_checks)
            self.assertEqual(len(warns), 1, sec_checks)

            text_out = audit.format_text(report)
            json_out = json.dumps(report)
            for secret in ("Xk29!SecretToken99", "superSecretToken12345", "VaultOnlyPass999"):
                self.assertNotIn(secret, text_out)
                self.assertNotIn(secret, json_out)

    def test_secrets_scan_ignores_prose_types_tables_and_filenames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / "docs" / "tech.md",
                "\n".join(
                    [
                        "4. **Design token files**: `tokens.json`, `design-tokens.json`.",
                        "  'auth.password': 'Password',",
                        "| `access_token` | `get_user_setting(\"access_token\")` | OAuth token |",
                        "- `pub fn serialize_token(token: &CrunchyToken) -> String`",
                        '| Extension shows "No token" | Expected on the batch path |',
                    ]
                )
                + "\n",
            )
            # Also confirm real secret in a markdown table IS still caught
            write_text(root / "docs" / "leak.md", "| Password | Xk29!RealPass88 |\n")
            report = audit.run_audit(root, profile="core")
            sec_fails = [c for c in checks_by_id(report)["secrets.scan"] if c["status"] == "FAIL"]
            self.assertEqual(len(sec_fails), 1, sec_fails)
            self.assertIn("docs/leak.md:1", sec_fails[0]["message"])
            self.assertNotIn("Xk29!RealPass88", json.dumps(report))

    def test_index_links_handles_file_uris(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_doc = write_text(root / "docs" / "real.md", "# Real\n")
            missing_uri = f"file://{(root / 'docs' / 'nope.md').as_posix()}"
            write_text(
                root / "AGENTS.md",
                f"# Router\n- [ok](file://{real_doc.as_posix()})\n- [bad]({missing_uri})\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            fails = [c for c in checks_by_id(audit.run_audit(root, profile="core"))["index.links"] if c["status"] == "FAIL"]
            self.assertEqual(len(fails), 1, fails)
            self.assertIn("nope.md", fails[0]["message"])

    def test_skills_hygiene_broken_symlink_and_lowercase_skill_md(self) -> None:
        # Broken symlink + lowercase skill.md -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\nSee skills.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            skills_dir = root / ".agents" / "skills"
            skills_dir.mkdir(parents=True)
            os.symlink("/nonexistent/skill/target", skills_dir / "dead")
            write_text(skills_dir / "badcase" / "skill.md", "# Lowercase\n")
            c = checks_by_id(audit.run_audit(root, profile="core"))["skills.hygiene"]
            fails = [x for x in c if x["status"] == "FAIL"]
            self.assertEqual(len(fails), 2, c)

        # No local skills folder -> PASS (no spurious WARN)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="core"))["skills.hygiene"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

    def test_binary_oversized_and_broken_symlinks_do_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            (root / "docs").mkdir()
            # Invalid UTF-8 + NUL binary .md
            (root / "docs" / "bin.md").write_bytes(b"\xff\xfe\x00\x01password: BinarySecret9999\n")
            # Oversized >2MB .md
            (root / "docs" / "huge.md").write_bytes(b"a" * (2 * 1024 * 1024 + 1024))
            # Broken symlink inside docs/
            os.symlink("/nonexistent/doc.md", root / "docs" / "dangling.md")
            # Pruned node_modules containing secret (must be ignored)
            write_text(
                root / "node_modules" / "pkg" / "README.md",
                "api_key: PrunedSecretValue12345\n",
            )

            report = audit.run_audit(root, profile="core")
            self.assertEqual(report["summary"]["fail"], 0, report)

    def test_strict_mode_and_json_contract_and_sh_shim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Valid AGENTS.md, missing CLAUDE.md -> 0 FAIL, 1 WARN
            write_text(root / "AGENTS.md", "# Router\n")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_normal = audit.main([str(root), "--profile", "core", "--json"])
            self.assertEqual(rc_normal, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(
                set(payload.keys()),
                {"workspace", "profiles_active", "readiness", "summary", "checks"},
            )
            self.assertIn(payload["readiness"]["level"], ("L0", "L1", "L2", "L3", "L4"))
            self.assertEqual(payload["summary"]["fail"], 0)
            self.assertGreaterEqual(payload["summary"]["warn"], 1)
            for chk in payload["checks"]:
                if chk["status"] in ("WARN", "FAIL"):
                    self.assertTrue(chk["fix"], f"Missing fix in {chk}")

            with redirect_stdout(io.StringIO()):
                rc_strict = audit.main([str(root), "--profile", "core", "--strict"])
            self.assertEqual(rc_strict, 1)

            # audit.sh shim test
            proc = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "audit.sh"), str(root), "--profile", "core", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            shim_payload = json.loads(proc.stdout)
            self.assertEqual(shim_payload["summary"], payload["summary"])


class TestProfilesAudit(unittest.TestCase):
    def test_wp_ddev_healthy_no_false_positives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / ".ddev" / "config.yaml", "name: demo\ntype: wordpress\n")
            write_text(root / ".env", "DB_PREFIX=dm_\nWP_URL=https://demo.com\n")
            write_text(root / ".gitignore", ".env\ndocs/ACCESOS.md\n")
            write_text(
                root / ".mcp.json",
                json.dumps({"mcpServers": {"emcp": {"url": "https://demo.ddev.site/wp-json"}}}),
            )
            write_text(
                root / "opencode.json",
                json.dumps({"mcp": {"emcp": {"url": "https://demo.ddev.site/wp-json"}}}),
            )
            write_text(
                root / "AGENTS.md",
                "# Demo Client\n- [docs](docs/README.md)\n- Skills in `.agents/skills/`\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / "docs" / "README.md",
                "MCP: `emcp`. No usa teducas-kb. Prefijo DB `dm_`.\n",
            )
            write_text(
                root / "docs" / "prod.md",
                "En producción el prefijo de tablas es `wp_`.\n",
            )
            write_text(
                root / "docs" / "ACCESOS.md",
                "Prefijo servidor: `live_`.\n",
            )

            report = audit.run_audit(root, profile="auto")
            self.assertEqual(report["profiles_active"], ["core", "wp-ddev"])
            self.assertEqual(report["summary"]["fail"], 0, report)
            by_id = checks_by_id(report)
            self.assertEqual(by_id["wp.teducas_kb"][0]["status"], "PASS")
            self.assertEqual(by_id["wp.ddev_urls"][0]["status"], "PASS")
            self.assertTrue(all(c["status"] != "FAIL" for c in by_id["wp.db_prefix"]))

    def test_wp_ddev_broken_template_catches_all_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / ".ddev" / "config.yaml", "name: demo\n")
            write_text(root / ".env", "DB_PREFIX=ipp_\nWP_URL=\n")
            write_text(
                root / "opencode.json",
                json.dumps({"mcp": {"emcp": {"url": "https://demoservices.ddev.site"}}}),
            )
            write_text(root / "README.md", "MCP teducas-kb disponible en el workspace.\n")
            write_text(
                root / "docs" / "README.md",
                "- [brand](docs/cliente/brand.md)\nPrefijo DB: `ega`\n",
            )
            write_text(root / "docs" / "db.md", "Prefijo de tablas: `ega`\n")

            report = audit.run_audit(root, profile="auto")
            self.assertIn("wp-ddev", report["profiles_active"])
            self.assertGreaterEqual(report["summary"]["fail"], 5, report)
            by_id = checks_by_id(report)
            for cid in ("agents.exists", "index.links", "wp.ddev_urls", "wp.db_prefix", "wp.teducas_kb"):
                self.assertTrue(
                    any(c["status"] == "FAIL" for c in by_id.get(cid, [])),
                    f"Expected FAIL for {cid}, got {by_id.get(cid)}",
                )
            self.assertTrue(
                any(c["status"] == "WARN" for c in by_id.get("wp.env_empty", [])),
                by_id.get("wp.env_empty"),
            )

    def test_wp_ddev_autodetect_ignores_prose_ddev_and_negated_kb_but_catches_affirmative_kb(self) -> None:
        # Subtest A: Node repo with prose .ddev.site example and negated teducas-kb -> NO wp-ddev
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "web", "scripts": {"test": "vitest"}}))
            write_text(root / "AGENTS.md", "# Web\nRun `npm test`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / "docs" / "notes.md",
                "Example URL: https://example.ddev.site. Este proyecto no usa teducas-kb.\n",
            )
            report = audit.run_audit(root, profile="auto")
            self.assertEqual(report["profiles_active"], ["core", "repo"])

        # Subtest B: template-only TEDUCAS workspace (no .ddev/ or .env) claiming teducas-kb -> wp-ddev active & FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "README.md", "Este cliente usa el MCP teducas-kb para consultar POEs.\n")
            report = audit.run_audit(root, profile="auto")
            self.assertIn("wp-ddev", report["profiles_active"])
            by_id = checks_by_id(report)
            self.assertTrue(any(c["status"] == "FAIL" for c in by_id.get("wp.teducas_kb", [])))

    def test_hybrid_monorepo_zero_spurious_warns_and_catches_real_mismatch(self) -> None:
        # Subtest A: yva-shaped hybrid monorepo -> 0 FAIL, 0 WARN, passes --strict
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "yva", "scripts": {"test": "vitest"}}))
            write_text(root / "AGENTS.md", "# YVA\nRun `npm test`.\nSee `apps/cms`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(root / "opencode.json", json.dumps({"mcp": {"agentmemory": {"type": "local"}}}))
            write_text(root / "apps" / "cms" / ".ddev" / "config.yaml", "name: yva\ntype: wordpress\n")
            write_text(root / "apps" / "cms" / "web" / "wp-config.php", "<?php\n")

            report = audit.run_audit(root, profile="auto")
            self.assertEqual(report["profiles_active"], ["core", "wp-ddev", "repo"])
            self.assertEqual(report["summary"]["fail"], 0, report)
            self.assertEqual(report["summary"]["warn"], 0, report)
            with redirect_stdout(io.StringIO()):
                rc = audit.main([str(root), "--strict"])
            self.assertEqual(rc, 0)

        # Subtest B: hybrid monorepo where opencode.json points to wrong .ddev.site -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "yva", "scripts": {"test": "vitest"}}))
            write_text(root / "AGENTS.md", "# YVA\nRun `npm test`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / "opencode.json",
                json.dumps({"mcp": {"emcp": {"url": "https://wrongsite.ddev.site"}}}),
            )
            write_text(root / "apps" / "cms" / ".ddev" / "config.yaml", "name: yva\n")
            report = audit.run_audit(root, profile="auto")
            by_id = checks_by_id(report)
            self.assertTrue(any(c["status"] == "FAIL" for c in by_id.get("wp.ddev_urls", [])), report)

    def test_repo_commands_ignores_builtins_and_catches_missing_scripts_and_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "package.json",
                json.dumps({"name": "app", "scripts": {"build": "vite", "lint": "eslint ."}}),
            )
            write_text(root / "Makefile", ".PHONY: check\ncheck:\n\techo ok\n")
            write_text(root / "scripts" / "verify.sh", "#!/usr/bin/env bash\necho ok\n")
            write_text(
                root / "AGENTS.md",
                "\n".join(
                    [
                        "# App",
                        "```bash",
                        "npm install",
                        "npm test",
                        "pnpm install",
                        "bun install",
                        "npm run build",
                        "pnpm lint",
                        "make check",
                        "./scripts/verify.sh",
                        "```",
                    ]
                )
                + "\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")

            report = audit.run_audit(root, profile="auto")
            by_id = checks_by_id(report)
            self.assertEqual(by_id["repo.commands"][0]["status"], "PASS", report)
            self.assertEqual(by_id["repo.backpressure"][0]["status"], "PASS", report)

            # Now inject ghost commands -> FAIL naming each missing item
            write_text(
                root / "AGENTS.md",
                "\n".join(
                    [
                        "# App",
                        "```bash",
                        "npm run ghost-script",
                        "make ghost-target",
                        "./scripts/missing.sh",
                        "```",
                    ]
                )
                + "\n",
            )
            bad_report = audit.run_audit(root, profile="auto")
            cmd_fails = [c for c in checks_by_id(bad_report)["repo.commands"] if c["status"] == "FAIL"]
            self.assertEqual(len(cmd_fails), 3, cmd_fails)
            joined = " ".join(c["message"] for c in cmd_fails)
            for missing in ("ghost-script", "ghost-target", "scripts/missing.sh"):
                self.assertIn(missing, joined)
            for c in cmd_fails:
                self.assertTrue(c["fix"])

    def test_repo_backpressure_env_example_and_monorepo_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "mono", "scripts": {"test": "jest"}}))
            write_text(root / ".env", "API_URL=http://localhost:3000\n")
            write_text(root / ".gitignore", ".env\n")
            write_text(root / "packages" / "api" / "package.json", json.dumps({"name": "api"}))
            write_text(root / "AGENTS.md", "# Mono\nOverview of project architecture.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")

            report = audit.run_audit(root, profile="auto")
            self.assertEqual(report["summary"]["fail"], 0, report)
            by_id = checks_by_id(report)
            for cid in ("repo.backpressure", "repo.env_example", "repo.monorepo_hint"):
                self.assertEqual(by_id[cid][0]["status"], "WARN", f"{cid}: {by_id.get(cid)}")
                self.assertTrue(by_id[cid][0]["fix"])


class TestAdversarialFixes(unittest.TestCase):
    def test_f1_agents_symlink_to_claude_md_passes_without_destructive_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "CLAUDE.md", "# Shared Rules\n")
            os.symlink("CLAUDE.md", root / "AGENTS.md")
            c = checks_by_id(audit.run_audit(root, profile="core"))["claude.parity"]
            self.assertEqual(c[0]["status"], "PASS", c)

    def test_f2_wp_ddev_urls_ignores_ddev_domain_in_mcp_server_key_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / ".ddev" / "config.yaml", "name: ecaghr\n")
            write_text(root / ".env", "DB_PREFIX=eca_\n")
            write_text(root / ".gitignore", ".env\n")
            write_text(root / "AGENTS.md", "# Client\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / ".mcp.json",
                json.dumps(
                    {
                        "mcpServers": {
                            "emcp-ecaghr.ddev.site-local": {
                                "url": "https://ecaghr.ddev.site/wp-json/mcp/emcp-tools-server"
                            }
                        }
                    }
                ),
            )
            c = checks_by_id(audit.run_audit(root, profile="auto"))["wp.ddev_urls"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

    def test_f3_wp_db_prefix_ignores_non_db_prefixes_and_multiword_negations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / ".ddev" / "config.yaml", "name: lumafe\n")
            write_text(root / ".env", "DB_PREFIX=lum_\n")
            write_text(root / ".gitignore", ".env\n")
            write_text(root / "AGENTS.md", "# Lumafe\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(root / "docs" / "pay.md", "Stripe webhook secret prefix: `whsec_`.\n")
            write_text(root / "docs" / "curso.md", "Prefijo pendiente de archivo: `PENDIENTE`.\n")
            write_text(root / "docs" / "a.md", "Prefijo DB: no usar `wp_`.\n")
            write_text(root / "docs" / "b.md", "Prefijo de tablas DB: nunca usar `wp_`.\n")
            c = checks_by_id(audit.run_audit(root, profile="auto"))["wp.db_prefix"]
            self.assertTrue(all(x["status"] != "FAIL" for x in c), c)

    def test_f4_secrets_catches_mcp_env_headers_dollar_bearer_wp_app_pass_and_ignores_mock_token(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / ".mcp.json",
                json.dumps(
                    {
                        "mcpServers": {
                            "s1": {
                                "env": {"OPENAI_API_KEY": "sk-proj-RealKey9876543210"},
                                "headers": {
                                    "X-API-Key": "live_key_9876543210ab",
                                    "Authorization": "Bearer abc$XYZ987654321",
                                },
                            },
                            "safe": {
                                "env": {"OPENAI_API_KEY": "${OPENAI_API_KEY}"},
                                "headers": {"Authorization": "Bearer ${API_TOKEN}"},
                            },
                        }
                    },
                    indent=2,
                ),
            )
            write_text(
                root / "docs" / "leaks.md",
                "\n".join(
                    [
                        "Password: dlPl vhY8 9AVq tJcV tBoR 3KfU",
                        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload12345.sig99",
                        "API Key: sk-live-9876543210abcdef (move to .env)",
                    ]
                )
                + "\n",
            )
            write_text(
                root / "docs" / "plan.md",
                "```ts\nconst mock = { token: 'TOKEN123' };\n```\n",
            )
            report = audit.run_audit(root, profile="core")
            sec_fails = [c for c in checks_by_id(report)["secrets.scan"] if c["status"] == "FAIL"]
            ev = " ".join(e for c in sec_fails for e in c["evidence"])
            # All 3 markdown leaks + MCP env/headers/dollar-bearer must fail, plan.md mock must NOT fail
            self.assertNotIn("docs/plan.md", ev, sec_fails)
            self.assertIn("docs/leaks.md:1", ev, sec_fails)
            self.assertIn("docs/leaks.md:2", ev, sec_fails)
            self.assertIn("docs/leaks.md:3", ev, sec_fails)
            mcp_fails = [c for c in sec_fails if ".mcp.json" in " ".join(c["evidence"])]
            self.assertGreaterEqual(len(mcp_fails), 3, mcp_fails)
            # Zero secret leakage
            blob = audit.format_text(report) + json.dumps(report)
            for s in (
                "sk-proj-RealKey9876543210",
                "live_key_9876543210ab",
                "abc$XYZ987654321",
                "dlPl vhY8",
                "eyJhbGciOiJIUzI1NiJ9",
                "sk-live-9876543210abcdef",
            ):
                self.assertNotIn(s, blob)

    def test_f5_index_links_ignores_code_blocks_and_pendiente_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "AGENTS.md",
                "\n".join(
                    [
                        "# Router",
                        "```ts",
                        "const x = handlers[route](payload);",
                        "```",
                        "- [brand](docs/brand.md) — no existe (pendiente)",
                        "- `docs/roadmap.md` — pendiente",
                    ]
                )
                + "\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            checks = checks_by_id(audit.run_audit(root, profile="core"))["index.links"]
            self.assertTrue(all(c["status"] == "PASS" for c in checks), checks)

    def test_f6_repo_commands_ignores_shell_comments_and_checks_subpackage_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "root", "scripts": {"build": "tsc"}}))
            write_text(
                root / "services" / "auth" / "package.json",
                json.dumps({"name": "auth", "scripts": {"dev": "tsx watch"}}),
            )
            write_text(root / "Makefile", "build:\n\techo ok\n")
            write_text(
                root / "AGENTS.md",
                "\n".join(
                    [
                        "# Monorepo",
                        "```bash",
                        "# make sure you run build before deploying",
                        "make build",
                        "cd services/auth && npm run dev",
                        "```",
                    ]
                )
                + "\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="auto"))["repo.commands"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

    def test_f7_skills_hygiene_catches_broken_skill_md_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\nSee skills.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            sk = root / ".agents" / "skills" / "broken-link-skill"
            sk.mkdir(parents=True)
            os.symlink("/nonexistent/SKILL.md", sk / "SKILL.md")
            c = checks_by_id(audit.run_audit(root, profile="core"))["skills.hygiene"]
            self.assertTrue(any(x["status"] == "FAIL" for x in c), c)

    def test_f8_meta_workspace_with_multiple_client_ddevs_does_not_pick_first_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Meta Workspace\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(root / "clientes" / "a.com" / ".ddev" / "config.yaml", "name: sitea\n")
            write_text(root / "clientes" / "b.com" / ".ddev" / "config.yaml", "name: siteb\n")
            write_text(root / "clientes" / "b.com" / "README.md", "URL: https://siteb.ddev.site\n")
            self.assertIsNone(audit.find_ddev_config(root))

    def test_f9_negated_teducas_kb_with_long_clause_or_parens_does_not_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "AGENTS.md",
                "# Client\nLos clientes no deben tener configurado teducas-kb (nunca usar teducas-kb aquí).\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            report = audit.run_audit(root, profile="auto")
            self.assertNotIn("wp-ddev", report["profiles_active"], report)
            forced = audit.run_audit(root, profile="wp-ddev")
            c = checks_by_id(forced)["wp.teducas_kb"]
            self.assertEqual(c[0]["status"], "PASS", c)

    def test_f10_repo_backpressure_requires_command_not_plain_prose(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "app", "scripts": {"test": "vitest"}}))
            write_text(
                root / "AGENTS.md",
                "# App\nAlways check style carefully before you build a new feature.\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="auto"))["repo.backpressure"]
            self.assertEqual(c[0]["status"], "WARN", c)


class TestDeferredMinors(unittest.TestCase):
    def test_m1_monorepo_hint_reads_package_json_workspaces_globs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "package.json",
                json.dumps({"name": "ws", "workspaces": ["services/*"]}),
            )
            write_text(root / "services" / "billing" / "package.json", json.dumps({"name": "billing"}))
            write_text(root / "AGENTS.md", "# WS\nRun `npm test`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="auto"))["repo.monorepo_hint"]
            self.assertEqual(c[0]["status"], "WARN", c)
            self.assertIn("services/billing", c[0]["message"])

    def test_m2_pkg_builtins_covers_pnpm_yarn_extras(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "app", "scripts": {"test": "vitest"}}))
            write_text(
                root / "AGENTS.md",
                "# App\n```bash\npnpm fetch\npnpm doctor\npnpm approve-builds\nyarn explain\nyarn constraints\n```\n",
            )
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="auto"))["repo.commands"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

    def test_m3_file_localhost_uri_resolves_local_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = write_text(root / "docs" / "ok.md", "# OK\n")
            write_text(root / "AGENTS.md", f"# Router\n- [ok](file://localhost{real.as_posix()})\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="core"))["index.links"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

    def test_m4_wp_env_empty_catches_quoted_empty_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / ".ddev" / "config.yaml", "name: demo\n")
            write_text(root / ".env", 'DB_PREFIX=dm_\nWP_URL=""\nSSH_HOST=\'\'\n')
            write_text(root / ".gitignore", ".env\n")
            write_text(root / "AGENTS.md", "# Demo\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            c = checks_by_id(audit.run_audit(root, profile="auto"))["wp.env_empty"]
            self.assertEqual(len(c), 2, c)

    def test_m5_secrets_gitignore_accepts_glob_env_patterns(self) -> None:
        for pattern in ("**/.env", "*.env", ".env.*"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                write_text(root / "AGENTS.md", "# Router\n")
                os.symlink("AGENTS.md", root / "CLAUDE.md")
                write_text(root / ".env", "KEY=1\n")
                write_text(root / ".gitignore", f"{pattern}\n")
                c = checks_by_id(audit.run_audit(root, profile="core"))["secrets.gitignore"]
                self.assertEqual(c[0]["status"], "PASS", f"pattern={pattern} got {c}")


class TestV11Features(unittest.TestCase):
    def test_rules_hygiene_healthy_one_rules_folder_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / ".agents" / "rules" / "ts.md",
                '---\nalwaysApply: false\nglobs: "*.ts,*.tsx"\npaths:\n  - "**/*.ts"\n  - "**/*.tsx"\n---\n# TS Rule\n',
            )
            (root / ".claude" / "rules").mkdir(parents=True)
            (root / ".cursor" / "rules").mkdir(parents=True)
            os.symlink("../../.agents/rules/ts.md", root / ".claude" / "rules" / "ts.md")
            os.symlink("../../.agents/rules/ts.md", root / ".cursor" / "rules" / "ts.mdc")

            report = audit.run_audit(root, profile="core")
            c = checks_by_id(report)["rules.hygiene"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

    def test_rules_hygiene_catches_wrong_extensions_yaml_list_globs_missing_paths_and_dupes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(root / ".agents" / "rules" / "api.md", "---\npaths:\n  - api/**\n---\n# API\n")
            # 1) .claude/rules/*.mdc -> FAIL
            write_text(root / ".claude" / "rules" / "bad.mdc", "# Bad\n")
            # 2) .claude/rules/*.md without paths: -> WARN, and duplicate regular copy of api.md -> WARN
            write_text(root / ".claude" / "rules" / "api.md", "---\nalwaysApply: true\n---\n# Copy\n")
            # 3) .cursor/rules/*.md -> FAIL
            write_text(root / ".cursor" / "rules" / "plain.md", "# Plain\n")
            # 4) .cursor/rules/*.mdc with YAML list globs -> FAIL
            write_text(
                root / ".cursor" / "rules" / "listglobs.mdc",
                "---\nglobs:\n  - '*.ts'\n  - '*.tsx'\n---\n# List globs\n",
            )
            # 5) broken symlink -> FAIL
            os.symlink("../../.agents/rules/ghost.md", root / ".claude" / "rules" / "ghost.md")

            c = checks_by_id(audit.run_audit(root, profile="core"))["rules.hygiene"]
            fails = [x for x in c if x["status"] == "FAIL"]
            warns = [x for x in c if x["status"] == "WARN"]
            self.assertGreaterEqual(len(fails), 4, c)
            self.assertGreaterEqual(len(warns), 2, c)
            for item in fails + warns:
                self.assertTrue(item["fix"], item)

    def test_hooks_hygiene_validates_claude_settings_json_scripts_and_secrets(self) -> None:
        # Healthy hook referencing existing script via $CLAUDE_PROJECT_DIR
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(root / ".claude" / "hooks" / "guard.sh", "#!/usr/bin/env bash\nexit 0\n")
            write_text(
                root / ".claude" / "settings.json",
                json.dumps(
                    {
                        "hooks": {
                            "PreToolUse": [
                                {
                                    "matcher": "Bash",
                                    "hooks": [
                                        {
                                            "type": "command",
                                            "command": 'bash "$CLAUDE_PROJECT_DIR/.claude/hooks/guard.sh"',
                                        }
                                    ],
                                }
                            ]
                        }
                    }
                ),
            )
            c = checks_by_id(audit.run_audit(root, profile="core"))["hooks.hygiene"]
            self.assertTrue(all(x["status"] == "PASS" for x in c), c)

        # Broken hook script + literal secret in settings.json -> FAIL, zero secret leak
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Router\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            write_text(
                root / ".claude" / "settings.json",
                json.dumps(
                    {
                        "env": {"API_TOKEN": "sk-proj-HookLeak987654321"},
                        "hooks": {
                            "Stop": [
                                {
                                    "hooks": [
                                        {"type": "command", "command": "bash .claude/hooks/missing.sh"}
                                    ]
                                }
                            ]
                        },
                    }
                ),
            )
            report = audit.run_audit(root, profile="core")
            c = checks_by_id(report)["hooks.hygiene"]
            fails = [x for x in c if x["status"] == "FAIL"]
            self.assertGreaterEqual(len(fails), 2, c)
            self.assertNotIn("sk-proj-HookLeak987654321", json.dumps(report))

    def test_repo_static_gates_and_repro_env(self) -> None:
        # Non-strict tsconfig + dependencies without lockfile -> WARNs
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "package.json",
                json.dumps({"name": "web", "scripts": {"test": "vitest"}, "dependencies": {"react": "^19"}}),
            )
            write_text(root / "tsconfig.json", json.dumps({"compilerOptions": {"strict": False}}))
            write_text(root / "AGENTS.md", "# Web\nRun `npm test`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            by_id = checks_by_id(audit.run_audit(root, profile="auto"))
            self.assertEqual(by_id["repo.static_gates"][0]["status"], "WARN", by_id)
            self.assertEqual(by_id["repo.repro_env"][0]["status"], "WARN", by_id)

        # Strict tsconfig (with JSONC comment) + lockfile + CI workflow -> PASS
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "package.json",
                json.dumps({"name": "web", "scripts": {"test": "vitest"}, "dependencies": {"react": "^19"}}),
            )
            write_text(root / "pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
            write_text(root / ".nvmrc", "22\n")
            write_text(
                root / "tsconfig.json",
                '// comment\n{\n  "compilerOptions": {\n    "strict": true\n  }\n}\n',
            )
            write_text(root / ".github" / "workflows" / "ci.yml", "name: CI\n")
            write_text(root / "AGENTS.md", "# Web\nRun `npm test`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            by_id = checks_by_id(audit.run_audit(root, profile="auto"))
            self.assertTrue(all(x["status"] == "PASS" for x in by_id["repo.static_gates"]), by_id)
            self.assertTrue(all(x["status"] == "PASS" for x in by_id["repo.repro_env"]), by_id)

    def test_readiness_levels_l0_to_l4_deterministic_progression(self) -> None:
        # L0: missing AGENTS.md
        with tempfile.TemporaryDirectory() as tmp:
            r0 = audit.run_audit(Path(tmp), profile="core")
            self.assertEqual(r0["readiness"]["level"], "L0")

        # L1: AGENTS.md exists but has FAIL (bloated >250L)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "\n".join(f"r{i}" for i in range(260)) + "\n")
            r1 = audit.run_audit(root, profile="core")
            self.assertEqual(r1["readiness"]["level"], "L1")

        # L2: 0 FAIL, basic documented repo (missing CLAUDE.md -> WARN, no static/repro)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# Small Repo\n")
            r2 = audit.run_audit(root, profile="core")
            self.assertEqual(r2["readiness"]["level"], "L2")

        # L3: 0 FAIL, CLAUDE.md parity PASS + backpressure PASS + lockfile, but has a WARN (.env without .env.example)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "a", "scripts": {"test": "vitest"}}))
            write_text(root / "pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
            write_text(root / ".env", "KEY=1\n")
            write_text(root / ".gitignore", ".env\n")
            write_text(root / "AGENTS.md", "# App\nRun `npm test`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            r3 = audit.run_audit(root, profile="auto")
            self.assertEqual(r3["readiness"]["level"], "L3", r3)

        # L4: L3 + 0 WARN + path-scoped rules or CI/hooks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "package.json", json.dumps({"name": "a", "scripts": {"test": "vitest"}}))
            write_text(root / "pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
            write_text(root / ".nvmrc", "22\n")
            write_text(root / ".github" / "workflows" / "ci.yml", "name: CI\n")
            write_text(root / "AGENTS.md", "# App\nRun `npm test`.\n")
            os.symlink("AGENTS.md", root / "CLAUDE.md")
            r4 = audit.run_audit(root, profile="auto")
            self.assertEqual(r4["readiness"]["level"], "L4", r4)
            self.assertIn("READINESS: L4", audit.format_text(r4))


if __name__ == "__main__":
    unittest.main()
