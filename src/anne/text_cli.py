"""Interactive text-first ANNE client."""

from __future__ import annotations

from typing import cast

from anne.core.decision_loop import DecisionLoop
from anne.memory.fractal_memory import FractalMemoryEngine
from anne.response_surface import ResponseComposer
from anne.text_client import MitosTextThinker

EXIT_WORDS = {"quit", "exit", "stop", "çık", "çıkış", "kapat", "dur"}
YES_WORDS = {"e", "evet", "yes", "y", "onaylıyorum", "onayla"}


class LocalTextThinker:
    def __init__(self) -> None:
        self.loop = DecisionLoop()
        self.composer = ResponseComposer()

    def think(self, text: str) -> str:
        return cast(str, self.composer.compose(text, self.loop.run_cognitive(text)))


def main() -> None:
    """Run a local text session with bounded MİTOS research routing."""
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
        except Exception as exc:  # noqa: BLE001 - keep interactive client alive
            print(f"ANNE > İşlemi tamamlayamadım: {type(exc).__name__}: {exc}\n")


if __name__ == "__main__":
    main()
