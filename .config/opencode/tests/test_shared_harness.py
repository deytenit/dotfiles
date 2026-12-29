import re
import sys
import tomllib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOTFILES = ROOT.parents[1]
SKILLS = ROOT / "skills"
SKILLS_README = SKILLS / "README.md"
AGENTS = ROOT / "AGENTS.md"
AGENT_DIR = DOTFILES / ".codex" / "agents"

sys.path.insert(0, str(DOTFILES / ".local" / "share" / "dotfiles" / "vendor"))
import yaml_parser  # noqa: E402


PORTABLE_SKILLS = {
    "author", "debug", "deliver", "design", "dispatch", "grill", "handoff",
    "implement", "learn", "plan", "refine", "research", "review", "ru-text",
    "setup", "solve", "to-questionnaire", "vibe-review",
}
SHARED = {"artifact-policy.md", "agent-workflow.md", "profiles.py", "state.py"}
ARTIFACT_PRODUCERS = PORTABLE_SKILLS - {"grill", "ru-text", "setup", "vibe-review"}


DISALLOWED_SKILL_PATTERNS = {
    "named VCS": re.compile(
        r"(?i)\b(?:git|svn|subversion|mercurial|perforce|fossil)\b|(?<!\w)hg(?!\w)"
    ),
    "worktree workflow": re.compile(r"(?i)\bworktrees?\b"),
    "Claude-specific wording": re.compile(r"(?i)\bclaude(?: code)?\b"),
    "Copilot-specific wording": re.compile(r"(?i)\bcopilot(?: cli)?\b"),
    "fixed task API": re.compile(r"(?i)\bTodoWrite\b|\bTask tool\b"),
    "browser presentation": re.compile(r"(?i)\bbrowser\b|visual companion"),
    "old artifact location": re.compile(r"docs/superpowers|docs/plans|temporary directory"),
    "fixed package or shell command": re.compile(
        r"(?i)\b(?:npm|pnpm|yarn|pytest|curl|wget)\s|\bbash\b|\.superpowers/"
    ),
}

PRIVATE_BUNDLE_PATTERNS = {
    "absolute home path": re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+"),
    "provider binding": re.compile(r"(?i)\b(?:joplin|qmd)\b"),
    "private service": re.compile(r"(?i)\b[\w.-]+\.(?:internal|corp|intranet)\b"),
    "task identifier": re.compile(r"\b[A-Z][A-Z0-9_]{2,}-\d{4,}\b"),
}


