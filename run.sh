#!/usr/bin/env bash
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
usage() {
    cat <<'HELP'
Usage:
  ./run.sh INPUT.json [OUTPUT_DIR]
  ./run.sh --example [OUTPUT_DIR]
  ./run.sh list
  ./run.sh gui
  ./run.sh mcp [serve | check | config {codex,claude-code,generic}]
  ./run.sh ui [--host HOST] [--port PORT] [--reload]
  ./run.sh choices [TOOL]
  ./run.sh schema TOOL
  ./run.sh run TOOL [CLI OPTIONS]

The input and example shortcuts run the lightning assessment and save
input.json, result.json and report.html to OUTPUT_DIR (default: ./design-suite-output).
The first run prepares a local .venv using Python 3.11 or newer.
HELP
}

case "${1:-help}" in
    help|-h|--help) usage; exit 0 ;;
    list|schema|run|choices|ui|mcp|gui) ;;
    *) if (( $# > 2 )); then usage >&2; exit 2; fi ;;
esac

case "$1" in
    list|schema|run|choices|ui|mcp|gui|--example) ;;
    *)
        if [[ ! -r "$1" ]]; then
            printf 'Cannot read input JSON: %s\n' "$1" >&2
            exit 2
        fi
        ;;
esac

python="$project_dir/.venv/bin/python"
if [[ ! -x "$python" ]]; then
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
        printf 'Design Suite requires Python 3.11 or newer.\n' >&2
        exit 2
    fi
    python3 -m venv "$project_dir/.venv" >&2
fi
if ! "$python" -c 'import pydantic, pint, jinja2; from pydantic import JsonValue' 2>/dev/null; then
    "$python" -m pip install -e "$project_dir" >&2
fi
export PYTHONPATH="$project_dir/src${PYTHONPATH:+:$PYTHONPATH}"

case "$1" in
    choices) exec "$python" -m design_suite.core.runner choices "${2:-lightning_risk}" ;;
    gui) shift; exec "$python" -m design_suite.mcp gui "$@" ;;
    mcp) shift; exec "$python" -m design_suite.mcp "$@" ;;
    list|schema|run|ui) exec "$python" -m design_suite.core.runner "$@" ;;
esac

output_dir=${2:-design-suite-output}
mkdir -p -- "$output_dir"
source_file=$1
if [[ "$1" == "--example" ]]; then
    source_file="$project_dir/examples/annex-d.json"
fi

input_copy="$output_dir/input.json"
if [[ ! "$source_file" -ef "$input_copy" ]]; then
    cp -- "$source_file" "$input_copy"
fi

status=0
"$python" -m design_suite.core.runner run lightning_risk \
    --input "$input_copy" --output "$output_dir/result.json" --html "$output_dir/report.html" || status=$?
if (( status < 2 )); then
    printf 'Input  %s\nJSON   %s\nHTML   %s\n' "$input_copy" "$output_dir/result.json" "$output_dir/report.html"
fi
exit "$status"
