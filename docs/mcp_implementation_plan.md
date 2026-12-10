# Design Suite MCP implementation plan

ConstructionMCP provides a local stdio server, a CLI entry point, and registration snippets using the active Python interpreter. Design Suite will use the same setup for stateless engineering calculations.

1. Register each calculator as an MCP tool using its existing Pydantic request and response schemas. Pass the original arguments through the calculation layer so units, reference metadata, engineering checks, and input hashes match the CLI and workbench.
2. Add tools to retrieve packaged example requests and render a completed calculation as HTML. Return reports to the MCP client and let that client decide where to save them.
3. Make MCP an optional dependency. Add a server command and a configuration command for Codex and Claude Code. Generate snippets that work from any directory when the package is installed.
4. Test a real stdio session launched from a different working directory. Verify discovery, the schemas, examples, successful calculations, engineering failures, input validation errors, and HTML rendering. Run the existing calculation and workbench tests.
