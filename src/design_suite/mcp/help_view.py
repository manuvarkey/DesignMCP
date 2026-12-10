"""Searchable launcher help built from the published MCP tool schemas."""

import json
from html import escape

from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .server import tool_definitions

WORKFLOW = """
<h2>Run and review a calculation</h2>
<ol>
<li>In <b>Connect</b>, copy the configuration for your client. Register
<code>design-mcp</code> as a local stdio server and reload the client.</li>
<li>Ask for <code>get_design_example</code> to start from a valid request.
Replace the sample values with your project inputs and keep each quantity's
explicit <code>value</code> and <code>unit</code>.</li>
<li>Run the calculator and review the status, individual checks, warnings,
and calculation steps. A failed engineering check still includes the calculated
results. An input error identifies the fields to correct before rerunning.</li>
<li>Pass the full result to <code>render_design_report</code> with the same
<code>tool_name</code>. Ask your client to save the returned HTML as a file.
Open the file in a browser to review it or print it to PDF.</li>
</ol>
<h3>Example request</h3>
<p>Run the packaged lighting example. Tell me whether its installed fixtures
meet the illuminance target, show how many fixtures are needed, and save the
HTML calculation report.</p>
"""

PROMPT = (
    "Run the packaged lighting example. Tell me whether its installed fixtures meet the "
    "illuminance target, show how many fixtures are needed, and save the HTML calculation report."
)

TROUBLESHOOTING = """
<h2>Troubleshooting</h2>
<h3>The client cannot connect</h3>
<p>Use <b>Test connection</b> in <b>Connect</b>. If it succeeds, confirm the client
uses the same command and arguments and supports local stdio MCP. Copy the
configuration again if you moved the installation.</p>
<h3>The bundled application does not start</h3>
<p>On Windows, keep both executables and the <code>_internal</code> folder
together. Open <code>DesignMCP-Launcher.exe</code> for the desktop window.
The client runs the companion <code>DesignMCP.exe</code>.</p>
<p>On Linux, make the AppImage executable. If FUSE is unavailable, open it with
<code>APPIMAGE_EXTRACT_AND_RUN=1</code>. The generated MCP registration uses
extract-and-run mode automatically.</p>
<h3>The calculation returns an error</h3>
<p>Compare the reported field path with <b>Tool options</b>. Check the field's
required status, accepted units, and valid choices. Try the packaged example
with the same tool to distinguish a project input issue from a connection issue.</p>
"""


def _option_rows(schema, definitions, prefix="", references=()):
    for name, field in schema.get("properties", {}).items():
        path = f"{prefix}.{name}" if prefix else name
        alternatives = field.get("anyOf", ())
        kinds = [item for item in alternatives if item.get("type") != "null"]
        detail = {**kinds[0], **field} if len(kinds) == 1 else field
        child = detail.get("items", detail)
        reference = child.get("$ref", "").removeprefix("#/$defs/")
        annotations = ["Required"] if name in schema.get("required", ()) else []
        if "default" in detail:
            annotations.append(f"Default {json.dumps(detail['default'], ensure_ascii=False)}")
        if detail.get("units"):
            annotations.append("Units " + ", ".join(detail["units"]))
        choices = child.get("enum", definitions.get(reference, {}).get("enum", []))
        if choices:
            annotations.append("Choices " + ", ".join(str(value) for value in choices))
        for key, label in (
            ("minimum", "Minimum"), ("exclusiveMinimum", "Greater than"),
            ("maximum", "Maximum"), ("exclusiveMaximum", "Less than"),
        ):
            if key in detail:
                annotations.append(f"{label} {detail[key]}")
        annotations.append(detail.get("description", ""))
        yield path, " · ".join(part for part in annotations if part)

        nested_path = f"{path}[]" if "items" in detail else path
        reference = child.get("$ref", "").removeprefix("#/$defs/")
        if reference in references or detail.get("units"):
            continue
        if reference in definitions:
            yield from _option_rows(definitions[reference], definitions, nested_path, (*references, reference))
        elif "properties" in child:
            yield from _option_rows(child, definitions, nested_path, references)


class HelpView(QTabWidget):
    """Show an example workflow, schema-driven tool options, and setup help."""

    def __init__(self) -> None:
        super().__init__()
        workflow = QWidget()
        layout = QVBoxLayout(workflow)
        self.workflow = QTextBrowser()
        self.workflow.setHtml(WORKFLOW)
        layout.addWidget(self.workflow, 1)
        copy_prompt = QPushButton("Copy example request")
        copy_prompt.clicked.connect(lambda: QApplication.clipboard().setText(PROMPT))
        layout.addWidget(copy_prompt)
        self.addTab(workflow, "Workflow")

        self.options = {}
        for tool in tool_definitions():
            rows = list(_option_rows(tool.inputSchema, tool.inputSchema.get("$defs", {})))
            self.options[tool.name] = (tool.description or "", rows)
        self.addTab(self._tool_page(), "Tool options")

        troubleshooting = QTextBrowser()
        troubleshooting.setHtml(TROUBLESHOOTING)
        self.addTab(troubleshooting, "Troubleshooting")

    def _tool_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a tool or option, e.g. roughness or illuminance")
        self.search.setAccessibleName("Find a tool or option")
        layout.addWidget(self.search)
        columns = QHBoxLayout()
        self.tools = QListWidget()
        self.tools.setAccessibleName("MCP tools")
        self.tools.setFixedWidth(175)
        columns.addWidget(self.tools)
        self.details = QTextBrowser()
        columns.addWidget(self.details, 1)
        layout.addLayout(columns, 1)
        self.tools.currentTextChanged.connect(self._show_tool)
        self.search.textChanged.connect(self._filter_tools)
        self._filter_tools("")
        return page

    def _filter_tools(self, query: str) -> None:
        selected = self.tools.currentItem()
        previous = selected.text() if selected else ""
        self.tools.clear()
        words = query.casefold().split()
        for name, (description, rows) in self.options.items():
            searchable = " ".join([name, description, *(f"{key} {help_text}" for key, help_text in rows)]).casefold()
            if all(word in searchable for word in words):
                self.tools.addItem(name)
                if name == previous:
                    self.tools.setCurrentRow(self.tools.count() - 1)
        if self.tools.count() and self.tools.currentRow() < 0:
            self.tools.setCurrentRow(0)
        if not self.tools.count():
            self.details.setPlainText("No tool options match that search.")

    def _show_tool(self, name: str) -> None:
        if not name:
            return
        description, rows = self.options[name]
        entries = "".join(
            f"<li><code>{escape(key)}</code>{f' · {escape(help_text)}' if help_text else ''}</li>"
            for key, help_text in rows
        )
        self.details.setHtml(
            f"<h2>{escape(name)}</h2><p>{escape(description)}</p>"
            f"<h3>Request fields</h3><ul>{entries}</ul>"
        )
