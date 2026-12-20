from __future__ import annotations

import sys

from anne.learning.web_providers import (
    AgentReachProvider,
    CommandResearchProvider,
    PatchrightEnhancedProvider,
    ProviderLimits,
    ResearchProviderRegistry,
    default_external_registry,
)


def test_command_provider_fails_closed_without_configuration() -> None:
    provider = AgentReachProvider()
    assert provider.research("anything") == ()


def test_patchright_provider_fails_closed_without_configuration() -> None:
    provider = PatchrightEnhancedProvider()
    assert provider.research("anything") == ()


def test_command_provider_parses_bounded_jsonl() -> None:
    row = {
        "claim": "claim-a",
        "provenance": "https://example.com/a",
        "passage": "passage-a",
        "confidence": 0.8,
    }
    script = (
        "import json,sys; row = "
        + repr(row)
        + "; row['claim'] += ':' + sys.argv[1]; print(json.dumps(row))"
    )
    provider = CommandResearchProvider(
        name="fixture",
        command=[sys.executable, "-c", script],
        limits=ProviderLimits(max_items=1),
    )

    items = provider.research("question")

    assert len(items) == 1
    assert items[0].provenance == "https://example.com/a"
    assert items[0].confidence == 0.8
    assert items[0].claim == "claim-a:question"


def test_command_provider_caps_total_stdout_bytes() -> None:
    provider = CommandResearchProvider(
        name="fixture",
        command=[sys.executable, "-c", "import sys; sys.stdout.write('x' * 200000)"],
        limits=ProviderLimits(max_output_bytes=1024, timeout_seconds=3),
    )

    assert provider.research("question") == ()


def test_command_provider_rejects_overlong_query_before_execution() -> None:
    provider = CommandResearchProvider(
        name="fixture",
        command=[sys.executable, "-c", "raise SystemExit(99)"],
        limits=ProviderLimits(max_query_chars=4),
    )

    assert provider.research("query is too long") == ()


def test_command_provider_fails_closed_on_timeout() -> None:
    provider = CommandResearchProvider(
        name="fixture",
        command=[sys.executable, "-c", "import time; time.sleep(2)"],
        limits=ProviderLimits(timeout_seconds=0.1),
    )

    assert provider.research("question") == ()


def test_provider_limits_reject_invalid_command_bounds() -> None:
    import pytest

    with pytest.raises(ValueError, match="command query/output"):
        ProviderLimits(max_query_chars=0)
    with pytest.raises(ValueError, match="command query/output"):
        ProviderLimits(max_output_bytes=0)


def test_registry_deduplicates_across_providers() -> None:
    class Provider:
        name = "test"

        def research(self, query):
            from anne.learning.evidence import EvidenceItem

            return (
                EvidenceItem(
                    source="a",
                    claim="same",
                    kind="web",
                    provenance="https://example.com",
                    confidence=0.5,
                ),
                EvidenceItem(
                    source="b",
                    claim="different",
                    kind="web",
                    provenance="https://example.org",
                    confidence=0.5,
                ),
            )

    registry = ResearchProviderRegistry((Provider(), Provider()), max_total_items=3)
    items = registry.research("q")
    assert len(items) == 2


def test_registry_enforces_total_bound() -> None:
    class Provider:
        name = "test"

        def research(self, query):
            from anne.learning.evidence import EvidenceItem

            return tuple(
                EvidenceItem(
                    source="s",
                    claim=str(i),
                    kind="web",
                    provenance=f"https://example.com/{i}",
                    confidence=0.5,
                )
                for i in range(5)
            )

    registry = ResearchProviderRegistry((Provider(),), max_total_items=2)
    assert len(registry.research("q")) == 2


def test_web_researcher_consumes_external_registry() -> None:
    from anne.learning.web_research import WebResearcher
    from anne.learning.evidence import EvidenceItem

    class Registry:
        def __init__(self):
            self.queries = []

        def research(self, query):
            self.queries.append(query)
            return (
                EvidenceItem(
                    source="fixture",
                    claim="external observation",
                    kind="web_external",
                    provenance="https://example.com/fixture",
                    confidence=0.5,
                ),
            )

    registry = Registry()
    researcher = WebResearcher(external_registry=registry)
    researcher._query_variants = lambda query: ()
    results = researcher.research("external observation")

    assert registry.queries == ["external observation"]
    assert any(item.claim == "external observation" for item in results)


def test_external_command_workers_require_separate_trust_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("ANNE_AGENT_REACH_COMMAND", "agent-worker")
    monkeypatch.setenv("ANNE_PATCHRIGHT_COMMAND", "browser-worker")
    monkeypatch.delenv("ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", raising=False)

    registry = default_external_registry()

    assert registry.providers == ()


def test_external_command_workers_activate_only_after_trust_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("ANNE_AGENT_REACH_COMMAND", "agent-worker")
    monkeypatch.setenv("ANNE_PATCHRIGHT_COMMAND", "browser-worker")
    monkeypatch.setenv("ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", "1")

    registry = default_external_registry()

    assert [provider.name for provider in registry.providers] == [
        "agent-reach",
        "patchright-enhanced",
    ]


def test_agent_reach_direct_construction_requires_trust_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("ANNE_AGENT_REACH_COMMAND", "agent-worker")
    monkeypatch.delenv("ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", raising=False)

    provider = AgentReachProvider()

    assert provider.command == ()
    assert provider.research("anything") == ()


def test_patchright_direct_construction_requires_trust_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("ANNE_PATCHRIGHT_COMMAND", "browser-worker")
    monkeypatch.delenv("ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", raising=False)

    provider = PatchrightEnhancedProvider()

    assert provider.command == ()
    assert provider.research("anything") == ()


def test_command_provider_timeout_terminates_descendant_processes(tmp_path) -> None:
    import os
    import time

    import pytest

    if os.name == "nt":
        pytest.skip("POSIX process-group descendant check")

    pid_file = tmp_path / "child.pid"
    child = "import time; time.sleep(30)"
    script = (
        "import pathlib,subprocess,sys; "
        f"child=subprocess.Popen([sys.executable,'-c',{child!r}]); "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))"
    )
    provider = CommandResearchProvider(
        name="fixture",
        command=[sys.executable, "-c", script],
        limits=ProviderLimits(timeout_seconds=0.2),
    )

    assert provider.research("question") == ()
    child_pid = int(pid_file.read_text())

    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            break
        stat_path = f"/proc/{child_pid}/stat"
        if os.path.exists(stat_path):
            state = open(stat_path, encoding="utf-8").read().split()[2]
            if state == "Z":
                break
        time.sleep(0.05)
    else:
        raise AssertionError("timed-out worker left its child process running")


def test_command_provider_timeout_terminates_windows_descendants(tmp_path) -> None:
    import os
    import subprocess

    import pytest

    if os.name != "nt":
        pytest.skip("Windows process-tree termination check")

    pid_file = tmp_path / "child.pid"
    child = "import time; time.sleep(30)"
    script = (
        "import pathlib,subprocess,sys,time; "
        f"child=subprocess.Popen([sys.executable,'-c',{child!r}]); "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid)); "
        "time.sleep(30)"
    )
    provider = CommandResearchProvider(
        name="fixture",
        command=[sys.executable, "-c", script],
        limits=ProviderLimits(timeout_seconds=1.0),
    )

    assert provider.research("question") == ()
    child_pid = int(pid_file.read_text())
    task_list = subprocess.run(
        ["tasklist", "/FI", f"PID eq {child_pid}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert str(child_pid) not in task_list.stdout
