import argparse
import json
import sys
from pathlib import Path

from design_suite.reporting.html_renderer import HTMLReportRenderer

from .base import parse_json
from .registry import get_tool, list_tools
from .schemas import OutputEnvelope


def run(tool_name: str, raw_json: str | bytes) -> OutputEnvelope | list[OutputEnvelope]:
    tool = get_tool(tool_name)
    try:
        payload = parse_json(raw_json)
    except (ValueError, RecursionError):
        return tool.execute(raw_json)
    if isinstance(payload, list):
        return [tool.execute_item(item) for item in payload]
    return tool.execute_item(payload)


def choice_fields(schema: dict) -> list[str]:
    """List enumerated fields from the published input schema."""
    choices = []
    for model, definition in sorted(schema.get("$defs", {}).items()):
        for field, property_schema in definition.get("properties", {}).items():
            for option in property_schema.get("anyOf", [property_schema]):
                is_array = option.get("type") == "array"
                allowed = option.get("items", {}).get("enum") if is_array else option.get("enum")
                if allowed:
                    shape = "array" if is_array else "single"
                    values = ", ".join(json.dumps(value, ensure_ascii=False) for value in allowed)
                    choices.append(f"{model}.{field} ({shape}): {values}")
    return choices


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="design-suite")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list available calculation tools")
    schema = commands.add_parser("schema", help="print request and response JSON Schema")
    schema.add_argument("tool_name")
    choices = commands.add_parser("choices", help="list allowed values for multi-choice inputs")
    choices.add_argument("tool_name")
    ui = commands.add_parser("ui", help="start the local Design Suite workbench")
    ui.add_argument("--host", default="127.0.0.1")
    ui.add_argument("--port", type=int, default=8000)
    ui.add_argument("--reload", action="store_true")
    command = commands.add_parser("run", help="calculate one request or a JSON array of requests")
    command.add_argument("tool_name")
    command.add_argument("--input", default="-", help="input JSON path (default: stdin)")
    command.add_argument("--output", default="-", help="output JSON path (default: stdout)")
    command.add_argument("--html", type=Path, help="write a self-contained HTML report")
    args = parser.parse_args(argv)

    if args.command == "list":
        print("\n".join(list_tools()))
        return 0
    if args.command == "ui":
        try:
            import fastapi  # noqa: F401
            import uvicorn
        except ImportError:
            parser.exit(2, "Workbench dependencies are missing. Install with: python -m pip install -e '.[ui]'\n")
        uvicorn.run("design_suite.ui.app:app", host=args.host, port=args.port, reload=args.reload)
        return 0
    try:
        tool = get_tool(args.tool_name)
        if args.command == "choices":
            print("\n".join(choice_fields(tool.request_schema.model_json_schema())))
            return 0
        if args.command == "schema":
            print(json.dumps({
                "input": tool.request_schema.model_json_schema(),
                "output": tool.response_schema.model_json_schema(),
            }, indent=2))
            return 0

        if args.html and args.output != "-" and args.html.resolve() == Path(args.output).resolve():
            parser.error("--output and --html must use different paths")
        raw_json = sys.stdin.read() if args.input == "-" else Path(args.input).read_bytes()
        response = run(args.tool_name, raw_json)
        batch = isinstance(response, list)
        items = response if batch else [response]
        data = [item.model_dump(mode="json") for item in items]
        output = json.dumps(data if batch else data[0], indent=2, allow_nan=False) + "\n"
        if args.html:
            args.html.write_text(HTMLReportRenderer(tool.report_package).render(response), encoding="utf-8")
        if args.output == "-":
            sys.stdout.write(output)
        else:
            Path(args.output).write_text(output, encoding="utf-8")
        return int(any(item.status == "error" for item in items))
    except (KeyError, OSError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
