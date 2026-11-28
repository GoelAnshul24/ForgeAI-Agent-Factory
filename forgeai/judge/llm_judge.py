"""LLM-as-judge, used ONLY for gray zones the deterministic checks cannot decide.

Defenses against the known LLM-judge failure modes (assignment, core req. 5):

(a) Position bias: there is NO pairwise comparison anywhere. Each answer is graded alone, on one
    criterion per call, against reference facts / context passages.
(b) Self-preference: the judge model is configurable (`FORGEAI_JUDGE_PROVIDER`,
    `FORGEAI_JUDGE_MODEL`) so a different model than the agent can grade it. When the same model
    is used it is recorded (`same_model=True` in the scorecard) and reported.
(c) Verbosity bias: the rubric tells the judge to ignore length and style; and in `scoring.py`
    deterministic key-fact coverage carries more weight than the LLM vote (the LLM only decides
    gray zones and contributes 40% of the correctness score there).
(d) Order / sampling noise: each gray-zone criterion is judged `votes` times (default 3) with the
    reference facts in a different, seeded order each time; the majority wins and every vote is
    stored.
(e) Anchoring: the judge never sees the agent's confidence, its source list or its refusal flag,
    only the answer text, so it cannot be swayed by the agent's self-assessment.
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field

from forgeai.config import Settings, get_settings
from forgeai.llm.base import LLMClient, LLMError
from forgeai.llm.ollama_client import OllamaClient
from forgeai.prompts import load_prompt
from forgeai.schemas.evals import EvalCase
from forgeai.schemas.judge import Criterion, JudgeVerdict

logger = logging.getLogger(__name__)

CRITERION_NAMES = {"correct": "CORRECT", "grounded": "GROUNDED", "refusal": "REFUSAL"}
_MAX_EVIDENCE_CHARS = 3200
_MIN_PASSAGE_CHARS = 200


def budget_passages(evidence: list[str], limit: int = _MAX_EVIDENCE_CHARS) -> list[str]:
    """Fit every passage into `limit` characters with a fair share each, in order.

    Each passage gets `remaining budget // passages left` (at least `_MIN_PASSAGE_CHARS`), so a
    short passage leaves its unused share to the next ones and no passage is dropped because
    earlier ones were long. (A single cut of the joined text used to drop the tool outputs that
    came last, and the judge then called tool-derived facts unsupported.)
    """
    out: list[str] = []
    left = limit
    items = [t.strip() for t in evidence if t and t.strip()]
    for i, t in enumerate(items):
        share = max(_MIN_PASSAGE_CHARS, left // (len(items) - i))
        piece = t if len(t) <= share else t[:share].rstrip() + " ..."
        out.append(piece)
        left = max(0, left - len(piece))
    return out


@dataclass
class VoteResult:
    """Majority outcome of several judge calls on one criterion."""

    criterion: Criterion
    decision: bool | None          # None if every call failed
    votes: list[str] = field(default_factory=list)        # "yes" / "no" / "error"
    justifications: list[str] = field(default_factory=list)

    @property
    def yes_share(self) -> float:
        valid = [v for v in self.votes if v in ("yes", "no")]
        return sum(v == "yes" for v in valid) / len(valid) if valid else 0.0


def get_judge_llm(agent_llm: LLMClient | None = None, settings: Settings | None = None
                  ) -> LLMClient:
    """The judge client: a different model when configured (defense b), else the agent's."""
    s = settings or get_settings()
    if s.judge_provider == "ollama" and s.judge_model:
        return OllamaClient(model=s.judge_model, base_url=s.ollama_base_url,
                            timeout_s=s.llm_timeout_seconds, max_retries=s.llm_max_retries)
    if s.judge_provider == "cloud" and s.judge_model:
        from forgeai.llm.cloud_client import CloudClient

        return CloudClient(model=s.judge_model, base_url=s.cloud_base_url,
                           api_key=s.cloud_api_key, timeout_s=s.llm_timeout_seconds,
                           max_retries=s.llm_max_retries)
    if agent_llm is not None:
        return agent_llm
    from forgeai.llm import get_llm

    return get_llm(s)


def _reference(case: EvalCase, criterion: Criterion, facts: list[str], evidence: list[str]) -> str:
    if criterion == "grounded":
        text = "\n\n".join(f"[{i}] {t}" for i, t in enumerate(budget_passages(evidence), 1))
        return ("Context passages and tool results the assistant was given (the ONLY allowed "
                f'information):\n"""\n{text or "(none)"}\n"""')
    if criterion == "refusal":
        return "Reference: the documents do NOT contain the answer to this question."
    lines = "\n".join(f"- {f}" for f in facts) or "- (none given)"
    premise = ("\nNote: the question contains a FALSE premise; a correct answer corrects it."
               if case.expected_behavior == "correct_premise" else "")
    return f"Reference facts a correct answer must convey:\n{lines}{premise}"


class LLMJudge:
    """Rubric judge: one criterion per call, temperature 0, majority of `votes` calls."""

    def __init__(self, llm: LLMClient, votes: int | None = None, seed: int = 13) -> None:
        """Create a judge over `llm` with `votes` calls per criterion (default from settings)."""
        self.llm = llm
        self.votes = votes or get_settings().judge_votes
        self.seed = seed

    def build_prompt(self, case: EvalCase, criterion: Criterion, answer: str,
                     facts: list[str], evidence: list[str]) -> str:
        """The exact prompt for one call. Contains only the question, reference and answer text
        (defense e: no confidence / sources / refusal flag)."""
        return load_prompt(
            "judge_rubric", question=case.question,
            reference=_reference(case, criterion, facts, evidence), answer=answer,
            criterion_name=CRITERION_NAMES[criterion],
            criterion_instructions=load_prompt(f"judge_criterion_{criterion}"))

    def judge(self, case: EvalCase, criterion: Criterion, answer: str,
              evidence: list[str] | None = None) -> VoteResult:
        """Run `votes` calls with shuffled fact order (defense d) and return the majority."""
        rng = random.Random(f"{self.seed}:{case.id}:{criterion}")
        result = VoteResult(criterion=criterion, decision=None)
        for _ in range(self.votes):
            facts = list(case.expected_key_facts)
            rng.shuffle(facts)
            prompt = self.build_prompt(case, criterion, answer, facts, evidence or [])
            try:
                v = self.llm.generate_json(prompt, JudgeVerdict, temperature=0.0)
                result.votes.append(v.verdict)
                result.justifications.append(v.justification.strip())
            except LLMError as exc:
                logger.warning("Judge call failed (%s, %s): %s", case.id, criterion, exc)
                result.votes.append("error")
        valid = [v for v in result.votes if v in ("yes", "no")]
        if valid:
            yes = sum(v == "yes" for v in valid)
            result.decision = yes > len(valid) / 2  # ties count as "no" (the strict side)
        return result
