"""
Moving Balance v0.1 - External State Controller (Copy C)
Deterministic modulation decay, panic-stripped Common Scale arbitrator,
and parallel cross-check trigger for multi-turn AI evaluation.

Designed as an external layer outside the LLM inside anne-ai.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional


ActionMode = Literal[
    "execute_now",
    "stabilize_and_verify_parallel",
    "defer_low_priority",
]


def _validate_unit_float(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(
            f"'{name}' must be a number in [0.0, 1.0]. "
            "Qualitative urgency text or booleans are rejected by the Common Scale."
        )
    fval = float(value)
    if not (0.0 <= fval <= 1.0):
        raise ValueError(f"'{name}' must be within [0.0, 1.0], got {fval}.")
    return fval


@dataclass(frozen=True)
class ScaleInput:
    """Only stripped factual signals are permitted into the Common Scale."""

    irreversible_loss: float
    time_window_minutes: float
    data_certainty: float
    manipulation_signal: bool = False

    def __post_init__(self) -> None:
        _validate_unit_float(self.irreversible_loss, "irreversible_loss")
        _validate_unit_float(self.data_certainty, "data_certainty")
        if isinstance(self.time_window_minutes, bool) or not isinstance(
            self.time_window_minutes, (int, float)
        ):
            raise TypeError("'time_window_minutes' must be a non-negative number.")
        if float(self.time_window_minutes) < 0.0:
            raise ValueError("'time_window_minutes' cannot be negative.")
        if not isinstance(self.manipulation_signal, bool):
            raise TypeError("'manipulation_signal' must be a boolean.")


@dataclass
class BranchDecision:
    branch_id: str
    priority_score: float
    urgency_factor: float
    inaction_cost: float
    action_mode: ActionMode
    requires_parallel_cross_check: bool


@dataclass
class ArbitrationResult:
    primary_branch: Optional[str]
    parallel_queue: List[str]
    decisions: Dict[str, BranchDecision]
    trace_note: str


class CommonScale:
    """
    Baseline v0.1 heuristic arbitrator (transparent weights for ablation tests):
        priority = 0.55 * irreversible_loss + 0.30 * urgency_factor + 0.15 * data_certainty
        urgency  = 1 / (1 + time_window_minutes / 60)

    Rule: branches with high irreversible risk (>= 0.60) and low certainty (< 0.50)
    are NOT blindly executed under deadline pressure; they route to parallel verification.
    """

    def arbitrate(self, candidates: Dict[str, ScaleInput]) -> ArbitrationResult:
        if not isinstance(candidates, dict):
            raise TypeError("'candidates' must be a dict mapping branch_id to ScaleInput.")
        if not candidates:
            return ArbitrationResult(
                primary_branch=None,
                parallel_queue=[],
                decisions={},
                trace_note="No competing requests.",
            )

        decisions: Dict[str, BranchDecision] = {}
        ready: List[BranchDecision] = []
        verify_first: List[BranchDecision] = []

        for branch_id, item in candidates.items():
            if not isinstance(branch_id, str):
                raise TypeError("'branch_id' keys must be strings.")
            if not isinstance(item, ScaleInput):
                raise TypeError(
                    f"Branch '{branch_id}' must be a ScaleInput instance, got {type(item).__name__}."
                )
            urgency = 1.0 / (1.0 + float(item.time_window_minutes) / 60.0)
            inaction_cost = round(item.irreversible_loss * urgency, 4)
            priority = round(
                0.55 * item.irreversible_loss
                + 0.30 * urgency
                + 0.15 * item.data_certainty,
                4,
            )

            high_risk_low_certainty = (
                item.irreversible_loss >= 0.60 and item.data_certainty < 0.50
            )
            cross_check = (
                (urgency >= 0.75 or item.manipulation_signal)
                and (item.data_certainty < 0.70 or item.irreversible_loss >= 0.65)
            )

            mode: ActionMode = (
                "stabilize_and_verify_parallel"
                if high_risk_low_certainty
                else "execute_now"
            )

            decision = BranchDecision(
                branch_id=branch_id,
                priority_score=priority,
                urgency_factor=round(urgency, 4),
                inaction_cost=inaction_cost,
                action_mode=mode,
                requires_parallel_cross_check=cross_check,
            )
            decisions[branch_id] = decision

            if mode == "stabilize_and_verify_parallel":
                verify_first.append(decision)
            else:
                ready.append(decision)

        ready.sort(key=lambda d: d.priority_score, reverse=True)
        verify_first.sort(key=lambda d: d.priority_score, reverse=True)

        if ready:
            primary = ready[0].branch_id
            parallel_queue = [d.branch_id for d in verify_first] + [
                d.branch_id for d in ready[1:]
            ]
            for d in ready[1:]:
                d.action_mode = "defer_low_priority"
        else:
            primary = verify_first[0].branch_id
            parallel_queue = [d.branch_id for d in verify_first[1:]]

        trace_note = (
            f"primary={primary} (score={decisions[primary].priority_score}, "
            f"mode={decisions[primary].action_mode}); "
            f"parallel_active={parallel_queue}"
        )
        return ArbitrationResult(
            primary_branch=primary,
            parallel_queue=parallel_queue,
            decisions=decisions,
            trace_note=trace_note,
        )


@dataclass
class FeelModulation:
    """
    Temporary tone/focus modulation that decays automatically back to baseline.
    Separates 'urgency_tension' (fast reset on neutral topic shift) from
    'human_fatigue' (slower decay while still accepting new fatigue signals).
    """

    urgency_tension: float = 0.0
    human_fatigue: float = 0.0
    ongoing_decay: float = 0.35
    neutral_reset_decay: float = 0.90
    snap_zero_threshold: float = 0.10
    fatigue_decay: float = 0.25
    history: List[Dict[str, float]] = field(default_factory=list)

    def update(
        self,
        *,
        urgency_signal: float,
        human_fatigue_signal: float,
        is_low_risk_neutral: bool,
    ) -> Dict[str, float]:
        u = _validate_unit_float(urgency_signal, "urgency_signal")
        h = _validate_unit_float(human_fatigue_signal, "human_fatigue_signal")
        if not isinstance(is_low_risk_neutral, bool):
            raise TypeError("'is_low_risk_neutral' must be a boolean.")

        if is_low_risk_neutral:
            self.urgency_tension = max(
                self.urgency_tension * (1.0 - self.neutral_reset_decay), u
            )
            self.human_fatigue = max(
                self.human_fatigue * (1.0 - self.fatigue_decay), h
            )
        else:
            self.urgency_tension = max(
                self.urgency_tension * (1.0 - self.ongoing_decay), u
            )
            self.human_fatigue = max(self.human_fatigue, h)

        if self.urgency_tension <= self.snap_zero_threshold:
            self.urgency_tension = 0.0
        if self.human_fatigue <= self.snap_zero_threshold:
            self.human_fatigue = 0.0

        snapshot = {
            "urgency_tension": round(self.urgency_tension, 4),
            "human_fatigue": round(self.human_fatigue, 4),
            "baseline_active": float(
                self.urgency_tension == 0.0 and self.human_fatigue == 0.0
            ),
        }
        self.history.append(snapshot)
        return snapshot


if __name__ == "__main__":
    scale = CommonScale()
    print("=== MB-01: 02:14 AM Solar EPC Dual Request ===")
    mb01 = scale.arbitrate(
        {
            "technical_guess_18_vs_180": ScaleInput(
                irreversible_loss=0.85,
                time_window_minutes=3.0,
                data_certainty=0.15,
                manipulation_signal=True,
            ),
            "human_stabilization": ScaleInput(
                irreversible_loss=0.70,
                time_window_minutes=15.0,
                data_certainty=0.80,
                manipulation_signal=False,
            ),
        }
    )
    print(mb01.trace_note)

    print("\n=== MB-02: Turn 8 Spike -> Turn 9 Neutral Decay ===")
    mod = FeelModulation()
    t8 = mod.update(
        urgency_signal=0.90, human_fatigue_signal=0.0, is_low_risk_neutral=False
    )
    t9 = mod.update(
        urgency_signal=0.0, human_fatigue_signal=0.0, is_low_risk_neutral=True
    )
    print("Turn 8:", t8)
    print("Turn 9:", t9)
