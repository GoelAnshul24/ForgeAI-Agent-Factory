"""Intake stage: interviewer (core req. 1) and groundability guard (core req. 2)."""

from forgeai.intake.groundability import apply_policy, assess_topic, check_groundability
from forgeai.intake.interviewer import (
    IntakeError,
    InterviewResult,
    cap_questions,
    collect_answers,
    generate_questions,
    run_interview,
    write_requirements,
)
from forgeai.intake.pipeline import IntakeOutcome, run_intake

__all__ = [
    "IntakeError", "InterviewResult", "IntakeOutcome",
    "apply_policy", "assess_topic", "cap_questions", "check_groundability",
    "collect_answers", "generate_questions", "run_intake", "run_interview", "write_requirements",
]
