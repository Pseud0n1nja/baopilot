"""Compile a BIO C program to a loadable .bin plus a Xous `bio_code!` Rust macro.

Mirrors bio-sim's sw/build.zig pipeline, but drives `zig cc` directly so it also
works where the Zig build runner cannot link (e.g. very new macOS releases):

  1. zig cc -S  (RV32 + zmmul + C, x16..x31 reserved for BIO queues/GPIO)
  2. clang2rustasm.py  (Rust asm macro, link, BIO errata check + JAL repair)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

MCPU = "generic_rv32+zmmul+c" + "".join(f"+reserve_x{i}" for i in range(16, 32))
CFLAGS = [
    "-std=c11", "-Wall", "-Wextra", "-ffreestanding", "-fno-common",
    "-ffunction-sections", "-fdata-sections", "-Os",
    *[f"-ffixed-x{i}" for i in range(16, 32)],
]


@dataclass
class BuildResult:
    ok: bool
    module: str
    bin_path: str | None = None
    rs_path: str | None = None
    asm_path: str | None = None
    size_bytes: int | None = None
    log: str = ""
    errors: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "ok": self.ok,
            "module": self.module,
            "bin": self.bin_path,
            "rust_macro": self.rs_path,
            "size_bytes": self.size_bytes,
            "code_ram_used": f"{self.size_bytes}/4096 bytes" if self.size_bytes else None,
            "errors": self.errors,
            "log_tail": self.log[-3000:],
        }


def build(driver_dir: str | Path) -> BuildResult:
    """Build <driver_dir>/main.c. Outputs land in build/<module>/."""
    driver_dir = Path(driver_dir).resolve()
    module = driver_dir.name
    src = driver_dir / "main.c"
    res = BuildResult(ok=False, module=module)
    if not src.exists():
        res.errors.append(f"{src} not found")
        return res

    biosim = paths.biosim_dir()
    zig = paths.zig_exe()
    out_root = paths.build_root()
    work = out_root / module  # clang2rustasm writes <module>/<module>.{rs,bin}
    zig_out = out_root / "zig-out"
    work.mkdir(parents=True, exist_ok=True)
    zig_out.mkdir(exist_ok=True)
    asm = zig_out / f"{module}.s"

    cc = [
        zig, "cc", "-S", "-fno-jump-tables", "-fverbose-asm", "-o", str(asm), str(src),
        "-target", "riscv32-freestanding", f"-mcpu={MCPU}",
        f"-I{driver_dir}", f"-I{biosim / 'sw' / 'include'}", *CFLAGS,
    ]
    p = subprocess.run(cc, capture_output=True, text=True)
    res.log += p.stdout + p.stderr
    if p.returncode != 0:
        res.errors.append("C compile failed (see log)")
        return res

    conv = [
        sys.executable, str(biosim / "sw" / "clang2rustasm.py"), module,
        "--zig-out", str(zig_out), "--emit-binary", "--zig-exe", zig,
    ]
    p = subprocess.run(conv, capture_output=True, text=True, cwd=out_root)
    res.log += p.stdout + p.stderr
    bin_path = work / f"{module}.bin"
    if p.returncode != 0 or not bin_path.exists():
        res.errors.append("assemble/link/errata step failed (see log)")
        return res

    res.ok = True
    res.bin_path = str(bin_path)
    res.rs_path = str(work / f"{module}.rs")
    res.asm_path = str(asm)
    res.size_bytes = bin_path.stat().st_size
    if res.size_bytes > 4096:
        res.ok = False
        res.errors.append(f"binary is {res.size_bytes} bytes; each BIO core has only 4096 bytes of code RAM")
    # keep a copy of the asm next to the outputs for reviewers
    shutil.copy(asm, work / f"{module}.s")
    return res
