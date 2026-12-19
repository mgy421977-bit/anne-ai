"""Bounded external research providers for ANNE.

The providers in this module are retrieval adapters only. They produce
non-authoritative EvidenceItem records and never verify claims, grant
authority, or execute user actions.

External tools are optional:
- Agent Reach is treated as a trusted external process and requires both an
  explicit command and ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH=1.
- URL-shaped page retrieval is routed through ANNE's hardened HTTP transport.
- Patchright Enhanced is a trusted external browser process and requires both
  an explicit command and ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH=1.

All adapters fail closed and enforce bounded output.
"""
from __future__ import annotations

import contextlib
import json
import os
import queue
import re
import shlex
import signal
import subprocess
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urlparse

from anne.learning.evidence import EvidenceItem
from anne.learning.web_research_transport import WebResearchTransport


class ExternalResearchProvider(Protocol):
    """Retrieval-only provider contract."""

    name: str

    def research(self, query: str) -> Sequence[EvidenceItem]:
        ...


@dataclass(frozen=True)
class ProviderLimits:
    """Hard bounds applied before data enters ANNE's evidence layer."""

    max_items: int = 8
    max_claim_chars: int = 2200
    max_passage_chars: int = 1200
    timeout_seconds: float = 20.0
    max_query_chars: int = 4000
    max_output_bytes: int = 256 * 1024

    def __post_init__(self) -> None:
        if self.max_items < 1:
            raise ValueError("max_items must be positive")
        if self.max_claim_chars < 1 or self.max_passage_chars < 1:
            raise ValueError("text limits must be positive")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.max_query_chars < 1 or self.max_output_bytes < 1:
            raise ValueError("command query/output limits must be positive")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _evidence(
    *,
    provider: str,
    source: str,
    claim: str,
    provenance: str,
    passage: str = "",
    confidence: float = 0.50,
    kind: str = "web_external",
    retrieved_at: str | None = None,
) -> EvidenceItem:
    return EvidenceItem(
        source=source,
        claim=claim[:2200],
        kind=kind,
        provenance=provenance,
        confidence=max(0.0, min(1.0, confidence)),
        passage=passage[:1200],
        retrieved_at=retrieved_at or _now(),
    )


