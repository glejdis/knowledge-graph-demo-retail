"""Run the bootstrap job in its own virtual environment.

azd calls this through the postprovision hook. Run it by hand after you change the documents, the ontology or the
agent instructions; it is safe to repeat:

    python hooks/run_bootstrap.py              # everything
    python hooks/run_bootstrap.py evaluate     # ask the deployed agent the evaluation questions
    python hooks/run_bootstrap.py --help       # options

The script creates `demo/.venv`, installs `src/bootstrap/requirements.txt` when it changed, and starts
`python -m bootstrap`. Outside an azd hook it reads the values of the selected azd environment itself.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = DEMO_DIR / ".venv"
REQUIREMENTS = DEMO_DIR / "src" / "bootstrap" / "requirements.txt"
REQUIREMENTS_STAMP = VENV_DIR / ".requirements.sha256"


def venv_python() -> Path:
    return VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_environment() -> Path:
    """Create the virtual environment and install the requirements when they changed."""
    if not venv_python().exists():
        print(f"Creating virtual environment in {VENV_DIR}", flush=True)
        venv.EnvBuilder(with_pip=True).create(VENV_DIR)

    digest = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    if not REQUIREMENTS_STAMP.exists() or REQUIREMENTS_STAMP.read_text().strip() != digest:
        print("Installing bootstrap requirements", flush=True)
        install = [str(venv_python()), "-m", "pip", "install", "--quiet", "-r", str(REQUIREMENTS)]
        subprocess.run(install, check=True)
        REQUIREMENTS_STAMP.write_text(digest)
    return venv_python()


def parse_env_values(text: str) -> dict[str, str]:
    """Parse the `KEY="value"` lines that `azd env get-values` prints."""
    values = {}
    for line in text.splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip():
            values[key.strip()] = value.strip().strip('"')
    return values


def azd_values() -> dict[str, str]:
    """Values of the selected azd environment. azd already provides them inside a hook, so only fetch them otherwise."""
    if os.environ.get("AZURE_SEARCH_ENDPOINT"):
        return {}
    try:
        result = subprocess.run(["azd", "env", "get-values"], cwd=DEMO_DIR, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return {}  # the job reports exactly which values are missing
    return parse_env_values(result.stdout)


def main() -> int:
    python = ensure_environment()
    # The bootstrap package lives in src/, so that is where `python -m bootstrap` must run.
    command = [str(python), "-m", "bootstrap", *sys.argv[1:]]
    return subprocess.run(command, cwd=DEMO_DIR / "src", env={**os.environ, **azd_values()}).returncode


if __name__ == "__main__":
    sys.exit(main())
