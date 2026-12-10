# Design Suite development rules

These rules adapt the engineering, compatibility, and verification practices in GElectrical's `AGENTS.md` and `docs/development-guidelines.md` to this Python suite.

- Keep calculation logic, unit conversions, and validation in the headless Python calculation layer. CLI entry points orchestrate requests and output. Renderers and templates present results and may format numbers for display.
- Use the Pydantic models as the source of truth for input and output schemas. Keep units explicit and preserve the existing JSON field names, types, and meanings. Record intentional contract changes and their compatibility effects.
- Trace engineering formulas, factors, and exceptions to their standard edition, clause, table, or equation. Document source disagreements and model limits. Avoid guessed factors and defaults that can hide missing engineering inputs.
- Keep full precision through calculations, comparisons, and JSON serialization. Presentation rounding belongs in reporting. Preserve engineering results through refactors and presentation changes. Run the workbook golden tests with their existing fixtures and tolerances. Document any intentional engineering correction with its source and before/after results.
- Treat request data and reference values as data. Keep template autoescaping enabled and avoid dynamic code execution and unsafe deserialization. Read and write text as UTF-8.
- Match local style with four-space Python indentation, short docstrings for new public interfaces, and plain comments that explain non-obvious choices. Keep changes focused on the responsible layer.
- Run the relevant pytest tests and exercise the public CLI or launcher. For report work, inspect a generated report in browser and print layouts. Record which checks ran and any limits in the handoff. Keep generated reports, build products, and virtual environments out of version control.
