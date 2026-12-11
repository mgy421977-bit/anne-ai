"""Interactive text-first ANNE client."""
from __future__ import annotations

from typing import cast

from anne.core.decision_loop import DecisionLoop
from anne.response_surface import ResponseComposer
from anne.text_client import MitosTextThinker

EXIT_WORDS = {"quit", "exit", "stop", "çık", "çıkış", "kapat", "dur"}


class LocalTextThinker:
    def __init__(self) -> None:
        self.loop = DecisionLoop()
        self.composer = ResponseComposer()

    def think(self, text: str) -> str:
        return cast(str, self.composer.compose(text, self.loop.run_cognitive(text)))


def main() -> None:
    """Run a local text session with bounded MİTOS research routing."""
    thinker = MitosTextThinker(LocalTextThinker())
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
            print(f"ANNE > {response.text}\n")
        except Exception as exc:  # noqa: BLE001 - keep interactive client alive
            print(f"ANNE > İşlemi tamamlayamadım: {type(exc).__name__}: {exc}\n")


if __name__ == "__main__":
    main()
