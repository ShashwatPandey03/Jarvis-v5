"""Copy a local project folder into JARVIS workspaces: python -m scripts.import_project <folder> [id]"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from app.config import load_settings
from app.projects import import_directory


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    source = Path(sys.argv[1]).expanduser().resolve()
    if not source.is_dir():
        print(f"Not a folder: {source}")
        return 2
    project_id = sys.argv[2] if len(sys.argv) > 2 else re.sub(r"[^A-Za-z0-9_-]", "-", source.name)
    project = import_directory(source, project_id, load_settings())
    print(f"Imported '{project.id}' ({project.language}): {len(project.files)} source, {len(project.tests)} test files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
