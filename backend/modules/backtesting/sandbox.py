"""Parent side of the strategy sandbox: static screening, process control, output validation."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from backend.core.config import get_settings
from backend.core.errors import UnavailableError, ValidationError

RUNNER = Path(__file__).with_name("sandbox_runner.py")
SDK = Path(__file__).parents[3] / "packages" / "sdk" / "wanger_sdk.py"
ALLOWED_IMPORTS = {"wanger_sdk", "math", "statistics"}
MAX_CODE = 20_000


def validate_code(code: str) -> None:
    """Readable early errors, plus defence in depth. The security boundary is the kernel filter."""
    if len(code) > MAX_CODE:
        raise ValidationError("code_too_long", "strategy code is too long", field="code", max=MAX_CODE)
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError) as exc:
        line = getattr(exc, "lineno", None)
        raise ValidationError("code_syntax", f"syntax error: {exc}", field="code", line=line) from exc
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            if name not in ALLOWED_IMPORTS:
                raise ValidationError(
                    "code_import",
                    f"import of '{name}' is not allowed",
                    field="code",
                    name=name,
                    line=getattr(node, "lineno", None),
                )
        attribute = (
            node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
        )
        if attribute.startswith("_"):
            raise ValidationError(
                "code_private",
                f"'{attribute}' is not allowed",
                field="code",
                name=attribute,
                line=getattr(node, "lineno", None),
            )
    if not any(isinstance(n, ast.ClassDef) for n in tree.body):
        raise ValidationError("code_no_strategy", "define exactly one Strategy subclass", field="code")


def run_code(code: str, bars: dict[str, list[float]], runs: list[dict[str, float]]) -> list[list[int | None]]:
    settings = get_settings()
    if not settings.strategy_sandbox_enabled or not sys.platform.startswith("linux"):
        raise UnavailableError("sandbox_unavailable", "Python strategies are disabled on this server")
    validate_code(code)
    # "null, " for every bar of every run, the brackets, and an escaped error message.
    output_bytes = 10_000 + len(runs) * (6 * len(bars["close"]) + 4)
    request = {
        "code": code,
        "bars": bars,
        "runs": runs,
        "cpu_seconds": settings.sandbox_cpu_seconds,
        "memory_mb": settings.sandbox_memory_mb,
        "output_bytes": output_bytes,
    }
    try:
        with tempfile.TemporaryFile() as output:
            done = subprocess.run(  # noqa: S603 - fixed argv; untrusted code travels on stdin
                [sys.executable, "-I", "-S", str(RUNNER), str(SDK)],
                input=json.dumps(request).encode(),
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=settings.sandbox_cpu_seconds + 10,
                env={},
                cwd="/",
                check=False,
            )
            output.seek(0)
            raw = output.read(output_bytes)
    except subprocess.TimeoutExpired as exc:
        raise ValidationError("strategy_timeout", "strategy exceeded its time limit", field="code") from exc
    if done.returncode != 0:
        if done.returncode in (-24, -9):  # SIGXCPU / SIGKILL at the hard CPU limit
            raise ValidationError("strategy_timeout", "strategy exceeded its CPU limit", field="code")
        raise ValidationError("strategy_killed", "strategy was stopped by the sandbox", field="code")
    return _parse(raw, len(bars["close"]), len(runs))


def _parse(raw: bytes, bars: int, runs: int) -> list[list[int | None]]:
    """The reply comes from a process that ran untrusted code, so validate its whole shape."""
    try:
        reply: Any = json.loads(raw)
        if reply["ok"] is not True:
            if reply["code"] == "sandbox_unavailable":
                raise UnavailableError(
                    "sandbox_unavailable", "the kernel sandbox is unavailable on this server"
                )
            line = reply.get("line")
            raise ValidationError(
                "strategy_memory" if reply["code"] == "strategy_memory" else "strategy_error",
                str(reply["error"])[:500],
                field="code",
                line=line if isinstance(line, int) else None,
                error=str(reply["error"])[:500],
            )
        targets = reply["targets"]
        valid = len(targets) == runs and all(
            len(t) == bars and all(v is None or (type(v) is int and v in (-1, 0, 1)) for v in t)
            for t in targets
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise ValidationError("strategy_output", "strategy produced invalid output", field="code") from exc
    if not valid:
        raise ValidationError("strategy_output", "strategy produced invalid output", field="code")
    return targets
