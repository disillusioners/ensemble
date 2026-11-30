"""G10 provenance: assert the four measured modules resolve under the tree under test.

Usage: PYTHONPATH=<tree> python <this file> <tree>
Run from a NEUTRAL CWD (/tmp) so CWD cannot win over PYTHONPATH.
"""
import os
import sys

import daemon.services.context_messages as cm
import daemon.tools._output_compactor as oc
import daemon.tools.bash as bash
import daemon.tools.proc_tools as proc

# `daemon.tools.bash` exports a StructuredTool via module __getattr__, so a
# direct `bash.__file__` hits the tool object. Read sys.modules instead.
tree = os.path.realpath(sys.argv[1])
mods = {
    name: sys.modules[name].__file__
    for name in ("daemon.tools._output_compactor", "daemon.tools.bash",
                 "daemon.tools.proc_tools", "daemon.services.context_messages")
}
for name, path in mods.items():
    resolved = os.path.realpath(path)
    ok = resolved.startswith(tree + os.sep)
    print(f"{name:40s} {resolved}  UNDER_TREE={ok}")
    assert ok, f"{name} resolved outside {tree}: {resolved}"
print("ALL_FOUR_MODULE_PATHS_UNDER_TREE: PASS")
