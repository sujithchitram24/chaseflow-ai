"""
Comprehensive verification tests for ChaseFlow AI using the official
Project 1 sample data.xlsx (42 items, 18 contacts, Settings tab).
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from chase_engine import evaluate_register
from email_drafter import generate_all_drafts
from excel_io import load_workbook_data
from reply_parser import parse_reply


SAMPLE = ROOT / "data" / "Project 1 sample data.xlsx"


class TestChaseFlowEngine(unittest.TestCase):
    def setUp(self):
        self.items, self.contacts, self.settings = load_workbook_data(str(SAMPLE))
        self.result = evaluate_register(self.items, self.contacts, self.settings)
        self.by_id = {it["item_id"]: it for it in self.result["items"]}
        self.by_person = {p["owed_by"]: p for p in self.result["people"]}

    def test_total_counts(self):
        self.assertEqual(len(self.items), 42)
        self.assertEqual(len(self.contacts), 18)
        self.assertEqual(self.result["settings"]["today"], "2026-12-29")
        self.assertEqual(self.result["settings"]["days_between_reminders"], 7)
        self.assertEqual(self.result["settings"]["reminders_before_escalation"], 2)

    def test_date_anomaly_flagged_not_guessed(self):
        oi32 = self.by_id["OI-032"]
        self.assertEqual(oi32["stage"], "Data Issue")
        self.assertFalse(oi32["actionable"])
        codes = {f["code"] for f in oi32["flags"]}
        self.assertIn("DATE_ANOMALY", codes)

    def test_missing_email_and_missing_due_date_flagged(self):
        oi19 = self.by_id["OI-019"]
        oi20 = self.by_id["OI-020"]
        self.assertFalse(oi19["actionable"])
        self.assertFalse(oi20["actionable"])
        self.assertEqual(oi20["stage"], "No due date")
        self.assertIn("MISSING_EMAIL", {f["code"] for f in oi19["flags"]})
        self.assertIn("MISSING_EMAIL", {f["code"] for f in oi20["flags"]})
        self.assertIn("MISSING_DUE_DATE", {f["code"] for f in oi20["flags"]})

    def test_missing_escalation_contact_flagged(self):
        for iid in ("OI-011", "OI-029"):
            it = self.by_id[iid]
            self.assertEqual(it["stage"], "Escalate")
            self.assertIn("MISSING_ESCALATION", {f["code"] for f in it["flags"]})

    def test_mixed_stages_consolidated_highest_stage(self):
        avery = self.by_person["Avery Stone"]
        self.assertTrue(avery["mixed_stages"])
        self.assertEqual(avery["highest_stage"], "Escalate")
        self.assertEqual(len(avery["actionable_items"]), 4)
        self.assertEqual(avery["escalation_contact"], "Renee Okafor")

    def test_wait_cooldown_7_vs_10_days(self):
        # At 7 days, Tomas OI-005 (last reminder Dec 21 = 8d ago) is Escalate
        self.assertEqual(self.by_id["OI-005"]["stage"], "Escalate")
        # At 7 days, Tomas OI-006 (last reminder Dec 27 = 2d ago) is Wait
        self.assertEqual(self.by_id["OI-006"]["stage"], "Wait")

        # Live finalist tweak: change Days between reminders from 7 to 10!
        new_settings = dict(self.settings, days_between_reminders=10)
        res10 = evaluate_register(self.items, self.contacts, new_settings)
        by_id_10 = {it["item_id"]: it for it in res10["items"]}
        self.assertEqual(by_id_10["OI-005"]["stage"], "Wait")  # 8d < 10d now!

    def test_due_today_and_heads_up(self):
        self.assertEqual(self.by_id["OI-008"]["stage"], "Due today")
        self.assertFalse(self.by_id["OI-008"]["is_overdue"])
        self.assertEqual(self.by_id["OI-030"]["stage"], "Heads-up")
        self.assertEqual(self.by_id["OI-038"]["stage"], "Heads-up")
        self.assertEqual(self.by_id["OI-014"]["stage"], "Heads-up")

    def test_drafts_grounded_and_internal_tone(self):
        drafts = generate_all_drafts(self.result, use_llm_if_configured=False)
        self.assertTrue(len(drafts) >= 8)
        for d in drafts:
            # Every draft except missing-escalation warnings should pass 100% of factual checks
            for c in d["verification"]["checks"]:
                if c["name"] != "Escalation contact CC check":
                    self.assertTrue(c["passed"], f"Failed check for {d['owed_by']}: {c}")
        sam = next(d for d in drafts if d["owed_by"] == "Sam Whitlock")
        self.assertIn("Internal", sam["tone_label"])

    def test_reply_parser(self):
        res = parse_reply(
            "Hi Dana, attached is the revised grading plan OI-002. Thanks!",
            self.result["items"],
            "2026-12-29",
        )
        self.assertEqual(res["intent"], "Mark Received")
        self.assertEqual(res["matched_items"][0]["item_id"], "OI-002")

        res_eta = parse_reply(
            "Lab results are delayed for OI-005, we will have the addendum by January 5, 2027.",
            self.result["items"],
            "2026-12-29",
        )
        self.assertEqual(res_eta["intent"], "Update ETA / Note")
        self.assertEqual(res_eta["promised_date"], "2027-01-05")


if __name__ == "__main__":
    unittest.main(verbosity=2)