class SharedHarnessTest(unittest.TestCase):
    def skill_text(self, name):
        return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")

    def test_personal_agents_is_portable(self):
        text = AGENTS.read_text(encoding="utf-8")
        lowered = text.lower()
        self.assertNotRegex(lowered, r"\bgit\b")
        self.assertIn("300 seconds", lowered)
        self.assertIn("30 seconds", lowered)
        self.assertIn("closest applicable project instructions", lowered)
        self.assertIn("comments that merely restate the code", lowered)

    def test_straps_link_individual_skill_entries_and_agents_but_copy_instructions(self):
        opencode = yaml_parser.safe_load((ROOT / "strap.yaml").read_text(encoding="utf-8"))
        skills = yaml_parser.safe_load((ROOT / "skills.strap.yaml").read_text(encoding="utf-8"))
        instructions = yaml_parser.safe_load((ROOT / "instructions.strap.yaml").read_text(encoding="utf-8"))
        codex = yaml_parser.safe_load((DOTFILES / ".codex" / "strap.yaml").read_text(encoding="utf-8"))
        skill_entries = [
            ("skills/_shared/artifact-policy.md", "_shared/artifact-policy.md"),
            ("skills/_shared/agent-workflow.md", "_shared/agent-workflow.md"),
            ("skills/_shared/profiles.py", "_shared/profiles.py"),
            ("skills/_shared/state.py", "_shared/state.py"),
            *[(f"skills/{name}", name) for name in sorted(PORTABLE_SKILLS)],
        ]
        skill_targets = (
            "~/.config/opencode/skills",
            "~/.agents/skills",
            "~/.claude/skills",
            "~/.gemini/config/skills",
            "~/.cursor/skills",
        )
        self.assertEqual(opencode["platforms"]["generic"]["link"], ["opencode.jsonc"])
        self.assertEqual(skills["platforms"]["generic"], {
            "link": [
                [source, f"{target}/{relative_target}"]
                for target in skill_targets
                for source, relative_target in skill_entries
            ],
        })
        self.assertEqual(instructions["platforms"]["generic"], {
            "copy": [
                {"source": "AGENTS.md", "target": "~/.config/opencode/AGENTS.md", "force": True},
                {"source": "AGENTS.md", "target": "~/.codex/AGENTS.md", "force": True},
                {"source": "AGENTS.md", "target": "~/.claude/CLAUDE.md", "force": True},
                {"source": "AGENTS.md", "target": "~/.gemini/GEMINI.md", "force": True},
            ],
        })
        self.assertEqual(codex["platforms"]["generic"], {
            "link": [
                ["agents/checker.toml", "~/.codex/agents/checker.toml"],
                ["agents/implementer.toml", "~/.codex/agents/implementer.toml"],
                ["agents/researcher.toml", "~/.codex/agents/researcher.toml"],
            ],
        })

    def test_skill_entries_are_local_directories(self):
        external = sorted(
            entry.name
            for entry in SKILLS.iterdir()
            if entry.name not in {"README.md", "_shared"} and entry.is_symlink()
        )
        self.assertEqual(external, [])

    def test_skill_catalog_is_exact(self):
        actual = {
            entry.name
            for entry in SKILLS.iterdir()
            if entry.is_dir() and entry.name != "_shared"
        }
        self.assertEqual(actual, PORTABLE_SKILLS)
        self.assertEqual({p.name for p in (SKILLS / "_shared").iterdir() if p.is_file()}, SHARED)

    def test_skill_frontmatter_matches_directory(self):
        for name in sorted(PORTABLE_SKILLS):
            with self.subTest(skill=name):
                text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
                match = re.match(r"\A---\n(?P<header>.*?)\n---\n", text, re.DOTALL)
                self.assertIsNotNone(match)
                header = match.group("header")
                self.assertRegex(header, rf"(?m)^name:\s*[\"']?{re.escape(name)}[\"']?\s*$")
                self.assertRegex(header, r"(?m)^description:\s*.+$")

    def test_skill_instructions_are_tool_neutral(self):
        failures = []
        paths = [AGENTS, *self.portable_files(), *sorted((ROOT / "tests/cases").glob("*.md"))]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for label, pattern in DISALLOWED_SKILL_PATTERNS.items():
                if pattern.search(text):
                    failures.append(f"{path.relative_to(DOTFILES)}: {label}")
        self.assertEqual(failures, [])

    def portable_files(self):
        for folder in sorted(PORTABLE_SKILLS | {"_shared"}):
            for path in (SKILLS / folder).rglob("*"):
                self.assertFalse(path.is_symlink(), path)
                if path.suffix in {".md", ".py", ".json", ".yaml", ".yml", ".toml", ".sh", ".txt"}:
                    yield path

    def test_local_markdown_references_resolve(self):
        for path in [SKILLS_README, *self.portable_files()]:
            if path.suffix != ".md":
                continue
            links = re.findall(r"\[[^]]+\]\(([^)]+)\)", path.read_text(encoding="utf-8"))
            for link in links:
                if link.startswith(("https://", "http://", "#", "mailto:")):
                    continue
                with self.subTest(path=path.relative_to(SKILLS), link=link):
                    target = (path.parent / link.partition("#")[0]).resolve()
                    self.assertTrue(target.is_relative_to(SKILLS) and target.is_file(), target)

    def test_named_vcs_guard_catches_provider_assumptions(self):
        pattern = DISALLOWED_SKILL_PATTERNS["named VCS"]
        for text in ("git commit", "svn commit", "hg commit", "perforce submit", "fossil commit"):
            with self.subTest(text=text):
                self.assertRegex(text, pattern)
        for text in ("semantic commit", "state-management capability", "safe synchronization"):
            with self.subTest(text=text):
                self.assertNotRegex(text, pattern)

    def test_public_bundle_contains_no_private_scope_markers(self):
        paths = [
            AGENTS,
            ROOT / "opencode.jsonc",
            ROOT / "strap.yaml",
            SKILLS_README,
            ROOT / "skills.strap.yaml",
            *self.portable_files(),
            *sorted((ROOT / "tests/cases").glob("*.md")),
            *sorted(AGENT_DIR.glob("*.toml")),
        ]
        failures = []
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for label, pattern in PRIVATE_BUNDLE_PATTERNS.items():
                if pattern.search(text):
                    failures.append(f"{path.relative_to(DOTFILES)}: {label}")
        self.assertEqual(failures, [])

    def test_artifact_producers_use_shared_policy(self):
        for name in sorted(ARTIFACT_PRODUCERS):
            with self.subTest(skill=name):
                text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn("../_shared/artifact-policy.md", text)

    def test_knowledge_hooks_have_an_explicit_destination(self):
        for name in ("solve", "debug", "research", "refine"):
            with self.subTest(name=name):
                self.assertIn("../learn/SKILL.md", self.skill_text(name))
        self.assertIn("knowledge", AGENTS.read_text().lower())
        self.assertIn("../author/SKILL.md", self.skill_text("learn"))

    def test_credits_and_catalog_are_documented(self):
        guide = SKILLS_README.read_text()
        for name in PORTABLE_SKILLS:
            with self.subTest(name=name):
                self.assertIn(f"({name}/SKILL.md)", guide)
        for attribution in ("obra/superpowers", "Matt Pocock", "talkstream/ru-text", "agent-runbooks/skills"):
            self.assertIn(attribution, guide)
        self.assertTrue((SKILLS / "ru-text/LICENSE").is_file())

    def test_execution_routes_have_no_legacy_dependencies(self):
        retired = {
            "all-green", "brainstorming", "continuous-driven-development", "finishing-a-development-branch",
            "grill-me", "grilling", "receiving-code-review", "requesting-code-review", "review-changes",
            "subagent-driven-development", "systematic-debugging", "verification-before-completion",
            "writing-plans", "writing-skills",
        }
        for path in self.portable_files():
            refs = re.findall(r"(?:\$|`|\.\./)([a-z][a-z-]+)(?=`|/|\s|$)", path.read_text())
            self.assertFalse(retired.intersection(refs), path)
        self.assertIn("--batch", self.skill_text("grill"))
        self.assertIn("inline", self.skill_text("implement"))
        self.assertIn("independent", self.skill_text("implement"))

    def test_vibe_review_requires_an_explicit_request(self):
        skill = SKILLS / "vibe-review"
        header = self.skill_text(skill.name).split("---", 2)[1]
        self.assertIs(yaml_parser.safe_load(header)["disable-model-invocation"], True)
        policy = yaml_parser.safe_load((skill / "agents/openai.yaml").read_text())["policy"]
        self.assertIs(policy["allow_implicit_invocation"], False)
        for path in self.portable_files():
            if skill not in path.parents:
                self.assertNotIn("vibe-review", path.read_text(), path)

    def test_codex_agent_manifests(self):
        expected = {
            "implementer": ("gpt-6.1-terra", "medium", None),
            "researcher": ("gpt-6-luna", "high", "read-only"),
            "checker": ("gpt-6.1-sol", "medium", "read-only"),
        }
        self.assertEqual(
            {path.stem for path in AGENT_DIR.glob("*.toml")},
            set(expected),
        )
        for name, (model, effort, sandbox) in expected.items():
            with self.subTest(agent=name):
                data = tomllib.loads((AGENT_DIR / f"{name}.toml").read_text(encoding="utf-8"))
                self.assertEqual(data["name"], name)
                self.assertEqual(data["model"], model)
                self.assertEqual(data["model_reasoning_effort"], effort)
                self.assertEqual(data.get("sandbox_mode"), sandbox)
                self.assertTrue(data["description"])
                self.assertIn("Do not spawn", data["developer_instructions"])
                self.assertNotRegex(data["developer_instructions"].lower(), r"\bgit\b|worktree")

    def test_solve_declares_autonomous_routes_and_manifest(self):
        text = self.skill_text("solve")
        for name in ("design", "plan", "implement", "review", "deliver"):
            self.assertIn(f"../{name}/SKILL.md", text)
        self.assertIn("clarify", text)
        self.assertIn("draft_confirmed", text)
        self.assertIn("manifest-schema.md", text)
        self.assertIn("environment-discovery.md", text)
        self.assertIn("routing.md", text)

    def test_delivery_preserves_the_publication_boundary(self):
        delivery = self.skill_text("deliver")
        self.assertIn("Never publish first", delivery)
        self.assertIn("runs no project checks", delivery)
        self.assertIn("expected_tip", delivery)
        self.assertIn("pr_republish", delivery)

    def test_solve_references_are_direct_and_present(self):
        text = self.skill_text("solve")
        links = re.findall(r"\[[^]]+\]\(([^)]+\.md)\)", text)
        self.assertEqual(
            set(links),
            {"manifest-schema.md", "environment-discovery.md", "routing.md", "../_shared/artifact-policy.md",
             "../design/SKILL.md", "../plan/SKILL.md", "../implement/SKILL.md", "../review/SKILL.md",
             "../deliver/SKILL.md", "../refine/timer.md", "../learn/SKILL.md"},
        )
        for link in links:
            self.assertTrue((SKILLS / "solve" / link).resolve().is_file())

    def test_design_delegates_details_without_approving(self):
        design = self.skill_text("design")
        self.assertIn("Давай дальше сам", design)
        self.assertIn("Final approval is still pending", design)
        self.assertIn("solve", self.skill_text("plan"))

    def test_solve_manifest_records_authority_identity_and_terminal_result(self):
        text = (SKILLS / "solve" / "manifest-schema.md").read_text(encoding="utf-8")
        self.assertIn("- Solve authorization", text)
        self.assertIn("- Branch-name derivation", text)
        self.assertIn("- Terminal result", text)

    def test_solve_forbids_public_fallback(self):
        delivery = self.skill_text("deliver").lower()
        discovery = (SKILLS / "solve" / "environment-discovery.md").read_text(encoding="utf-8").lower()
        self.assertIn("substitute a public pr for a draft", delivery)
        self.assertIn("never substitute a public", discovery)


if __name__ == "__main__":
    unittest.main()
