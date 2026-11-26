"""Agent generator (core req. 3): requirements + evidence -> validated declarative AgentConfig."""

from forgeai.generator.generator import GenerationError, GenerationResult, generate_agent_config
from forgeai.generator.pipeline import GenerateOutcome, run_generate
from forgeai.generator.tool_selection import ToolSelection, decide_tools, select_tools
from forgeai.generator.validator import ValidationReport, find_placeholders, validate_agent_config

__all__ = [
    "GenerationError", "GenerationResult", "GenerateOutcome", "ToolSelection", "ValidationReport",
    "decide_tools", "find_placeholders", "generate_agent_config", "run_generate", "select_tools",
    "validate_agent_config",
]
