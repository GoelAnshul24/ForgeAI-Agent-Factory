"""Tool registry: the four tools a generated agent may be given, with selection metadata."""

from forgeai.tools.base import Tool, ToolError, ToolResult, ToolSpec
from forgeai.tools.calculator import CalculatorTool
from forgeai.tools.csv_lookup import CsvLookupTool
from forgeai.tools.current_date import CurrentDateTool
from forgeai.tools.registry import (
    TOOL_NAMES,
    FinalAnswer,
    ToolCall,
    ToolRegistry,
    UnknownToolError,
    default_registry,
)
from forgeai.tools.weather import WeatherTool

__all__ = [
    "Tool", "ToolError", "ToolResult", "ToolSpec",
    "CalculatorTool", "CsvLookupTool", "CurrentDateTool", "WeatherTool",
    "TOOL_NAMES", "FinalAnswer", "ToolCall", "ToolRegistry", "UnknownToolError",
    "default_registry",
]
