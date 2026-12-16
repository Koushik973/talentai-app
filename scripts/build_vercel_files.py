from __future__ import annotations

import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".vercel-files.json"

EXCLUDED_DIRS = {"__pycache__", ".venv", "venv", "tests", ".git", ".pytest_cache"}
RUNTIME_ROOTS = ["api", "app"]
RUNTIME_FILES = {"requirements.txt", "pyproject.toml", "vercel.json"}


def include(path: Path) -> bool:
    if path.name in {".env", ".env.local", ".vercel-files.json"}:
        return False
    if any(part in EXCLUDED_DIRS for part in path.parts):
        return False
    return path.is_file()


def encode(path: Path) -> dict[str, str]:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return {"file": path.relative_to(ROOT).as_posix(), "data": base64.b64encode(data).decode("ascii"), "encoding": "base64"}
    return {"file": path.relative_to(ROOT).as_posix(), "data": text, "encoding": "utf-8"}


def main() -> None:
    paths = [ROOT / name for name in RUNTIME_FILES]
    for root_name in RUNTIME_ROOTS:
        root = ROOT / root_name
        if root.exists():
            paths.extend(sorted(path for path in root.rglob("*") if include(path)))
    files = [encode(path) for path in sorted(set(paths)) if include(path)]
    OUTPUT.write_text(json.dumps(files, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "file_count": len(files), "bytes": OUTPUT.stat().st_size}))


if __name__ == "__main__":
    main()
