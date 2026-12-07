"""Allow ``python -m core validate ...`` without installing the console script."""

import sys

from core.cli import main

sys.exit(main())
