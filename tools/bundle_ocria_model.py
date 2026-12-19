"""Stage the offline OCRia-nano ONNX model bundle for PyInstaller air-gapped builds."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
TARGET_DIR = ROOT_DIR / "models" / "ocria-nano"
REQUIRED_FILES = ("det.onnx", "tablenet.onnx")
RECOGNIZER_FILES = ("rec_latin.onnx", "rec_world.onnx")


def is_valid_model_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    if not all((path / f).is_file() for f in REQUIRED_FILES):
        return False
    return any((path / f).is_file() for f in RECOGNIZER_FILES)


def find_cached_model_dir() -> Optional[Path]:
    candidates = []
    env_dir = os.environ.get("LITEPARSE_MODEL_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        candidates.extend([p / "ocria-nano", p])
    candidates.append(TARGET_DIR)
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "liteparse" / "models" / "ocria-nano")
    candidates.append(Path.home() / "AppData" / "Local" / "liteparse" / "models" / "ocria-nano")
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg_cache:
        candidates.append(Path(xdg_cache) / "liteparse" / "models" / "ocria-nano")
    candidates.append(Path.home() / ".cache" / "liteparse" / "models" / "ocria-nano")
    for cand in candidates:
        if is_valid_model_dir(cand):
            return cand
    return None


def _dir_size_mb(path: Path) -> float:
    total = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return total / (1024.0 * 1024.0)


def _pull_model() -> None:
    cmds = [[sys.executable, "-m", "liteparse.cli", "models", "pull", "ocria-nano"]]
    lit_bin = shutil.which("lit")
    if lit_bin:
        cmds.append([lit_bin, "models", "pull", "ocria-nano"])
    for cmd in cmds:
        proc = subprocess.run(cmd, check=False)
        if proc.returncode == 0:
            return
    raise RuntimeError("Failed to download ocria-nano via liteparse CLI.")


def stage_model() -> Path:
    if is_valid_model_dir(TARGET_DIR):
        print(f"OCRia-nano already staged at {TARGET_DIR} ({_dir_size_mb(TARGET_DIR):.1f} MB)")
        return TARGET_DIR

    src = find_cached_model_dir()
    if src is None:
        print("Downloading ocria-nano model for air-gapped packaging...")
        _pull_model()
        src = find_cached_model_dir()
    if src is None or not is_valid_model_dir(src):
        raise RuntimeError("ocria-nano model directory not found or incomplete after pull.")

    if TARGET_DIR.exists():
        shutil.rmtree(TARGET_DIR)
    TARGET_DIR.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, TARGET_DIR)
    if not is_valid_model_dir(TARGET_DIR):
        raise RuntimeError(f"Staged model verification failed at {TARGET_DIR}")
    print(f"Staged OCRia-nano at {TARGET_DIR} ({_dir_size_mb(TARGET_DIR):.1f} MB)")
    return TARGET_DIR


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage or verify offline OCRia-nano model bundle.")
    parser.add_argument("--check", action="store_true", help="Verify staged or cached model exists without copying.")
    args = parser.parse_args(argv)

    if args.check:
        found = find_cached_model_dir()
        if found is None:
            print("OCRia-nano model bundle NOT found.", file=sys.stderr)
            return 1
        print(f"OCRia-nano verified: {found} ({_dir_size_mb(found):.1f} MB)")
        return 0

    stage_model()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
