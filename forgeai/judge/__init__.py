"""Judge (core req. 5): deterministic checks first, a bias-hardened LLM judge for gray zones."""

from forgeai.judge.calibration import calibration_items, run_calibration
from forgeai.judge.deterministic import (
    fact_present,
    format_check,
    grounding_check,
    key_fact_coverage,
    refusal_check,
    source_check,
)
from forgeai.judge.llm_judge import LLMJudge, VoteResult, get_judge_llm
from forgeai.judge.runner import EvalRunOutcome, run_eval
from forgeai.judge.scoring import build_scorecard, judge_case

__all__ = [
    "EvalRunOutcome", "LLMJudge", "VoteResult", "build_scorecard", "calibration_items",
    "fact_present", "format_check", "get_judge_llm", "grounding_check", "judge_case",
    "key_fact_coverage", "refusal_check", "run_calibration", "run_eval", "source_check",
]
