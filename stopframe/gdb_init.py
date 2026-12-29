# Load with:  source /path/to/stopframe/gdb_init.py
import os
import sys

# First, so that another installed stopframe cannot take the name, and only for
# this import, so that nothing next to the package shadows a standard module.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
import stopframe  # noqa: E402

del sys.path[0]

import stopframe.printers  # noqa: E402

stopframe.printers.register()
