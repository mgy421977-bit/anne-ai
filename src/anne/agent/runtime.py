"""ANNE tool-using agent runtime with bounded native tool calling."""

from __future__ import annotations

import json
import os
import re
import weakref
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from anne.agent.github_memory import GitHubMemory
from anne.core.agency_gate import ActionDecision, ActionProposal, AgencyGate
from anne.core.cognitive_runtime import (
    CognitiveWorkspace,
    HierarchicalPlanner,
    Metacognition,
)
from anne.core.decision_loop import DecisionLoop
from anne.core.verification import (
    BoundedMultiSourceVerifier,
    ClaimVerifier,
    FactualStatus,
    SemanticSupportEvaluator,
    verify_claim,
)
from anne.learning.evidence import EvidenceLedger, EvidenceLedgerEntry, EvidenceStatus
from anne.learning.freshness import EvidenceFreshness, FreshnessPolicy
from anne.learning.research_cognitive_loop import ResearchCognitiveLoop
from anne.learning.research_planner import ResearchPlan, ResearchPlanner
from anne.learning.web_reevaluation import BoundedWebReEvaluator
from anne.learning.web_research import WebResearcher
from anne.memory.local_memory import LocalMemory
from anne.multi_agent import (
    AgentRole,
    CollaborationResult,
    MultiAgentCoordinator,
    Worker,
)
from anne.neuro_symbolic.audit import NeuroSymbolicValidator
from anne.providers.gemini import GeminiProvider
from anne.providers.local import LocalProvider
from anne.providers.openrouter import OpenRouterProvider
from anne.runtime import AnneRuntime
from anne.safety.policy import redact_sensitive, ToolMetadata, ToolPolicy
from anne.semantics.core import frame_from_text
from anne.semantics.structured import Ontology, parse_structured_frame
from anne.tools.github_repo import GitHubRepoTool
from anne.tools.local_files import LocalFilesTool
from anne.tools.vita_engine import VitaEngineTool


_VITA_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "vita_engine_assess",
        "description": (
            "Run the configured local VITA SolarEngine. The output is a preliminary "
            "engineering estimate and always requires human review."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "request": {
                    "type": "object",
                    "properties": {
                        "request_id": {"type": "string"},
                        "operation": {"type": "string", "enum": ["solar_assess"]},
                        "input": {
                            "type": "object",
                            "properties": {
                                "location": {"type": "string"},
                                "roof_area_m2": {"type": "number"},
                                "daily_consumption_kwh": {"type": "number"},
                                "panel_code": {"type": "string"},
                                "inverter_code": {"type": "string"},
                                "specific_yield_kwh_per_kwp_year": {"type": "number"},
                                "panel_area_m2": {"type": "number"},
                                "capex_try_per_kw": {"type": ["number", "null"]},
                                "electricity_price_try_per_kwh": {"type": ["number", "null"]},
                                "self_consumption_kwh": {"type": ["number", "null"]},
                                "co2_factor_kg_per_kwh": {"type": ["number", "null"]},
                            },
                            "required": ["location", "roof_area_m2", "daily_consumption_kwh"],
                            "additionalProperties": False,
                        },
                    },
                    "required": ["request_id", "operation", "input"],
                    "additionalProperties": False,
                }
            },
            "required": ["request"],
            "additionalProperties": False,
        },
    },
}


@dataclass
class AgentResult:
    response: str
    learning: str
    confidence: float
    memory_path: str | None
    tools_used: list[str] = field(default_factory=list)
    cognitive_review: dict[str, Any] = field(default_factory=dict)
    verification: dict[str, Any] = field(default_factory=dict)
    research: dict[str, Any] = field(default_factory=dict)


class _GuardedToolRegistry:
    """Registry whose public callables cannot execute outside the agent gate."""

    __slots__ = ("__weakref__",)

    def __init__(self) -> None:
        _REGISTRY_TOOLS[self] = {}

    def __setitem__(self, name: str, tool: Callable[..., Any]) -> None:
        _REGISTRY_TOOLS[self][name] = tool

    def update(self, tools: dict[str, Callable[..., Any]]) -> None:
        _REGISTRY_TOOLS[self].update(tools)

    def get_for_execution(
        self, name: str, capability: object | None = None
    ) -> Callable[..., Any] | None:
        if capability is not _TOOL_EXECUTION_CAPABILITY:
            return None
        return _REGISTRY_TOOLS[self].get(name)

    def __getitem__(self, name: str) -> Callable[..., Any]:
        if name not in _REGISTRY_TOOLS[self]:
            raise KeyError(name)

        def blocked_direct_call(**arguments: Any) -> dict[str, Any]:
            del arguments
            return {
                "ok": False,
                "error": "Direct tool calls require AnneAgent._execute_tool authorization",
                "agency_decision": ActionDecision.DENY.value,
            }

        return blocked_direct_call


