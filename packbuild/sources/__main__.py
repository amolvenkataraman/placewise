"""`python -m packbuild.sources fetch --all | lock | add`: see packbuild.sources_cli."""

import sys

from packbuild.sources_cli import main

sys.exit(main())
