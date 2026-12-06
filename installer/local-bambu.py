"""Launch the Bambu STDIO server with only local slicer settings."""
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
work = root / "slicer-cwd"
work.mkdir(exist_ok=True)
if (work / ".env").exists():
    raise SystemExit("The local slicer working directory must not contain a .env file.")
os.chdir(work)
node = sys.argv[1]
entrypoint = root / "node_modules/bambu-printer-mcp/dist/index.js"
environment = {key: os.environ[key] for key in ("HOME", "TMPDIR", "SLICE_CACHE_DIR") if key in os.environ}
environment.update(
    PATH="/usr/bin:/bin",
    SLICER_PATH="/Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
    SLICER_TYPE="bambustudio",
)
os.execve(node, [node, str(entrypoint)], environment)
