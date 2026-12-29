# Load with:  source /path/to/stopframe/gdb_init.py
import os
import sys

_root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
if _root not in sys.path:
    sys.path.append(_root)

import stopframe.printers  # noqa: E402

stopframe.printers.register()
