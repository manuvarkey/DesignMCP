"""Start the desktop launcher when a packaged executable is opened directly."""

import sys

from design_suite.mcp.__main__ import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["gui"]))
