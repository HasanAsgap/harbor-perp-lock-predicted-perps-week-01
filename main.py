"""Sandbox entrypoint: copy the bind receipt to /output/PREDICTED.json."""
import shutil
from pathlib import Path

src = Path("/bot/PREDICTED.json")
if not src.exists():
    src = Path(__file__).with_name("PREDICTED.json")
dst = Path("/output/PREDICTED.json")
dst.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(src, dst)
print(f"copied {src} -> {dst} ({dst.stat().st_size} bytes)")
