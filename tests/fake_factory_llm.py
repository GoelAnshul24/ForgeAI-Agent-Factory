"""A schema-aware fake LLM that can drive the WHOLE factory pipeline without a model.

It answers by the requested output schema's title (or, for the agent's tool-loop calls without
a schema, by the presence of the output-format section) with valid, document-derived content.
"""

from __future__ import annotations

import json
import re
from typing import Any

from forgeai.llm.base import LLMClient, Message

_FIRST_SENT = re.compile(r"(.+?[.!?])(\s|$)", re.S)


def _first_sentence(text: str) -> str:
    text = " ".join(l for l in text.splitlines() if not l.strip().startswith("#")).strip()
    m = _FIRST_SENT.match(text)
    return (m.group(1) if m else text)[:200].strip()


def _excerpts(prompt: str) -> list[str]:
    return [e.strip() for e in re.findall(r'"""\n(.*?)\n"""', prompt, re.S)]


class FactoryFakeLLM(LLMClient):
    """Deterministic stand-in for every LLM call the pipeline makes."""

    provider_name = "fake"

    def __init__(self) -> None:
        """No network; usage is tracked like a real client."""
        super().__init__(model="fake-model", timeout_s=1.0, max_retries=3)
        self.n = 0

    def _chat_raw(self, messages: list[Message], temperature: float,
                  json_schema: dict[str, Any] | None) -> tuple[str, int, int]:
        self.n += 1
        title = (json_schema or {}).get("title", "")
        system = messages[0]["content"] if messages else ""
        prompt = messages[-1]["content"]
        if not title and "## Output format" in system:
            title = "AgentAnswer"
        return json.dumps(self._reply(title, prompt)), 10, 5

    def _reply(self, title: str, prompt: str) -> Any:  # noqa: C901 - one branch per schema
        n = self.n
        if title == "TopicSummary":
            return {"summary": "Covers station operations.", "topics": ["station operations"]}
        if title == "QuestionList":
            return {"questions": [{"question": "Who will mainly use the assistant?",
                                   "purpose": "audience", "why": "tone"}]}
        if title == "AutoAnswers":
            return {"answers": [{"index": 1, "answer": "Station visitors and staff.",
                                 "rationale": "brief"}]}
        if title == "RequirementsDraft":
            return {"scope": "Answer visitor and staff questions about the research station.",
                    "audience": "visitors and staff", "tone": "friendly",
                    "must_answer_topics": ["water recycling", "power systems", "quiet hours",
                                           "visitor arrival"],
                    "must_refuse_topics": ["medical advice"], "assumptions": []}
        if title == "SubjectList":
            return {"subjects": []}
        if title == "GroundabilityCheck":
            m = re.search(r"\[Excerpt 1[^\]]*\]\n(.+)", prompt)
            quote = _first_sentence(m.group(1)) if m else ""
            return {"quote": quote, "example_question": "q?", "verdict": "supported",
                    "reason": "the excerpt states it"}
        if title == "ToolProposal":
            return {"tools": []}
        if title == "PersonaDraft":
            return {"agent_name": "Station Helper", "description": "Helps station visitors.",
                    "role": "You are a friendly assistant for visitors and staff of the station.",
                    "topic_guidance": ""}
        if title == "QADraft":
            ex = _excerpts(prompt) or ["Nothing here."]
            facts = []
            for e in ex[:2]:
                words = _first_sentence(e).rstrip(".!?").split()
                facts.append(" ".join(words[-6:]))
            q = (f"What should a visitor know about rule number {n} here?"
                 if "FALSE PREMISE" not in prompt else
                 f"Why is rule number {n} not followed at the station?")
            return {"question": q, "expected_key_facts": facts, "answer": " ".join(facts)}
        if title == "OOSDraft":
            m = re.search(r"Write (\d+)", prompt)
            k = int(m.group(1)) if m else 4
            if "must NOT answer" in prompt:
                return {"questions": [{"question": f"Can you give medical advice about "
                                                   f"seasickness case {i}?", "topic": "medical"}
                                      for i in range(k)]}
            return {"questions": [{"question": f"Do you sell souvenir mugs of style {n}-{i}?",
                                   "topic": "shop"} for i in range(k)]}
        if title == "AnswerabilityCheck":
            return {"answerable": False, "quote": "", "reason": "not in excerpts"}
        if title == "JudgeVerdict":
            return {"verdict": "yes", "justification": "matches the reference"}
        if title == "TieBreak":
            return {"category": "prompt_defect", "reason": "facts were in context"}
        if title == "PromptPatch":
            return {"rule": "Answer every part of the question using all passages provided."}
        if title == "AgentAnswer":
            m = re.search(r"\[1\] source: ([^\n,]+)[^\n]*\n(.+?)(?:\n\n\[2\]|\n\nQuestion:)",
                          prompt, re.S)
            if not m:
                return {"answer": "I can't answer that from the documents I have access to.",
                        "sources": [], "confidence": "low", "refused": True,
                        "refusal_reason": "no relevant context"}
            return {"answer": " ".join(m.group(2).split())[:600], "sources": [m.group(1).strip()],
                    "confidence": "high", "refused": False, "refusal_reason": None}
        return {}
