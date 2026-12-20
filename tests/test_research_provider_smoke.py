from __future__ import annotations

import json
import shlex
import sys

from anne.learning.web_providers import (
    AgentReachProvider,
    PatchrightEnhancedProvider,
    ProviderLimits,
    ScraplingProvider,
)
from anne.learning.web_research_transport import WebResearchTransport


def _worker_command(claim: str, confidence: float) -> str:
    row = {
        "claim": claim,
        "provenance": "https://example.com",
        "confidence": confidence,
    }
    script = "import json; print(json.dumps(" + repr(row) + "))"
    return shlex.join([sys.executable, "-c", script])


def test_agent_reach_probe_contract(monkeypatch) -> None:
    monkeypatch.setenv("ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", "1")
    monkeypatch.setenv("ANNE_AGENT_REACH_COMMAND", _worker_command("ok", 0.8))
    provider = AgentReachProvider(limits=ProviderLimits(max_items=1))

    items = provider.research("smoke")

    assert len(items) == 1
    assert items[0].provenance == "https://example.com"
    assert items[0].claim == "ok"


def test_patchright_probe_contract(monkeypatch) -> None:
    monkeypatch.setenv("ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", "1")
    monkeypatch.setenv("ANNE_PATCHRIGHT_COMMAND", _worker_command("ok", 0.7))
    provider = PatchrightEnhancedProvider(limits=ProviderLimits(max_items=1))

    items = provider.research("smoke")

    assert len(items) == 1
    assert items[0].claim == "ok"


def test_scrapling_probe_contract() -> None:
    provider = ScraplingProvider(
        transport=WebResearchTransport(
            fetcher=lambda _: "<html><body>bounded evidence</body></html>"
        )
    )
    items = provider.research("https://example.com")
    assert len(items) == 1
    assert items[0].provenance == "https://example.com"
