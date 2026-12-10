import importlib
import inspect
import pkgutil
from functools import cache
from pathlib import Path

from design_suite import modules

from .base import BaseDesignTool

_tools: dict[str, type[BaseDesignTool]] = {}


def register_tool(tool: type[BaseDesignTool]) -> type[BaseDesignTool]:
    if tool.tool_name in _tools and _tools[tool.tool_name] is not tool:
        raise ValueError(f"Duplicate tool name {tool.tool_name!r}")
    _tools[tool.tool_name] = tool
    return tool


@cache
def discover_tools() -> None:
    for module in pkgutil.iter_modules(modules.__path__, f"{modules.__name__}."):
        if module.ispkg:
            importlib.import_module(module.name)


def list_tools() -> list[str]:
    discover_tools()
    return sorted(_tools)


def get_tool(name: str) -> BaseDesignTool:
    discover_tools()
    if name not in _tools:
        raise KeyError(f"Unknown tool {name!r}")
    return _tools[name]()


def example_path(tool: BaseDesignTool) -> Path:
    """Locate the bundled JSON request beside its calculator."""
    return Path(inspect.getfile(type(tool))).with_name("example_input.json")