def _terminate_process_tree(process: subprocess.Popen[bytes]) -> None:
    """Terminate the worker process group, including inherited-pipe descendants."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=False,
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        with contextlib.suppress(OSError):
            process.kill()
    with contextlib.suppress(subprocess.SubprocessError):
        process.wait(timeout=1)


class CommandResearchProvider:
    """Safe adapter for an externally installed research CLI.

    The command must return JSON Lines. Each line may contain:
    {"claim": "...", "provenance": "...", "passage": "...",
     "source": "...", "confidence": 0.7}

    No shell is used. The command prefix is supplied as an argv sequence or
    through an environment variable containing a shell-like argv string.
    """

    def __init__(
        self,
        *,
        name: str,
        command: Sequence[str] | None = None,
        env_var: str | None = None,
        limits: ProviderLimits | None = None,
        require_trust_opt_in: bool = False,
    ) -> None:
        self.name = name
        self.limits = limits or ProviderLimits()
        trust_opted_in = os.environ.get(
            "ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", ""
        ).lower() in {"1", "true", "yes"}
        if command:
            self.command = tuple(command)
        elif (
            env_var
            and os.environ.get(env_var)
            and (not require_trust_opt_in or trust_opted_in)
        ):
            self.command = tuple(shlex.split(os.environ[env_var]))
        else:
            self.command = ()

    def research(self, query: str) -> Sequence[EvidenceItem]:
        if not query.strip() or not self.command:
            return ()
        if len(query) > self.limits.max_query_chars:
            return ()

        output_queue: queue.Queue[bytes | None] = queue.Queue(maxsize=4)
        stop_reader = threading.Event()
        process: subprocess.Popen[bytes] | None = None

        try:
            process = subprocess.Popen(
                [*self.command, query],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                shell=False,
                close_fds=True,
                bufsize=-1,
                start_new_session=os.name != "nt",
                creationflags=(
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    if os.name == "nt"
                    else 0
                ),
            )
            if process.stdout is None:
                process.kill()
                process.wait(timeout=1)
                return ()
            worker = process
            worker_stdout = worker.stdout
            if worker_stdout is None:
                worker.kill()
                worker.wait(timeout=1)
                return ()

            def drain_stdout() -> None:
                try:
                    while not stop_reader.is_set():
                        chunk = os.read(worker_stdout.fileno(), 64 * 1024)
                        if not chunk:
                            break
                        while not stop_reader.is_set():
                            try:
                                output_queue.put(chunk, timeout=0.05)
                                break
                            except queue.Full:
                                continue
                finally:
                    while not stop_reader.is_set():
                        try:
                            output_queue.put(None, timeout=0.05)
                            break
                        except queue.Full:
                            continue

            reader = threading.Thread(
                target=drain_stdout,
                name=f"anne-{self.name}-stdout",
                daemon=True,
            )
            reader.start()
            deadline = time.monotonic() + self.limits.timeout_seconds
            chunks: list[bytes] = []
            total_bytes = 0
            finished = False

            while not finished:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(self.command, self.limits.timeout_seconds)
                try:
                    chunk = output_queue.get(timeout=min(0.05, remaining))
                except queue.Empty:
                    continue
                if chunk is None:
                    finished = True
                    continue
                total_bytes += len(chunk)
                if total_bytes > self.limits.max_output_bytes:
                    _terminate_process_tree(process)
                    return ()
                chunks.append(chunk)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(self.command, self.limits.timeout_seconds)
            return_code = process.wait(timeout=remaining)
            if return_code != 0:
                return ()
            stdout = b"".join(chunks).decode("utf-8", errors="replace")
        except (OSError, subprocess.SubprocessError, queue.Full):
            if process is not None:
                _terminate_process_tree(process)
            return ()
        finally:
            stop_reader.set()
            if process is not None and process.stdout is not None:
                process.stdout.close()

        items: list[EvidenceItem] = []
        for line in stdout.splitlines()[: self.limits.max_items]:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            claim = str(row.get("claim", "")).strip()
            provenance = str(row.get("provenance", "")).strip()
            if not claim or not provenance:
                continue
            source = str(row.get("source") or self.name).strip()
            passage = str(row.get("passage", "")).strip()
            try:
                confidence = float(row.get("confidence", 0.50))
            except (TypeError, ValueError):
                confidence = 0.50
            items.append(
                _evidence(
                    provider=self.name,
                    source=source,
                    claim=claim[: self.limits.max_claim_chars],
                    provenance=provenance,
                    passage=passage[: self.limits.max_passage_chars],
                    confidence=confidence,
                )
            )
        return tuple(items)


class AgentReachProvider(CommandResearchProvider):
    """Adapter for an explicitly configured Agent-Reach research command.

    Agent-Reach is a router/installer rather than ANNE's evidence authority.
    Configure ANNE_AGENT_REACH_COMMAND to point at a local wrapper that emits
    the JSONL contract above, and explicitly set
    ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH=1. The worker is a trusted local
    process: ANNE bounds its runtime and stdout, but cannot enforce its network
    egress policy or sandbox its descendants.
    """

    def __init__(self, *, limits: ProviderLimits | None = None) -> None:
        super().__init__(
            name="agent-reach",
            env_var="ANNE_AGENT_REACH_COMMAND",
            limits=limits,
            require_trust_opt_in=True,
        )


class PatchrightEnhancedProvider(CommandResearchProvider):
    """Adapter for a trusted Patchright worker; network egress is external."""

    def __init__(self, *, limits: ProviderLimits | None = None) -> None:
        super().__init__(
            name="patchright-enhanced",
            env_var="ANNE_PATCHRIGHT_COMMAND",
            limits=limits,
            require_trust_opt_in=True,
        )


class ScraplingProvider:
    """Optional URL-page provider routed through ANNE's hardened transport.

    The historical provider name is retained for configuration compatibility.
    Network access is performed only by WebResearchTransport; no browser or
    third-party fetcher may bypass its URL, DNS, redirect, and byte limits.
    """

    name = "scrapling"

    def __init__(
        self,
        *,
        limits: ProviderLimits | None = None,
        transport: WebResearchTransport | None = None,
    ) -> None:
        self.limits = limits or ProviderLimits()
        self.transport = transport or WebResearchTransport(
            timeout_seconds=self.limits.timeout_seconds
        )

    def research(self, query: str) -> Sequence[EvidenceItem]:
        parsed = urlparse(query.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return ()
        try:
            result = self.transport.fetch(query)
        except Exception:
            return ()

        text = re.sub(
            r"<(script|style)\b[^>]*>.*?</\1>",
            " ",
            result.content,
            flags=re.IGNORECASE | re.DOTALL,
        )
        text = re.sub(r"<[^>]+>", " ", text)
        text = " ".join(text.split())
        if not text:
            return ()

        passage = text[: self.limits.max_passage_chars]
        claim = text[: self.limits.max_claim_chars]
        return (
            _evidence(
                provider=self.name,
                source="Hardened transport page retrieval",
                claim=claim,
                provenance=query,
                passage=passage,
                confidence=0.50,
                retrieved_at=result.retrieved_at,
            ),
        )


class ResearchProviderRegistry:
    """Bounded provider fan-out with deterministic de-duplication."""

    def __init__(
        self,
        providers: Sequence[ExternalResearchProvider] = (),
        *,
        max_total_items: int = 12,
    ) -> None:
        if max_total_items < 1:
            raise ValueError("max_total_items must be positive")
        self.providers = tuple(providers)
        self.max_total_items = max_total_items

    def research(self, query: str) -> tuple[EvidenceItem, ...]:
        if not query.strip():
            return ()
        result: list[EvidenceItem] = []
        seen: set[tuple[str, str]] = set()
        for provider in self.providers:
            try:
                items = provider.research(query)
            except Exception:
                continue
            for item in items:
                key = (item.provenance.strip(), item.claim.strip())
                if not key[0] or key in seen:
                    continue
                seen.add(key)
                result.append(item)
                if len(result) >= self.max_total_items:
                    return tuple(result)
        return tuple(result)


def default_external_registry() -> ResearchProviderRegistry:
    """Build only explicitly enabled external providers.

    No external tool is executed merely by importing ANNE.
    """
    providers: list[ExternalResearchProvider] = []
    allow_external_processes = os.environ.get(
        "ANNE_ALLOW_UNSANDBOXED_EXTERNAL_RESEARCH", ""
    ).lower() in {"1", "true", "yes"}
    if allow_external_processes and os.environ.get("ANNE_AGENT_REACH_COMMAND"):
        providers.append(AgentReachProvider())
    if allow_external_processes and os.environ.get("ANNE_PATCHRIGHT_COMMAND"):
        providers.append(PatchrightEnhancedProvider())
    if os.environ.get("ANNE_SCRAPLING_ENABLED", "").lower() in {"1", "true", "yes"}:
        providers.append(ScraplingProvider())
    return ResearchProviderRegistry(providers)


__all__ = [
    "AgentReachProvider",
    "CommandResearchProvider",
    "ExternalResearchProvider",
    "PatchrightEnhancedProvider",
    "ProviderLimits",
    "ResearchProviderRegistry",
    "ScraplingProvider",
    "default_external_registry",
]
