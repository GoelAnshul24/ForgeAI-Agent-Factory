"""Critic–optimizer (core req. 6): classify failures, apply targeted reversible fixes."""

from forgeai.optimizer.classifier import classify_all, classify_failure
from forgeai.optimizer.fixes import OPERATORS, FixContext, append_rule, config_diff, operators_for
from forgeai.optimizer.loop import LoopOutcome, run_optimization

__all__ = ["OPERATORS", "FixContext", "LoopOutcome", "append_rule", "classify_all",
           "classify_failure", "config_diff", "operators_for", "run_optimization"]
