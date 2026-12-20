"""Interactive text-first ANNE client."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from anne.core.cognitive_orchestrator import OrchestrationResult
from anne.core.decision_loop import DecisionLoop
from anne.core.trace import trace_from_runtime
from anne.memory.fractal_memory import FractalMemoryEngine
from anne.response_surface import ResponseComposer
from anne.text_client import MitosTextThinker

EXIT_WORDS = {"quit", "exit", "stop", "çık", "çıkış", "kapat", "dur"}
YES_WORDS = {"e", "evet", "yes", "y", "onaylıyorum", "onayla"}


class LocalTextThinker:
    def __init__(self) -> None:
        self.loop = DecisionLoop()
        self.composer = ResponseComposer()
        self.last_result: OrchestrationResult | None = None

    def think(self, text: str) -> str:
        self.last_result = self.loop.run_cognitive(text)
        return self.composer.compose(text, self.last_result)


def _trace_summary(result: OrchestrationResult) -> str:
    """Format the legacy CLI summary from the canonical CycleTrace payload."""
    output = result.state.output if result.state is not None else {}
    context = getattr(result.state, "context_map", {}) if result.state is not None else {}
    lineage = getattr(result, "lineage", ())
    trace = trace_from_runtime(
        cycle_id=lineage[-1] if lineage else "text_cli",
        status=result.status,
        stage_trace=result.stage_trace,
        stop_reason=result.stop_reason,
        retry_count=getattr(result, "retry_count", 0),
        lineage=lineage,
        output=output,
        context=context,
    )
    payload = trace.as_dict()
    verdict = payload["decision"].get(
        "verdict", "FAIL_FAST" if not result.fail_fast.passed else "UNKNOWN"
    )
    lines = [
        "[ANNE TRACE]",
        f"STATUS: {payload['status']}",
        f"VERDICT: {verdict}",
        f"FACTUAL_STATUS: {payload['decision'].get('factual_status', 'unverified')}",
        f"STAGE_TRACE: {' > '.join(payload['stage_trace']) or '-'}",
        f"TRACE_STOP_REASON: {payload['stop_reason'] or '-'}",
    ]
    notice = output.get("note")
    if isinstance(notice, str) and "SFT" in notice:
        lines.append(f"SFT: {notice}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    """Run a local text session with bounded MİTOS research routing."""
    parser = argparse.ArgumentParser(description="Run the local ANNE text client.")
    parser.add_argument(
        "--trace",
        action="store_true",
        help="print a concise cognitive trace after each local response",
    )
    args = parser.parse_args(argv)
    thinker = MitosTextThinker(LocalTextThinker(), memory=FractalMemoryEngine("anne_fhm.db"))
    print("ANNE AI — Yazılı Prototip")
    print("Basit sorular yerelde, güncel/araştırma soruları MİTOS ile web’de işlenir.")
    print("Çıkmak için 'çık' yazın.\n")
    while True:
        try:
            question = input("SEN > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nANNE > Görüşmek üzere.")
            return
        if not question:
            continue
        if question.casefold() in EXIT_WORDS:
            print("ANNE > Görüşmek üzere.")
            return
        try:
            response = thinker.respond(question)
            if response.confirmation_required:
                print(f"ANNE > {response.text}")
                approval = input("SEN (onay) > ").strip().casefold()
                if approval not in YES_WORDS:
                    print("ANNE > Web araştırması başlatılmadı.\n")
                    continue
                response = thinker.respond(question, research_approved=True)
            suffix = (
                f"\n[FHM {response.memory_tier or 'L3'} kaydı: {response.memory_record_id}]"
                if response.memory_record_id
                else ""
            )
            print(f"ANNE > {response.text}{suffix}\n")
            if args.trace and isinstance(thinker.local_thinker, LocalTextThinker):
                result = thinker.local_thinker.last_result
                if result is not None:
                    print(f"{_trace_summary(result)}\n")
        except Exception as exc:  # noqa: BLE001 - keep interactive client alive
            print(f"ANNE > İşlemi tamamlayamadım: {type(exc).__name__}: {exc}\n")


if __name__ == "__main__":
    main()
