"""Runs INSIDE the sandbox process: ``python -I -S sandbox_runner.py <sdk path>``.

Reads one JSON request on stdin, locks itself down, runs untrusted code, writes one JSON reply.
After ``lock_down`` the kernel kills the process on any system call other than reading/writing
already-open descriptors, memory management and exit: no files, no network, no processes.
Must stay dependency-free: it runs without site-packages.
"""

import ctypes
import json
import platform
import resource
import struct
import sys

# System calls allowed after lock-down, per architecture (everything else kills the process).
ALLOWED = {
    # read write mmap mprotect munmap brk rt_sigaction rt_sigprocmask rt_sigreturn mremap madvise
    # futex exit exit_group clock_gettime getrandom
    "x86_64": (0xC000003E, [0, 1, 9, 10, 11, 12, 13, 14, 15, 25, 28, 202, 60, 231, 228, 318]),
    "aarch64": (0xC00000B7, [63, 64, 222, 226, 215, 214, 134, 135, 139, 216, 233, 98, 93, 94, 113, 278]),
}


def lock_down(cpu_seconds, memory_mb, output_bytes):
    memory = memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    # Standard output is a file, so this caps what untrusted code can make the parent read.
    resource.setrlimit(resource.RLIMIT_FSIZE, (output_bytes, output_bytes))
    arch, numbers = ALLOWED[platform.machine()]

    def ins(code, jt, jf, k):
        return struct.pack("HBBI", code, jt, jf, k)

    program = [ins(0x20, 0, 0, 4), ins(0x15, 1, 0, arch), ins(0x06, 0, 0, 0x80000000), ins(0x20, 0, 0, 0)]
    for i, number in enumerate(numbers):
        program.append(ins(0x15, len(numbers) - i, 0, number))  # jump to ALLOW
    program += [ins(0x06, 0, 0, 0x80000000), ins(0x06, 0, 0, 0x7FFF0000)]  # KILL_PROCESS, ALLOW
    blob = ctypes.create_string_buffer(b"".join(program))

    class Prog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    libc = ctypes.CDLL(None, use_errno=True)
    prog = Prog(len(program), ctypes.addressof(blob))
    if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.prctl(22, 2, ctypes.byref(prog), 0, 0) != 0:
        raise RuntimeError("seccomp is unavailable")


SAFE_BUILTINS = [
    "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "frozenset", "int",
    "isinstance", "len", "list", "map", "max", "min", "pow", "range", "reversed", "round", "set", "slice",
    "sorted", "str", "sum", "super", "tuple", "zip", "property", "staticmethod", "classmethod", "object",
    "Exception", "ValueError", "TypeError", "ZeroDivisionError", "IndexError", "KeyError", "ArithmeticError",
    "NotImplementedError", "StopIteration", "True", "False", "None", "__build_class__",
]  # fmt: skip


def main():
    import builtins
    import math
    import statistics

    request = json.load(sys.stdin)
    with open(sys.argv[1], encoding="utf-8") as f:
        sdk_source = f.read()
    sdk = type(sys)("wanger_sdk")
    exec(compile(sdk_source, "wanger_sdk", "exec"), sdk.__dict__)  # noqa: S102 - our own SDK
    modules = {"wanger_sdk": sdk, "math": math, "statistics": statistics}

    def safe_import(name, *_args):
        if name not in modules:
            raise ImportError("import of " + repr(name) + " is not allowed")
        return modules[name]

    allowed = {k: getattr(builtins, k) for k in SAFE_BUILTINS if hasattr(builtins, k)}
    allowed["__import__"] = safe_import
    scope = {"__builtins__": allowed, "__name__": "strategy"}
    error = sys.stdout
    try:
        lock_down(request["cpu_seconds"], request["memory_mb"], request["output_bytes"])
    except Exception as exc:
        error.write(json.dumps({"ok": False, "code": "sandbox_unavailable", "error": str(exc)}))
        return
    try:
        exec(compile(request["code"], "strategy", "exec"), scope)  # noqa: S102 - the sandbox's whole purpose
        classes = [
            v
            for v in scope.values()
            if isinstance(v, type) and issubclass(v, sdk.Strategy) and v is not sdk.Strategy
        ]
        if len(classes) != 1:
            raise ValueError("define exactly one Strategy subclass")
        results = [sdk.run_strategy(classes[0](p), request["bars"]) for p in request["runs"]]
        reply = {"ok": True, "targets": results}
    except MemoryError:
        reply = {"ok": False, "code": "strategy_memory", "error": "memory limit exceeded"}
    except BaseException as exc:
        line = None
        tb = exc.__traceback__
        while tb:
            if tb.tb_frame.f_code.co_filename == "strategy":
                line = tb.tb_lineno
            tb = tb.tb_next
        reply = {
            "ok": False,
            "code": "strategy_error",
            "error": f"{type(exc).__name__}: {exc}"[:500],
            "line": line,
        }
    sys.stdout.write(json.dumps(reply))


if __name__ == "__main__":
    main()
