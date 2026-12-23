"""Allow ``python -m isophoricbrain``."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
