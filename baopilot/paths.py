"""Locate the external tools BaoPilot drives: bio-sim (the BIO RTL simulator) and Zig."""
from __future__ import annotations

import glob
import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def biosim_dir() -> Path:
    """bio-sim checkout. Override with BIOSIM_DIR; defaults to ./third_party/bio-sim or ../bio-sim."""
    env = os.environ.get("BIOSIM_DIR")
    candidates = [Path(env)] if env else []
    candidates += [REPO_ROOT / "third_party" / "bio-sim", REPO_ROOT.parent / "bio-sim"]
    for c in candidates:
        if (c / "sw" / "include" / "bio.h").exists():
            return c.resolve()
    raise FileNotFoundError(
        "bio-sim not found. Clone https://github.com/baochip/bio-sim into third_party/bio-sim "
        "or set BIOSIM_DIR."
    )


def biosim_exe() -> Path:
    exe = biosim_dir() / "build" / "bio_sim"
    if not exe.exists():
        raise FileNotFoundError(f"{exe} missing: run `make biosim` (Verilator build of the BIO RTL).")
    return exe


def zig_exe() -> str:
    """Zig 0.15 (bio-sim's pinned toolchain). Override with ZIG; else the `ziglang` pip package; else PATH."""
    env = os.environ.get("ZIG")
    if env:
        return env
    try:
        import ziglang  # type: ignore

        cand = Path(ziglang.__file__).parent / "zig"
        if cand.exists():
            return str(cand)
    except ImportError:
        pass
    hits = glob.glob(str(REPO_ROOT.parent / ".venv" / "lib" / "python*" / "site-packages" / "ziglang" / "zig"))
    if hits:
        return hits[0]
    found = shutil.which("zig")
    if found:
        return found
    raise FileNotFoundError("zig not found: `pip install ziglang==0.15.*` or set ZIG.")


def build_root() -> Path:
    p = REPO_ROOT / "build"
    p.mkdir(exist_ok=True)
    return p
