"""Research profiles: file format, selection and delivery to each role."""

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "lumos" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import profiles  # noqa: E402
import session  # noqa: E402
import validate  # noqa: E402
from support import FIXTURES, SandboxSession  # noqa: E402

PROFILE = """---
name: purchases
description: Compare products against a buyer's needs.
---

## Planning

Ask for the budget.

## Evidence rules

Prices need a date.

### Reviews

Affiliate lists cannot support a claim alone.

## Report

Name a pick.
"""


class ProfileSession(SandboxSession):
    """Run session.py in-process against a temporary profile directory."""

    def setUp(self):
        super().setUp()
        folder = Path(self.tmp.name) / "profiles"
        folder.mkdir()
        self.folder = folder
        self.add("purchases", PROFILE)
        self.add("travel", PROFILE.replace("name: purchases", "name: travel"))
        patcher = patch.object(profiles, "DIR", folder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, name, text):
        (self.folder / f"{name}.md").write_text(text, encoding="utf-8")

    def call(self, *args):
        """Return (error, stdout); error is None on success."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                session.main([str(a) for a in args])
            except SystemExit as exc:
                return str(exc.code), out.getvalue()
        return None, out.getvalue()

    def init(self, *extra):
        return self.call("init", "--question", "Which NAS?", "--env", "sandbox",
                         "--fixtures", FIXTURES, "--root", self.repo, *extra)

    def plan(self, path=None):
        return json.loads(((path or self.session) / "plan.json").read_text(encoding="utf-8"))

    def update(self, data, path=None):
        return self.call("plan", path or self.session, self.write("update.json", data))


class FormatTests(ProfileSession):
    def test_sections_keep_their_subheadings(self):
        loaded = profiles.load("purchases")
        self.assertEqual(loaded["Planning"], "Ask for the budget.")
        self.assertIn("Affiliate lists", loaded["Evidence rules"])
        self.assertEqual(loaded["Report"], "Name a pick.")

    def test_missing_or_empty_section_is_named(self):
        for label, text in {
            "missing": PROFILE.replace("## Evidence rules", "### Evidence rules"),
            "empty": PROFILE.replace("Name a pick.", ""),
        }.items():
            with self.subTest(label):
                self.add("broken", text.replace("name: purchases", "name: broken"))
                with self.assertRaisesRegex(ValueError, "broken.*(Evidence rules|Report)"):
                    profiles.load("broken")

    def test_description_is_required(self):
        self.add("broken", PROFILE.split("---\n\n", 1)[1])
        with self.assertRaisesRegex(ValueError, "broken.*description"):
            profiles.load("broken")

    def test_name_cannot_leave_the_profile_folder(self):
        (self.folder.parent / "outside.md").write_text(PROFILE, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unknown profile"):
            profiles.load("../outside")


class BuiltInTests(unittest.TestCase):
    def test_every_built_in_profile_loads_under_its_own_name(self):
        expected = {
            "decision-review", "engineering", "learning", "parenting",
            "purchases", "travel", "trends",
        }
        self.assertLessEqual(expected, set(profiles.names()))
        for name in profiles.names():
            with self.subTest(name):
                profiles.load(name)
                text = (profiles.DIR / f"{name}.md").read_text(encoding="utf-8")
                self.assertIn(f"\nname: {name}\n", text)


class SelectionTests(ProfileSession):
    def test_lists_names_and_descriptions(self):
        error, out = self.call("profiles")
        self.assertIsNone(error)
        self.assertIn("purchases: Compare products against a buyer's needs.", out)

    def test_listing_without_profiles_says_so(self):
        with patch.object(profiles, "DIR", self.folder / "none"):
            self.assertEqual(self.call("profiles"), (None, "no profiles available\n"))

    def test_flag_is_saved(self):
        error, out = self.init("--profile", "purchases")
        self.assertIsNone(error)
        self.assertEqual(self.plan(Path(out.strip()))["profile"], "purchases")

    def test_unknown_flag_fails_before_creating_a_session(self):
        before = list(self.session.parent.iterdir())
        error, _ = self.init("--profile", "cars")
        self.assertIn("unknown profile 'cars'; available: purchases, travel", error)
        self.assertEqual(list(self.session.parent.iterdir()), before)

    def test_planner_choice_is_saved(self):
        self.assertIsNone(self.plan()["profile"])
        self.assertIsNone(self.update({"profile": "purchases"})[0])
        self.assertEqual(self.plan()["profile"], "purchases")

    def test_unknown_planner_choice_changes_nothing(self):
        before = self.plan()
        self.assertIn("unknown profile", self.update({"profile": "cars"})[0])
        self.assertEqual(self.plan(), before)

    def test_planner_cannot_replace_a_saved_profile(self):
        path = Path(self.init("--profile", "purchases")[1].strip())
        for other in ("travel", None):
            with self.subTest(other):
                self.assertIn("already uses profile 'purchases'", self.update({"profile": other}, path)[0])
        self.assertIsNone(self.update({"profile": "purchases"}, path)[0])
        self.assertEqual(self.plan(path)["profile"], "purchases")


class DeliveryTests(ProfileSession):
    def packet(self):
        output = {"agent": "code", "task": "nas", "fetches": 1, "records": [], "gaps": []}
        error, _ = self.call("merge", self.session, self.write("r1.json", output), "--round", 1)
        self.assertIsNone(error)
        error, out = self.call("packet", self.session, "--round", 1)
        self.assertIsNone(error)
        return json.loads(Path(out.strip()).read_text(encoding="utf-8"))

    def test_reviewer_gets_only_the_evidence_rules(self):
        self.update({"profile": "purchases"})
        packet = self.packet()
        self.assertEqual(packet["evidence_rules"], profiles.load("purchases")["Evidence rules"])
        self.assertNotIn("Name a pick.", json.dumps(packet))

    def test_reviewer_gets_no_rules_without_a_profile(self):
        self.assertIsNone(self.packet()["evidence_rules"])


class SavedPlanTests(unittest.TestCase):
    PLAN = {"question": "Q?", "environment": "personal", "budget": {"workers": 4, "rounds": 3, "fetches": 40}}

    def test_old_plans_and_retired_profiles_stay_valid(self):
        for plan in (self.PLAN, {**self.PLAN, "profile": None}, {**self.PLAN, "profile": "retired"}):
            with self.subTest(plan.get("profile", "absent")):
                self.assertEqual(validate.validate_plan(plan), [])

    def test_malformed_profile_is_an_error(self):
        for bad in ("", "../x", 3, ["purchases"]):
            with self.subTest(bad):
                self.assertNotEqual(validate.validate_plan({**self.PLAN, "profile": bad}), [])


if __name__ == "__main__":
    unittest.main()
