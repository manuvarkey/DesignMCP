# Design Suite

A Python 3.11+ calculation suite with JSON inputs and outputs, explicit units, and printable HTML reports.

## Design methods

| Tool | Calculation |
| --- | --- |
| `lightning_risk` | IEC 62305-2:2010 lightning risk and protection economics |
| `lumen_method` | Maintained average illuminance, luminaire count, and grid spacing checks |
| `gravity_pipe` | Circular-pipe discharge and velocity at a specified depth using Manning n |
| `pump_head` | Pipe and fitting losses, dynamic head, and pump power at duty flow |
| `lift_traffic` | Up-peak, down-peak, and midday lift interval and five-minute capacity |
| `ups_battery` | UPS battery power duty and string current at mean and end voltages |
| `room_cooling_load` | Coincident room sensible and latent loads |
| `room_acoustics` | Combined octave-band sound pressure at a receiver |

Click **Load example** to replace the current sheet’s inputs and shared links with the calculator example. You can also choose **Calculator example** when creating a sheet or run an example from the checkout.

```sh
./run.sh run lumen_method --input src/design_suite/modules/lumen_method/example_input.json --html /tmp/lumen-report.html
```

The [design methods reference audit](docs/design_methods_reference_audit.md) maps each tool to the supplied references and explains the calculation corrections and model limits.

## Quick start

From the checkout, run the Annex D cost-benefit example, list valid input choices, or pass your own JSON request.

```sh
./run.sh --example
./run.sh choices
./run.sh in.json ~/Desktop/Designtest
```

The launcher creates a local `.venv` on first use. It saves an exact copy of the request as `input.json`, the response as `result.json`, and the report as `report.html` in `./design-suite-output` unless you pass a result directory. Open the report’s linked index to jump to sections or the calculation annexure. In Chromium print preview, the A4 pages have 20 mm margins, horizontal footer rules, repeated table headings, and page numbers. The scrolling HTML shows rules at the planned page breaks.

## Interactive workbench

Install the optional UI dependencies and start the local server from the checkout.

```sh
./run.sh list
.venv/bin/python -m pip install -e '.[ui]'
./run.sh ui
```

