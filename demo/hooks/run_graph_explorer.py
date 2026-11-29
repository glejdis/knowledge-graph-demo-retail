"""Draw the entity graph, or query it with GQL, in the demo's virtual environment.

    python hooks/run_graph_explorer.py                      # write the graph as a web page and open it
    python hooks/run_graph_explorer.py gql "MATCH ..."      # run a GQL query against the graph
    python hooks/run_graph_explorer.py --help               # options

It reads from the deployed Search service with your `az login` identity and changes nothing. The virtual
environment and the values of the selected azd environment are handled as in run_bootstrap.py.
"""

from __future__ import annotations

import os
import subprocess
import sys

from run_bootstrap import DEMO_DIR, azd_values, ensure_environment


def main() -> int:
    python = ensure_environment()
    command = [str(python), "-m", "graph_explorer", *sys.argv[1:]]
    return subprocess.run(command, cwd=DEMO_DIR / "src", env={**os.environ, **azd_values()}).returncode


if __name__ == "__main__":
    sys.exit(main())
