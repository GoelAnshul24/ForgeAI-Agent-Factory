"""Eval generator (core req. 4): test cases generated from the documents, behind quality gates."""

from forgeai.evals.gates import (
    dedupe,
    leaks_answer,
    out_of_scope_check,
    trivially_bad,
    verify_fact,
)
from forgeai.evals.generator import EvalGenerator, GenerationLog, plan_quotas
from forgeai.evals.pipeline import EvalGenOutcome, run_evalgen

__all__ = ["EvalGenerator", "EvalGenOutcome", "GenerationLog", "dedupe", "leaks_answer",
           "out_of_scope_check", "plan_quotas", "run_evalgen", "trivially_bad", "verify_fact"]
