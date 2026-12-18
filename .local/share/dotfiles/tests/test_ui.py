import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from dotfiles.strap.models import SetupMode
from dotfiles.strap.models import StrapDefinition, StrapPlan
from dotfiles.strap.ui import QuestionaryUI, impact_summary, render_catalog, render_review
from dotfiles.strap.planner import combine_plans


class FakePrompt:
    def ask(self):
        return SetupMode.CHOOSE


class UIRegressionTest(unittest.TestCase):
    def test_mode_choices_are_questionary_choice_objects(self):
        received = []
        module = types.SimpleNamespace(
            Choice=lambda title, value: {"title": title, "value": value},
            select=lambda message, choices: received.append(choices) or FakePrompt(),
        )
        with patch("dotfiles.vendor.activate_wheels"), patch.dict(sys.modules, {"questionary": module}):
            ui = QuestionaryUI()
            self.assertEqual(ui.choose_mode(), SetupMode.CHOOSE)
        self.assertEqual(received[0], [
            {"title": "Choose configurations", "value": SetupMode.CHOOSE},
            {"title": "Set up everything", "value": SetupMode.COMPLETE},
        ])

    def test_selection_groups_choices_with_separators_and_compact_trivia(self):
        received = []
        module = types.SimpleNamespace(
            Choice=lambda title, value, checked=False: {"choice": title, "value": value, "checked": checked},
            Separator=lambda title: {"separator": title},
            checkbox=lambda message, choices, instruction: received.append(choices) or FakePrompt(),
        )
        plans = (
            StrapPlan(StrapDefinition("one", __file__, "One", "Agent Harness", (), (), "Helpful tools"), (), ()),
            StrapPlan(StrapDefinition("two", __file__, "Two", "CLI", (), (), "Handy commands"), (), ()),
        )
        with patch("dotfiles.vendor.activate_wheels"), patch.dict(sys.modules, {"questionary": module}):
            ui = QuestionaryUI()
            ui.choose_straps(plans)
        self.assertEqual(received[0], [
            {"separator": "── Agent Harness ──"},
            {"choice": "One — Helpful tools (no changes)", "value": "one", "checked": False},
            {"separator": "── CLI ──"},
            {"choice": "Two — Handy commands (no changes)", "value": "two", "checked": False},
        ])

    def test_hook_only_plan_shows_commands_in_catalog_and_review(self):
        home = Path("/home/test")
        strap = StrapDefinition(
            "hooks.strap.yaml", home / "hooks.strap.yaml", "Hooks", "System", (), (),
            pre_commands=('mkdir -p "$HOME/config"',), post_commands=("echo ready",),
        )
        preview = StrapPlan(strap, (), ())
        plan = combine_plans((preview,), home=home, reconcile_all_cron=False)
        self.assertEqual(impact_summary(preview), "1 pre hook · 1 post hook")
        self.assertEqual(render_catalog((preview,), home), '\n'.join((
            "System", "  Hooks: 1 pre hook · 1 post hook",
            '    pre: mkdir -p "$HOME/config"', "    post: echo ready",
        )))
        self.assertEqual(render_review(plan, home), '\n'.join((
            "Setup review", "Pre hooks (hooks.strap.yaml):", '  mkdir -p "$HOME/config"',
            "Post hooks (hooks.strap.yaml):", "  echo ready",
        )))


if __name__ == "__main__": unittest.main()
