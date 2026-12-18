"""Allow running via `python3 -m agentlint`."""

import sys
from .cli import main

if __name__ == "__main__":
    sys.exit(main())
