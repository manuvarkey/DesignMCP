import importlib
import pkgutil
from functools import cache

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