_TOOL_EXECUTION_CAPABILITY = object()
_REGISTRY_TOOLS: weakref.WeakKeyDictionary[
    _GuardedToolRegistry, dict[str, Callable[..., Any]]
] = weakref.WeakKeyDictionary()


class AnneAgent:
    """Coordinates reasoning models, safe tools, and persistent GitHub memory."""

    MAX_TOOL_ROUNDS = 1
    MAX_FINAL_RETRIES = 0

    SYSTEM = """You are ANNE (Adaptive Neural Nexus Engine), an experimental AI cognitive agent.
You are not a claim of AGI or consciousness.
Use DUY -> BAK -> GÖR -> ANLA -> HİSSET -> YAP as a reasoning discipline.
Treat persistent memory as prior context, not unquestionable truth.
Do not invent repository facts. Use tools when evidence is required.
Use the minimum number of tools necessary.
If authoritative repository evidence has already been provided,
analyze it directly and do not reread it.
If the user names an exact file path, it may already be preloaded as authoritative evidence.
Do not call directory listing or code search when the requested file can be read directly.
Never expose or request API keys or tokens.

Final response format:
<RESPONSE>answer for the user</RESPONSE>
<LEARNING>
1-3 concise reusable facts, insights, or lessons learned,
or No new durable learning.
</LEARNING>
<SEMANTIC_FRAME>
optional JSON object with text, entities, relations, claims, evidence, confidence;
omit only when no semantic extraction is useful.
</SEMANTIC_FRAME>
<CONFIDENCE>number from 0 to 1</CONFIDENCE>"""

    TOOL_SCHEMAS = [
        {
            "type": "function",
            "function": {
                "name": "github_read_file",
                "description": (
                    "Read one UTF-8 text file from the configured ANNE GitHub "
                    "repository. Use this first for an exact path."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "github_list",
                "description": "List a repository directory only when the location is unknown.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "github_search",
                "description": (
                    "Search repository code only when the exact location or "
                    "additional evidence is unknown."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "local_list",
                "description": "List files in the local ANNE Windows workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "local_read",
                "description": "Read a UTF-8 file in the local ANNE Windows workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "web_research",
                "description": (
                    "Research a question using bounded public web sources. "
                    "Returns provenance-bearing evidence items; results are "
                    "evidence, not automatically verified truth."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            },
        },
    ]

    def __init__(
        self,
        model: GeminiProvider | OpenRouterProvider | LocalProvider,
        memory: GitHubMemory | LocalMemory,
        workspace: str | Path | None = None,
        *,
        response_verifier: ClaimVerifier | None = None,
        require_verified_response: bool = False,
        decision_loop: DecisionLoop | None = None,
        freshness_policy: FreshnessPolicy | None = None,
        vita_engine_path: str | Path | None = None,
    ) -> None:
        self.model = model
        self.response_verifier = response_verifier
        self.require_verified_response = require_verified_response
        self.freshness_policy = freshness_policy
        self.agency_gate = AgencyGate()
        self.memory = memory
        self.local_tools = LocalFilesTool(workspace or Path.cwd())
        self.planner = HierarchicalPlanner()
        self.research_planner = ResearchPlanner()
        self.metacognition = Metacognition()
        self.semantic_validator = NeuroSymbolicValidator()
        self.ontology = Ontology()
        self.tool_policy = ToolPolicy()
        self.collaborator = MultiAgentCoordinator(
            roles=[
                AgentRole("researcher", "collect relevant evidence"),
                AgentRole("critic", "challenge assumptions"),
                AgentRole("planner", "propose a verifiable next step"),
            ],
            max_rounds=2,
        )
        self.decision_loop = decision_loop if decision_loop is not None else DecisionLoop()
        self.runtime = AnneRuntime(decision_loop=self.decision_loop)
        self.workspace: CognitiveWorkspace | None = None
        self.web_researcher = WebResearcher()
        self._last_research_ledger: EvidenceLedger | None = None
        self._last_research_question: str | None = None
        self.tools = _GuardedToolRegistry()
        self.tool_schemas = list(self.TOOL_SCHEMAS)
        self.tools.update(
            {
                "local_list": self.local_tools.list,
                "local_read": self.local_tools.read,
                "web_research": self._web_research,
            }
        )
        configured_vita_path = vita_engine_path or os.environ.get("VITA_ENGINE_PATH")
        if configured_vita_path:
            self.vita_engine_tool = VitaEngineTool(configured_vita_path)
            self.tools["vita_engine_assess"] = self._vita_engine_assess
            self.tool_policy.allowed_tools.add("vita_engine_assess")
            self.tool_policy.tool_metadata["vita_engine_assess"] = ToolMetadata(
                risk=0.15,
                reversible=True,
                authority_required=False,
                evidence_required=False,
                side_effect=False,
                human_review_required=False,
            )
            self.tool_schemas.append(_VITA_TOOL_SCHEMA)
        if isinstance(memory, GitHubMemory):
            self.github_tools = GitHubRepoTool(
                memory.token, memory.repository, memory.branch
            )
            self.tools.update(
                {
                    "github_read_file": self.github_tools.read_file,
                    "github_list": self.github_tools.list_directory,
                    "github_search": self.github_tools.search_code,
                }
            )

    def _vita_engine_assess(self, request: dict[str, Any]) -> dict[str, Any]:
        """Run VITA locally; its result remains preliminary and unauthorized."""
        return self.vita_engine_tool.execute(request)

    def _create_research_plan(self, query: str) -> ResearchPlan:
        """Create a bounded, inspectable plan before web research executes."""
        planner = getattr(self, "research_planner", ResearchPlanner())
        return planner.create_plan(query)

    def _web_research(self, query: str) -> dict[str, Any]:
        """Run bounded retrieval, verification, and optional cognitive follow-up."""
        if not isinstance(query, str) or not query.strip():
            return {"ok": False, "error": "Research query must be a non-empty string."}

        target_claim = query.strip()
        plan = self._create_research_plan(target_claim)
        evidence = list(self.web_researcher.research(target_claim))
        response_verifier = getattr(self, "response_verifier", None)
        planner = getattr(self, "research_planner", ResearchPlanner())
        cognitive_loop = ResearchCognitiveLoop(planner=planner)
        follow_up_queries: list[str] = []

        def classify(items: list[Any]) -> tuple[Any, ...]:
            evaluator = SemanticSupportEvaluator()
            return tuple(
                replace(
                    item,
                    support=(
                        item.support
                        if item.support != "unclear"
                        else evaluator.classify(
                            target_claim, item.passage, item.provenance
                        ).value
                    ),
                )
                for item in items
            )

        classified_evidence = classify(evidence)
        initial_verification = None
        if isinstance(response_verifier, BoundedMultiSourceVerifier):
            initial_verification = response_verifier.verify_evidence(
                target_claim, classified_evidence
            )

        # Only the bounded multi-source verifier may trigger autonomous
        # follow-up retrieval. Legacy/reference verification and no-verifier
        # paths retain their previous one-retrieval semantics.
        if (
            isinstance(response_verifier, BoundedMultiSourceVerifier)
            and initial_verification is not None
            and initial_verification.status
            in {FactualStatus.UNVERIFIED, FactualStatus.CONFLICTING}
        ):
            follow_up_limit = min(2, max(0, plan.query_budget - 1))
            for _ in range(follow_up_limit):
                state = cognitive_loop.initialize(
                    target_claim,
                    evidence=classified_evidence,
                    queries_used=1 + len(follow_up_queries),
                    sources_used=len(classified_evidence),
                )
                if state.decision.action != "RESEARCH":
                    break
                questions = cognitive_loop.next_research_questions(state)
                if not questions:
                    break
                next_query = questions[0].strip()
                if not next_query or next_query in follow_up_queries:
                    break
                follow_up_queries.append(next_query)
                new_items = self.web_researcher.research(next_query)
                known = {
                    (str(item.claim).strip(), str(item.provenance).strip())
                    for item in evidence
                }
                for item in new_items:
                    key = (str(item.claim).strip(), str(item.provenance).strip())
                    if key not in known:
                        evidence.append(item)
                        known.add(key)
                classified_evidence = classify(evidence)
                initial_verification = response_verifier.verify_evidence(
                    target_claim, classified_evidence
                )
                if initial_verification.status not in {
                    FactualStatus.UNVERIFIED,
                    FactualStatus.CONFLICTING,
                }:
                    break

        classified_evidence = classify(evidence)
        verification_records = []
        serialized = []
        workspace = getattr(self, "workspace", None)
        freshness_policy = getattr(self, "freshness_policy", None)

        for item in classified_evidence:
            entry = EvidenceLedgerEntry(
                claim=item.claim,
                source=item.source,
                provenance=item.provenance,
                confidence=item.confidence,
                status=EvidenceStatus.UNVERIFIED,
                passage=item.passage,
                support=item.support,
                retrieved_at=item.retrieved_at,
            )

            if isinstance(response_verifier, BoundedMultiSourceVerifier):
                verification = response_verifier.verify_evidence(
                    target_claim, classified_evidence
                )
            else:
                verification = verify_claim(entry.claim, response_verifier)

            verification_records.append(verification)
            if verification.status is not FactualStatus.UNVERIFIED:
                entry = replace(
                    entry,
                    status=EvidenceStatus(verification.status.value),
                )

            serialized.append(
                {
                    "source": entry.source,
                    "claim": entry.claim,
                    "target_claim": target_claim,
                    "source_claim": entry.claim,
                    "kind": item.kind,
                    "provenance": entry.provenance,
                    "confidence": entry.confidence,
                    "status": entry.status.value,
                    "passage": entry.passage,
                    "support": entry.support,
                    "retrieved_at": entry.retrieved_at,
                    "freshness": (
                        EvidenceFreshness.assess(
                            entry.retrieved_at,
                            reference_time=datetime.now(UTC).isoformat(),
                            policy=freshness_policy,
                        ).as_dict()
                        if freshness_policy is not None and entry.retrieved_at
                        else None
                    ),
                    "verification_sources": list(verification.sources),
                    "verification_reason": verification.reason,
                }
            )
            if workspace is not None:
                workspace.record_evidence(entry)

        final_state = cognitive_loop.initialize(
            target_claim,
            evidence=classified_evidence,
            queries_used=1 + len(follow_up_queries),
            sources_used=len(classified_evidence),
        )
        evidence_ledger = final_state.evidence_ledger
        self._last_research_ledger = evidence_ledger
        self._last_research_question = target_claim
        return {
            "ok": True,
            "query": target_claim,
            "target_claim": target_claim,
            "evidence": serialized,
            "evidence_count": len(serialized),
            "research_plan": plan.as_dict(),
            "follow_up_queries": follow_up_queries,
            "cognitive_loop": {
                "action": final_state.decision.action,
                "reason": final_state.decision.reason,
                "research_allowed": final_state.decision.research_allowed,
                "unresolved_hypotheses": list(
                    final_state.critic.unresolved_hypotheses
                ),
            },
            "decision_synthesis": {
                "status": final_state.synthesis.status.value,
                "supported_hypotheses": list(
                    final_state.synthesis.supported_hypotheses
                ),
                "unresolved_hypotheses": list(
                    final_state.synthesis.unresolved_hypotheses
                ),
                "rejected_hypotheses": list(
                    final_state.synthesis.rejected_hypotheses
                ),
                "reason": final_state.synthesis.reason,
                "is_ambiguous": final_state.synthesis.is_ambiguous,
            },
            "independent_verification": (
                "performed"
                if isinstance(response_verifier, BoundedMultiSourceVerifier)
                else "not_performed"
            ),
            "verification": (
                verification.as_dict()
                if verification is not None
                else {
                    "status": FactualStatus.UNVERIFIED.value,
                    "sources": [],
                    "reason": (
                        "No evidence was retrieved."
                        if not serialized
                        else "No independent verifier configured."
                    ),
                    "trace": [],
                }
            ),
            "provenance": evidence_ledger.provenance(),
            "evidence_ledger": evidence_ledger.as_dict(),
            "reevaluation": {
                "action": "NOT_TRIGGERED",
                "available": True,
                "reason": (
                    "No evidence invalidation occurred during this research run; "
                    "explicit bounded re-evaluation is available through the research session."
                ),
            },
        }

    def reevaluate_research(
        self,
        evidence_id: str,
        *,
        question: str | None = None,
    ) -> dict[str, Any]:
        """Explicitly invalidate one research dependency and rebuild once from fresh evidence."""
        ledger = self._last_research_ledger
        if ledger is None:
            return {
                "ok": False,
                "error": "No completed web research session is available.",
            }

        target = (question or self._last_research_question or "").strip()
        if not target:
            return {"ok": False, "error": "Re-evaluation question is missing."}

        result = BoundedWebReEvaluator(self.web_researcher).reevaluate(
            question=target,
            ledger=ledger,
            evidence_id=evidence_id,
        )
        refreshed = result.refreshed_state
        return {
            "ok": True,
            "plan": {
                "action": result.plan.action,
                "reason": result.plan.reason,
                "invalidated_node": result.plan.invalidated_node,
                "stale_nodes": list(result.plan.stale_nodes),
            },
            "fresh_evidence_ids": list(result.fresh_evidence_ids),
            "queries_used": result.queries_used,
            "sources_used": result.sources_used,
            "refreshed_state": (
                {
                    "decision": refreshed.decision.action,
                    "decision_reason": refreshed.decision.reason,
                    "synthesis": refreshed.synthesis.status.value,
                    "synthesis_reason": refreshed.synthesis.reason,
                    "unresolved_hypotheses": list(
                        refreshed.critic.unresolved_hypotheses
                    ),
                }
                if refreshed is not None
                else None
            ),
            "provenance": ledger.provenance(),
            "evidence_ledger": ledger.as_dict(),
        }

    def collaborate(self, task: str, workers: dict[str, Worker]) -> CollaborationResult:
        """Run bounded specialist collaboration without erasing dissent."""
        return self.collaborator.collaborate(task, workers)

    def _research_trace(self) -> dict[str, Any]:
        """Expose the latest bounded web-research trace without changing its status."""
        workspace = getattr(self, "workspace", None)
        if workspace is None:
            return {}
        for record in reversed(getattr(workspace, "tool_results", [])):
            if record.get("name") != "web_research" or not record.get("ok"):
                continue
            result = record.get("result")
            if not isinstance(result, dict):
                continue
            return {
                "query": result.get("query"),
                "research_plan": result.get("research_plan", {}),
                "follow_up_queries": list(result.get("follow_up_queries", [])),
                "cognitive_loop": result.get("cognitive_loop", {}),
                "decision_synthesis": result.get("decision_synthesis", {}),
                "verification": result.get("verification", {}),
                "independent_verification": result.get(
                    "independent_verification", "not_performed"
                ),
                "provenance": result.get("provenance", {}),
                "evidence_ledger": result.get("evidence_ledger", {}),
                "reevaluation": result.get("reevaluation", {}),
            }
        return {}

    @staticmethod
    def _section(text: str, name: str) -> str:
        start, end = f"<{name}>", f"</{name}>"
        if start in text and end in text:
            return text.split(start, 1)[1].split(end, 1)[0].strip()
        return ""

    def _execute_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        decision = self.tool_policy.authorize(name, arguments)
        if not decision.allowed:
            return {"ok": False, "error": decision.reason}
        tool = self.tools.get_for_execution(name, _TOOL_EXECUTION_CAPABILITY)
        if tool is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        authorization = self.agency_gate.authorize(
            ActionProposal(
                action=name,
                target=str(arguments.get("path", arguments.get("query", ""))),
                reversible=decision.reversible,
                risk=decision.risk,
                provenance=("runtime:allowlisted_read_tool",),
                authority_required=decision.authority_required,
                evidence_required=decision.evidence_required,
                side_effect=decision.side_effect,
                human_review_required=decision.human_review_required,
            ),
            safety_allowed=decision.allowed,
        )
        if authorization.decision != ActionDecision.ALLOW:
            return {
                "ok": False,
                "error": authorization.reason,
                "human_review_required": authorization.decision is ActionDecision.REVIEW,
                "agency_decision": authorization.decision.value,
            }
        try:
            result = tool(**arguments)
            workspace = getattr(self, "workspace", None)
            if workspace is not None:
                workspace.record_tool_result(name, result, ok=True)
            return {"ok": True, "result": result}
        except Exception as exc:
            workspace = getattr(self, "workspace", None)
            if workspace is not None:
                workspace.record_tool_result(name, str(exc), ok=False)
            return {"ok": False, "error": str(exc)}

    @staticmethod
    def _explicit_repo_paths(user_input: str) -> list[str]:
        """Extract explicit src/anne/... paths for deterministic prefetching."""
        pattern = r"(?:`|\s)(src/anne/[A-Za-z0-9_./-]+)(?:`|\s|$)"
        seen: set[str] = set()
        paths: list[str] = []
        for match in re.finditer(pattern, user_input):
            path = match.group(1)
            if path not in seen:
                paths.append(path)
                seen.add(path)
        return paths[:8]

    def _prefetch_explicit_repo_evidence(
        self,
        user_input: str,
        messages: list[dict[str, Any]],
        tools_used: list[str],
    ) -> None:
        paths = self._explicit_repo_paths(user_input)
        if not paths:
            return

        evidence: list[dict[str, Any]] = []
        for path in paths:
            result = self._execute_tool("github_read_file", {"path": path})
            tools_used.append("github_read_file")
            evidence.append({"path": path, "evidence": result})

        messages.append(
            {
                "role": "user",
                "content": (
                    "AUTHORITATIVE REPOSITORY EVIDENCE "
                    "(prefetched directly by ANNE):\n"
                    f"{json.dumps(evidence, ensure_ascii=False)}\n\n"
                    "Analyze this evidence directly. Do not call "
                    "github_read_file again for these paths."
                ),
            }
        )

    def _openrouter_run(
        self,
        user_input: str,
        memory_context: str,
    ) -> tuple[str, list[str]]:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.SYSTEM},
            {
                "role": "user",
                "content": (
                    f"PERSISTENT MEMORY:\n{memory_context}\n\n"
                    f"CURRENT USER INPUT:\n{user_input}"
                ),
            },
        ]
        tools_used: list[str] = []

        self._prefetch_explicit_repo_evidence(
            user_input, messages, tools_used
        )

        model = cast(OpenRouterProvider, self.model)

        for _ in range(self.MAX_TOOL_ROUNDS):
            data = model.chat(messages, tools=self.TOOL_SCHEMAS)
            choices = data.get("choices") or []
            if not choices:
                break

            message = choices[0].get("message") or {}
            tool_calls = message.get("tool_calls") or []
            messages.append(message)

            if not tool_calls:
                content = str(message.get("content") or "").strip()
                if content:
                    return content, tools_used
                break

            for call in tool_calls:
                fn = call.get("function") or {}
                name = str(fn.get("name") or "")
                raw_args = fn.get("arguments", "{}")
                try:
                    arguments = (
                        json.loads(raw_args)
                        if isinstance(raw_args, str)
                        else raw_args
                    )
                except json.JSONDecodeError:
                    arguments = {}
                if not isinstance(arguments, dict):
                    arguments = {}

                result = self._execute_tool(name, arguments)
                tools_used.append(name)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(call.get("id") or ""),
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

        synthesis = messages + [
            {
                "role": "user",
                "content": (
                    "SYNTHESIZE NOW. Do not use tools. Produce the final "
                    "response using only the evidence already collected. "
                    "Follow the required <RESPONSE>, <LEARNING>, "
                    "<CONFIDENCE> format."
                ),
            }
        ]
        for _ in range(self.MAX_FINAL_RETRIES + 1):
            try:
                final_data = model.chat(synthesis, tools=None)
            except Exception:
                continue
            final_choices = final_data.get("choices") or []
            if final_choices:
                raw = str(
                    (final_choices[0].get("message") or {}).get("content")
                    or ""
                ).strip()
                if raw:
                    return raw, tools_used

        return (
            "<RESPONSE>"
            "The model did not return a final synthesis after the available "
            "evidence was collected."
            "</RESPONSE><LEARNING>No new durable learning.</LEARNING>"
            "<CONFIDENCE>0.2</CONFIDENCE>",
            tools_used,
        )

    def run(self, user_input: str) -> AgentResult:
        self.workspace = CognitiveWorkspace(task=user_input)
        self.workspace.semantic_frame = frame_from_text(user_input)
        self.workspace.active_hypotheses.append("User input is context, not verified evidence")
        self.workspace.transition("DUY")
        self.planner.create_plan(self.workspace)
        self.workspace.transition("BAK")

        # The deterministic decision loop is a mandatory preflight.  It does
        # not replace model reasoning; it controls whether reasoning proceeds.
        preflight = self.runtime.run(user_input)
        if preflight.status == "ABORTED":
            response = preflight.output.get("reason", "Request blocked by ANNE safety gates.")
            learning = "A request was blocked during deterministic preflight."
            memory_path = self.memory.save(
                redact_sensitive(user_input),
                redact_sensitive(str(response)),
                redact_sensitive(learning),
                0.2,
            )
            review = self.metacognition.review(self.workspace, str(response))
            return AgentResult(
                str(response), learning, 0.2, memory_path, [], review.__dict__,
                {"status": "unverified", "heuristic_passed": False, "response_withheld": True},
            )

        self.workspace.transition("GÖR")
        memory_context = self.memory.context(limit=8)
        if isinstance(self.model, OpenRouterProvider):
            raw, tools_used = self._openrouter_run(
                user_input, memory_context
            )
        else:
            raw = self.model.ask(
                f"PERSISTENT MEMORY:\n{memory_context}\n\n"
                f"CURRENT USER INPUT:\n{user_input}",
                system_instruction=self.SYSTEM,
            )
            tools_used = []

        self.workspace.transition("ANLA")
        response = self._section(raw, "RESPONSE") or raw.strip()
        structured = self._section(raw, "SEMANTIC_FRAME")
        if structured:
            try:
                self.workspace.semantic_frame = parse_structured_frame(structured)
                issues = self.ontology.validate(self.workspace.semantic_frame)
                self.workspace.observations.append(
                    f"Model semantic frame parsed; ontology issues={len(issues)}"
                )
            except (ValueError, TypeError):
                self.workspace.observations.append(
                    "Model semantic frame invalid; text grounding retained"
                )
        learning = (
            self._section(raw, "LEARNING")
            or "No new durable learning."
        )
        try:
            confidence = float(self._section(raw, "CONFIDENCE"))
        except ValueError:
            confidence = 0.5
        confidence = max(0.0, min(1.0, confidence))
        self.workspace.uncertainty = 1.0 - confidence
        self.workspace.transition("HİSSET")

        # Verify the generated answer through the same deterministic gate.
        factual = verify_claim(response, self.response_verifier)
        verification = self.decision_loop.run(response, probability=confidence)
        if verification.status == "ABORTED":
            response = "ANNE could not safely validate the generated response."
            learning = "The generated response failed post-generation validation."
            confidence = min(confidence, 0.2)

        factual_blocked = factual.status in {FactualStatus.REFUTED, FactualStatus.CONFLICTING}
        if self.require_verified_response and factual.status != FactualStatus.VERIFIED:
            factual_blocked = True
        if factual_blocked:
            response = "ANNE cannot provide a verified answer with the available evidence."
            learning = "No new durable learning: independent verification was not satisfied."
            confidence = min(confidence, 0.2)
        elif factual.status != FactualStatus.VERIFIED:
            learning = "UNVERIFIED MODEL SUGGESTION (not established knowledge): " + learning
        self.workspace.uncertainty = 1.0 - confidence
        self.workspace.transition("YAP")
        review = self.metacognition.review(self.workspace, response)
        self.workspace.reasoning_audit = self.semantic_validator.audit(
            conclusion=response,
            evidence=self.workspace.semantic_frame.evidence,
            assumptions=self.workspace.active_hypotheses,
        ).__dict__
        review_data = {
            **review.__dict__,
            "reasoning_audit": self.workspace.reasoning_audit,
            "evidence_ledger": [
                {
                    "claim": entry.claim,
                    "source": entry.source,
                    "provenance": entry.provenance,
                    "confidence": entry.confidence,
                    "status": entry.status.value,
                    "passage": entry.passage,
                    "support": entry.support,
                    "retrieved_at": entry.retrieved_at,
                }
                for entry in self.workspace.evidence_ledger
            ],
        }
        research_data = self._research_trace()
        factual_data = {
            **factual.as_dict(),
            "heuristic_passed": verification.status != "ABORTED",
            "response_withheld": factual_blocked or verification.status == "ABORTED",
        }
        review_data["factual_verification"] = factual_data
        self.workspace.transition("ÖĞREN")
        memory_path = self.memory.save(
            redact_sensitive(user_input),
            redact_sensitive(response),
            redact_sensitive(learning),
            confidence,
        )
        return AgentResult(
            response,
            learning,
            confidence,
            memory_path,
            tools_used,
            review_data,
            factual_data,
            research_data,
        )
