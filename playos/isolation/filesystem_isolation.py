"""Filesystem isolation for the local restricted sandbox.

Enforced here, and tested:

- Every sandbox lives under its own directory below the sandbox root.
  Any path that resolves outside the sandbox root is rejected.
- Source files are mounted read-only by default: copied into
  ``src/`` with read-only permission bits (dirs 0o555, files 0o444).
  Writes into ``src/`` fail with a permission error.
- The only writable area is the sandbox ``work/`` directory.
- No host credential access: the child environment is scrubbed
  (see network_policy.clean_env).
- Disk usage is bounded by RLIMIT_FSIZE (per-file) and a work-dir
  size check after execution (see resource_limiter).

This is NOT Docker and NOT complete hostile-code isolation
(see SANDBOX_SECURITY.md). It is a local restricted sandbox suitable
for running code that has already passed the security scan.
"""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from ..errors import PlayOSError


def resolve_within(root: Path, candidate: str | Path) -> Path:
    """Resolve ``candidate`` and require it to stay inside ``root``.

    Raises PlayOSError VALIDATION_FAILED on escape (``..`` segments,
    absolute paths outside the root, symlinks pointing out).
    """
    root_resolved = root.resolve()
    resolved = (root_resolved / candidate).resolve() if not Path(candidate).is_absolute() \
        else Path(candidate).resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise PlayOSError("VALIDATION_FAILED",
                          f"path escapes sandbox root: {candidate}")
    return resolved


def sandbox_root(base: Path, sandbox_id: str) -> Path:
    return resolve_within(base, sandbox_id)


def make_readonly_tree(path: Path) -> None:
    """Set read-only permission bits on a tree (dirs 0o555, files 0o444)."""
    for dirpath, dirnames, filenames in os.walk(path):
        os.chmod(dirpath, 0o555)
        for name in filenames:
            os.chmod(Path(dirpath) / name, 0o444)


def make_writable_tree(path: Path) -> None:
    """Restore write bits so a tree can be cleaned up / rolled back."""
    for dirpath, dirnames, filenames in os.walk(path):
        os.chmod(dirpath, 0o755)
        for name in filenames:
            p = Path(dirpath) / name
            os.chmod(p, stat.S_IMODE(os.stat(p).st_mode) | 0o200)


def hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hash_tree(root: Path) -> dict[str, str]:
    """Deterministic manifest: relative POSIX path -> SHA-256 hex.

    Symlinks are recorded by their target string, never followed.
    """
    manifest: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                manifest[rel] = "symlink:" + os.readlink(p)
            else:
                manifest[rel] = hash_file(p)
    return manifest


def dir_size_bytes(root: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            p = Path(dirpath) / name
            if not p.is_symlink():
                total += p.stat().st_size
    return total
