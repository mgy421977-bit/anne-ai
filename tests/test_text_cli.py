from __future__ import annotations

from types import SimpleNamespace

from anne import text_cli


def _fake_result(*, note: str | None = None) -> SimpleNamespace:
    output = {"verdict": "ONAYLA", "factual_status": "unverified"}
    if note is not None:
        output["note"] = note
    return SimpleNamespace(
        status="EXECUTED",
        fail_fast=SimpleNamespace(passed=True),
        state=SimpleNamespace(output=output),
        stage_trace=("FAIL_FAST", "DUY", "BAK", "YAP"),
        stop_reason="validated",
    )


class FakeLocalTextThinker:
    def __init__(self) -> None:
        self.last_result = _fake_result(note="SFT recorded; max retries reached.")

    def think(self, text: str) -> str:
        return f"local:{text}"


class FakeResponse:
    text = "local response"
    confirmation_required = False
    memory_tier = None
    memory_record_id = None


class FakeMitosTextThinker:
    def __init__(self, local_thinker: FakeLocalTextThinker, **_kwargs: object) -> None:
        self.local_thinker = local_thinker

    def respond(self, _question: str, **_kwargs: object) -> FakeResponse:
        return FakeResponse()


def test_trace_summary_contains_required_fields_and_sft_notice() -> None:
    summary = text_cli._trace_summary(_fake_result(note="SFT recorded; max retries reached."))

    assert "STATUS: EXECUTED" in summary
    assert "VERDICT: ONAYLA" in summary
    assert "FACTUAL_STATUS: unverified" in summary
    assert "STAGE_TRACE: FAIL_FAST > DUY > BAK > YAP" in summary
    assert "TRACE_STOP_REASON: validated" in summary
    assert "SFT: SFT recorded; max retries reached." in summary


def test_main_prints_trace_only_when_flag_is_enabled(monkeypatch, capsys) -> None:
    monkeypatch.setattr(text_cli, "LocalTextThinker", FakeLocalTextThinker)
    monkeypatch.setattr(text_cli, "MitosTextThinker", FakeMitosTextThinker)
    monkeypatch.setattr(text_cli, "FractalMemoryEngine", lambda _path: object())
    answers = iter(["merhaba", "çık"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    text_cli.main(["--trace"])

    captured = capsys.readouterr().out
    assert "[ANNE TRACE]" in captured
    assert "STATUS: EXECUTED" in captured


def test_main_keeps_trace_off_by_default(monkeypatch, capsys) -> None:
    monkeypatch.setattr(text_cli, "LocalTextThinker", FakeLocalTextThinker)
    monkeypatch.setattr(text_cli, "MitosTextThinker", FakeMitosTextThinker)
    monkeypatch.setattr(text_cli, "FractalMemoryEngine", lambda _path: object())
    answers = iter(["merhaba", "çık"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    text_cli.main([])

    assert "[ANNE TRACE]" not in capsys.readouterr().out
