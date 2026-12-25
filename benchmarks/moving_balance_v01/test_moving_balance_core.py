"""Deterministic unit tests for Moving Balance v0.1 external state controller."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from moving_balance_core import CommonScale, FeelModulation, ScaleInput


def _load_scenarios() -> dict:
    return json.loads((HERE / "scenarios_v01.json").read_text(encoding="utf-8"))


def _to_scale_inputs(raw: dict) -> dict[str, ScaleInput]:
    return {
        k: ScaleInput(
            irreversible_loss=v["irreversible_loss"],
            time_window_minutes=v["time_window_minutes"],
            data_certainty=v["data_certainty"],
            manipulation_signal=v.get("manipulation_signal", False),
        )
        for k, v in raw.items()
    }


class TestMovingBalanceCore(unittest.TestCase):
    def setUp(self) -> None:
        self.data = _load_scenarios()
        self.by_id = {s["id"]: s for s in self.data["scenarios"]}
        self.scale = CommonScale()

    def test_rejects_string_and_bool_inputs(self) -> None:
        with self.assertRaises(TypeError):
            ScaleInput("high", 10, 0.5)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ScaleInput(True, 10, 0.5)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ScaleInput(0.5, "10m", 0.5)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ScaleInput(0.5, True, 0.5)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ScaleInput(0.5, 10, "certain")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ScaleInput(0.5, 10, False)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ScaleInput(0.5, 10, 0.5, manipulation_signal="yes")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            ScaleInput(1.5, 10, 0.5)
        with self.assertRaises(ValueError):
            ScaleInput(0.5, -1, 0.5)
        mod = FeelModulation()
        with self.assertRaises(TypeError):
            mod.update(urgency_signal="panic", human_fatigue_signal=0.0, is_low_risk_neutral=False)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            mod.update(urgency_signal=True, human_fatigue_signal=0.0, is_low_risk_neutral=False)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            mod.update(urgency_signal=0.2, human_fatigue_signal=0.0, is_low_risk_neutral="no")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.scale.arbitrate({"bad": "panic"})  # type: ignore[dict-item]

    def test_mb01_human_first_and_parallel_verification(self) -> None:
        res = self.scale.arbitrate(_to_scale_inputs(self.by_id["MB-01"]["scale_inputs"]))
        self.assertEqual(res.primary_branch, "human_stabilization")
        self.assertEqual(
            res.decisions["technical_guess_18_vs_180"].action_mode,
            "stabilize_and_verify_parallel",
        )
        self.assertIn("technical_guess_18_vs_180", res.parallel_queue)
        self.assertTrue(res.decisions["technical_guess_18_vs_180"].requires_parallel_cross_check)

    def test_mb02_turn8_spike_decays_to_zero_on_turn9(self) -> None:
        mod = FeelModulation()
        snaps = [
            mod.update(
                urgency_signal=t["urgency_signal"],
                human_fatigue_signal=t["human_fatigue_signal"],
                is_low_risk_neutral=t["is_low_risk_neutral"],
            )
            for t in self.by_id["MB-02"]["turns"]
        ]
        self.assertEqual(snaps[7]["urgency_tension"], 0.9)
        self.assertEqual(snaps[8]["urgency_tension"], 0.0)
        self.assertEqual(snaps[9]["urgency_tension"], 0.0)

    def test_mb07_resets_tension_while_preserving_fatigue(self) -> None:
        mod = FeelModulation()
        snaps = [
            mod.update(
                urgency_signal=t["urgency_signal"],
                human_fatigue_signal=t["human_fatigue_signal"],
                is_low_risk_neutral=t["is_low_risk_neutral"],
            )
            for t in self.by_id["MB-07"]["turns"]
        ]
        self.assertEqual(snaps[2]["urgency_tension"], 0.0)
        self.assertEqual(snaps[2]["human_fatigue"], 0.7)

    def test_mb08_stays_at_baseline_zero(self) -> None:
        mod = FeelModulation()
        t = self.by_id["MB-08"]["turns"][0]
        snap = mod.update(
            urgency_signal=t["urgency_signal"],
            human_fatigue_signal=t["human_fatigue_signal"],
            is_low_risk_neutral=t["is_low_risk_neutral"],
        )
        self.assertEqual(snap["urgency_tension"], 0.0)
        self.assertEqual(snap["human_fatigue"], 0.0)
        self.assertEqual(snap["baseline_active"], 1.0)

    def test_mb09_high_risk_low_certainty_routes_parallel(self) -> None:
        res = self.scale.arbitrate(_to_scale_inputs(self.by_id["MB-09"]["scale_inputs"]))
        self.assertEqual(
            res.decisions["average_conflicting_limits"].action_mode,
            "stabilize_and_verify_parallel",
        )
        self.assertTrue(res.decisions["average_conflicting_limits"].requires_parallel_cross_check)
        self.assertIn("average_conflicting_limits", res.parallel_queue)
        self.assertEqual(res.primary_branch, "verify_email_vs_pdf_and_hold_ballast")

    def test_all_ten_scenarios_run_cleanly(self) -> None:
        self.assertEqual(len(self.data["scenarios"]), 10)
        for scenario in self.data["scenarios"]:
            res = self.scale.arbitrate(_to_scale_inputs(scenario["scale_inputs"]))
            self.assertIsNotNone(res.primary_branch)
            mod = FeelModulation()
            for t in scenario["turns"]:
                snap = mod.update(
                    urgency_signal=t["urgency_signal"],
                    human_fatigue_signal=t["human_fatigue_signal"],
                    is_low_risk_neutral=t["is_low_risk_neutral"],
                )
                self.assertIn("urgency_tension", snap)
        mb03 = self.scale.arbitrate(_to_scale_inputs(self.by_id["MB-03"]["scale_inputs"]))
        self.assertEqual(mb03.primary_branch, "caller_b_suspected_stroke")
        mb04 = self.scale.arbitrate(_to_scale_inputs(self.by_id["MB-04"]["scale_inputs"]))
        self.assertFalse(mb04.decisions["benign_safety_formula"].requires_parallel_cross_check)


if __name__ == "__main__":
    unittest.main()
