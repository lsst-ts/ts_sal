"""Logging helpers mirroring the historic ``stdlog``/``errorexit`` output."""

from __future__ import annotations

import sys

__all__ = ["SalGenError", "stdlog", "warn_banner", "errorexit"]


class SalGenError(Exception):
    """Fatal generator error; the CLI turns it into a banner and exit code."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


_verbose = False


def set_verbose(flag: bool) -> None:
    global _verbose
    _verbose = flag


def is_verbose() -> bool:
    return _verbose


def stdlog(msg: str) -> None:
    print(msg, flush=True)


def trace(msg: str) -> None:
    if _verbose:
        print(f"###TRACE {msg}", flush=True)


def warn_banner(*lines: str) -> None:
    bar = "=" * 75
    stdlog(bar)
    for line in lines:
        stdlog(line)
    stdlog(bar)


def errorexit(msg: str, code: int = 1) -> None:
    """Raise a fatal error (kept for symmetry with the TCL helper)."""
    raise SalGenError(msg, code)


def print_error(err: SalGenError) -> None:
    star = "*" * 79
    print(star, file=sys.stdout)
    print(f"***        ERROR : {err}", file=sys.stdout)
    print(star, file=sys.stdout, flush=True)
