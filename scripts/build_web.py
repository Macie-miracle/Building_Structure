"""Build the static web app into ./site (see rcstruct/webbuild.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rcstruct.webbuild import main  # noqa: E402

main()