Open [the workbench on port 8000](http://127.0.0.1:8000). If the package is already installed in an active environment, use `design-suite ui`. The launcher accepts `--host`, `--port`, and `--reload`.

On Windows or Linux, you can also select **Open workbench** in the desktop launcher. It opens your default browser on an available local port. Keep the launcher open while you use the workbench.

Create a project and choose **New sheet** for each room, pipe reach, hydraulic path, or other design calculation. Start with blank inputs, a packaged example, or an existing calculation request JSON file. Add your own headings and use **Sheet settings** to rename, move, or duplicate sheets. **Save** and **Save as** write a portable `.designmcp.json` file. Browsers without file-picker support upload and download the file through ordinary browser controls.

Use **Shared data** to define room dimensions, luminaire specifications, outdoor design conditions, or pipe criteria once. Choose a shared source beside a supported input, or use a local override. **Raw JSON** edits the sheet draft. **Download input** resolves shared values into an ordinary calculator request.

Run one sheet with **Run calculation** or **Ctrl+Enter** / **Cmd+Enter**. Select sheets in the sidebar and choose **Run selected** to calculate them together. A stale status means the saved run used different effective inputs or a different tool version.

Open **Project report** to preview or save a selection of headings and sheets. The combined report includes current lighting, room cooling, and hydraulic schedules with calculation details. For cooling subtotals, create an outdoor design condition in **Shared data** and assign it in **Sheet settings** for each room at that coincident condition. Export HTML or use the browser's **Print / Save PDF** control.

The UI runs locally and uses packaged assets. Headless commands use the existing dependencies. For workbench API tests, install `.[ui,ui-test,test]` and run `python -m pytest`. FastAPI provides the workbench's templates and static asset serving. [FastAPI template documentation](https://fastapi.tiangolo.com/advanced/templates/)

## CLI and tests

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
design-suite list
design-suite choices lightning_risk
design-suite schema lightning_risk
design-suite run lightning_risk --input in.json --output out.json --html report.html
python -m pytest
```

Without `--input` and `--output`, the runner reads stdin and writes JSON to stdout. Use a single request object or an array of request objects. A batch returns an array in input order and can produce one HTML report with all items. The exit code is 0 when calculations complete, including engineering failures and warnings, 1 when any item has an input or calculation error, and 2 for command or file errors. Read `status`, `checks`, `warnings` and `errors` for the individual outcomes.

## Connect an MCP client

### Desktop launcher

From the checkout, install the launcher into the project environment and open it.

```sh
.venv/bin/python -m pip install -e '.[gui]'
./run.sh gui
```

If the environment does not exist yet, create it with `python3 -m venv .venv`. You can also open the launcher from the checkout with `python3 launch.py`. On Windows, use `py -3 -m venv .venv`, install with `.\.venv\Scripts\python.exe -m pip install -e '.[gui]'`, then run `py launch.py`.

Choose **Codex**, **Claude Code**, or **Other client** in the **Connect** view and click **Copy config**. The launcher shows where to add the configuration. **Test connection** starts a temporary stdio session and displays the number of tools found. **Help** explains how to load an example, run a calculation, and request a report. The MCP client starts the server when it connects, so you can close the launcher after copying the settings.

The layout and palette follow the MIT-licensed ConstructionMCP launcher. The app uses the desktop’s UI and monospace fonts, reading the configured families and sizes from GNOME where available.

In **Help**, use **Workflow** to follow a calculation through review and report export or copy an example request. **Tool options** searches the published MCP schemas by tool name or input field, including required fields, units, defaults, and choices. **Troubleshooting** covers connecting clients and running the packaged application.

### Windows and Linux packages

Download the artifact for your operating system from the [Desktop packages workflow](https://github.com/manuvarkey/DesignMCP/actions/workflows/desktop-packages.yml). The workflow builds Windows x64 and Linux x86-64 packages and verifies the bundled MCP server before uploading them.

- **Windows:** Extract `DesignMCP-windows-x64.zip` and open `DesignMCP-Launcher.exe`. Keep `DesignMCP.exe` and the `_internal` directory beside the launcher. The copied MCP configuration points to `DesignMCP.exe`.
- **Linux:** Make `DesignMCP-x86_64.AppImage` executable with `chmod +x DesignMCP-x86_64.AppImage`, then run it. If FUSE is unavailable, use `APPIMAGE_EXTRACT_AND_RUN=1 ./DesignMCP-x86_64.AppImage`. The generated MCP configuration uses extract-and-run mode. For the portable archive, unpack it and run `DesignMCP/DesignMCP`.

Build on the target operating system with the virtual environment active.

```sh
python -m pip install -e '.[gui,bundle]'
python scripts/build_binary.py
```

The native build is in `dist/DesignMCP`. On Linux, put `appimagetool` on your PATH or set `APPIMAGETOOL` to its executable path, then run `./scripts/build_appimage.sh`. Set `APPIMAGE_RUNTIME` to a local type-2 runtime to use it directly. Linux builds use the host's display libraries and are best built on the oldest Linux distribution you intend to support. [PyInstaller platform notes](https://pyinstaller.org/en/stable/usage.html#making-linux-apps-forward-compatible)

### Terminal setup

For terminal-only use, install the MCP extra in the Python environment the client should launch.

```sh
python -m pip install -e '.[mcp]'
design-mcp config codex
design-mcp config claude-code
design-mcp check
```

For Codex, merge the generated table into your user or project `config.toml`. For Claude Code, merge the generated `design-mcp` entry into `mcpServers` in the project's `.mcp.json`. The snippets use the current environment's absolute Python path. The client launches the server over local stdio. You can also use `design-mcp serve` or `./run.sh mcp serve` as the server entry point. [Codex MCP setup](https://developers.openai.com/codex/mcp) · [Claude Code MCP setup](https://code.claude.com/docs/en/mcp)

1. Use `get_design_example` with `{"tool_name": "lumen_method"}` to retrieve a request.
2. Pass the returned request as the arguments to the `lumen_method` tool. Every calculator advertises its CLI request and response schemas and accepts one request per call. Read the response envelope's `status`, `checks`, `warnings`, and `errors` for the engineering outcome.
3. To get a report, call `render_design_report` with the calculator's `tool_name` and its complete response envelope as `result`. The server returns standalone HTML in the `html` field for the client to save.

The [MCP implementation plan](docs/mcp_implementation_plan.md) describes the adapter and verification scope. Run `python -m pytest tests/test_mcp.py` with the `mcp` and `test` extras installed to exercise both generated configurations against the stdio server.

## Input choices

Use `./run.sh choices` for the allowed values, grouped by the field’s schema model. The same options are in the full JSON Schema from `./run.sh schema lightning_risk`, along with units, defaults, and required fields. Copy choices exactly, including case. Fields marked `single` take one quoted string, such as `"fire_risk": "ordinary"`. Fields marked `array` take zero or more choices, such as `"strike_shock_protection": ["warning_notices", "insulation"]`. An empty array specifies no measures.

## Example request

```json
{
  "refs": {"building_id": "BLDG-01"},
  "inputs": {
    "flash_density": {"value": 4, "unit": "1/km^2/year"},
    "structure": {
      "length": {"value": 42, "unit": "m"},
      "width": {"value": 22, "unit": "m"},
      "height": {"value": 12, "unit": "m"},
      "location": "surrounded"
    },
    "total_people": 50,
    "zones": [
      {
        "name": "Office",
        "people": 50,
        "surface": "marble_or_ceramic",
        "fire_risk": "ordinary"
      }
    ]
  }
}
```

Declare all incoming lines and their routing factors in `lines`. Use the line with the worst characteristics to represent a shared route, and account for overlapping collection areas with `direct_collection_area` and `nearby_collection_area`. A zone can override protection for a line by name under `line_protection` or describe a local system in `standalone_systems`. Enter separate user counts for public-service loss. Economic and heritage asset values use a common currency or valuation basis. Zone presence defaults to 8,760 hours. Use `tolerable_risks` to supply project-specific limits.

## Economic assessment

| `economic_basis` | R4 assessment |
| --- | --- |
| `representative` (default) | Compare unweighted R4 to the representative limit. |
| `value_weighted` | Compare asset-weighted R4 to the limit as in the workbook. |
| `cost_benefit` | Calculate baseline and protected asset-weighted R4, then apply Annex D. |

For Annex D, start with [the example request](examples/annex-d.json). Provide `total_structure_value` and zone asset values in one currency. Across the zones, animals, building, contents, and internal systems must sum to the total structure value. Heritage is tracked separately. Set `cost_benefit` with the currency, capital cost, and interest, amortization, and maintenance rates as annual fractions such as `0.04`. The top-level protection settings describe the proposed design. The `baseline` object gives protection changes for the comparison, keyed by the same zone and line names. Omitted settings are inherited. Use `null` to clear a mesh and `[]` to clear shock protection measures.

Positive annual savings give an economically justified result. Engineering compliance for R1–R3 is evaluated separately. The [reference audit](docs/lightning_risk_reference_audit.md) explains the formulas and validation, including the [IEC country-house](examples/iec-country-house.json) and [apartment-block](examples/iec-apartment-block.json) examples.

From Python, `design_suite.core.runner.run("lightning_risk", raw_json)` returns a typed output envelope or a list of envelopes. The envelope contains the input SHA-256 and echoes the optional `refs` object. To add a calculation module, import its decorated `BaseDesignTool` subclass from the new package’s `__init__.py`. A module can set `report_package` to its package name and include a `templates/report.html` override. PDF export is reserved for a later phase.
