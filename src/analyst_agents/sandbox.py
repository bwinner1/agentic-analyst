"""Run generated analysis offline with defence in depth against model mistakes and prompt injection.

Three layers. (1) A static check of the script (validate_code). (2) Python guards in the child process (paths,
imports, DuckDB, Arrow, pandas). (3) An OS boundary: on Windows each run gets its own AppContainer profile, with
no network capability, inside a Job Object (`isolation()`). Windows itself then refuses the network (loopback
included), child processes and every file the run was not granted (it may read the Python installation and DATA_DIR,
and write OUTPUT_DIR), whatever Python trick the script finds past layers 1 and 2. The profile, its storage and its
grants are deleted when the run ends, so no two runs share an identity. The job allows one process, caps memory at
3 GiB, blocks the clipboard and other desktop access, and kills the process on close.
On Linux ('seccomp', the default there) each run installs a seccomp filter before any analysis code runs, and the
app process makes itself non-dumpable before the first run. The kernel then refuses the run every socket but a
local Unix one (so no network, DNS or cloud metadata server), new processes, running programs, ptrace, io_uring,
namespaces, mounts, signals and resource limits aimed at other processes, and access to their memory and
environment through /proc (where the app keeps the API key). It has no file boundary: past layers 1 and 2 a script
could read and write what the app's user can, with no way to send it anywhere but its own output.
Other systems have no OS boundary of ours: the app must run in a container or VM that can reach only the model
service there (ANALYST_SANDBOX_ISOLATION=external).
Nothing caps disk use: a script can fill OUTPUT_DIR, stdout.txt or stderr.txt until its timeout.
"""

from __future__ import annotations

import ast
import inspect
import json
import logging
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .schemas import SandboxResult

ALLOWED_MODULES = frozenset({
    "duckdb", "pandas", "numpy", "matplotlib", "matplotlib.pyplot", "matplotlib.dates", "matplotlib.ticker",
    "json", "math", "statistics", "datetime", "re", "pathlib", "collections", "itertools", "functools",
    "calendar", "decimal", "fractions", "heapq", "bisect",
})
_FORBIDDEN_NAMES = frozenset({
    "eval", "exec", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars",
    "input", "breakpoint", "help", "exit", "quit", "memoryview",
})
_FORBIDDEN_ATTRIBUTES = _FORBIDDEN_NAMES | frozenset({
    "system", "popen", "spawnl", "spawnv", "fork", "execv", "execl", "ctypeslib", "f2py", "distutils",
    "load_library", "read_clipboard", "to_clipboard", "read_sql", "read_sql_query", "read_sql_table",
    "to_sql", "read_html", "install_extension", "load_extension", "_ctypes",
    "os", "sys", "subprocess", "socket", "ctypes", "importlib", "builtins", "modules", "attrgetter",
    "f_back", "f_builtins", "f_code", "f_globals", "f_locals", "gi_frame", "cr_frame", "ag_frame", "tb_frame",
    "register_filesystem", "unregister_filesystem", "set_default_connection", "tofile", "memmap",
    "io", "core", "compat", "get_engine", "read_xml", "to_xml", "style", "Styler", "from_uri",
    # Modules that allowed modules import and so expose as attributes (matplotlib.inspect, matplotlib.ticker.string,
    # matplotlib.cbook.types, fractions.operator, ...), and the members that walk closures, frames or attributes.
    "inspect", "gc", "string", "operator", "pickle", "marshal", "weakref", "traceback", "threading",
    "multiprocessing", "shutil", "tempfile", "codecs", "zipfile", "tarfile", "urllib", "http", "ssl", "asyncio",
    "concurrent", "platform", "sysconfig", "enum", "typing", "dataclasses", "copyreg", "gzip", "shlex",
    "logging", "linecache", "tokenize", "dis", "atexit", "uuid", "extbuild", "winreg", "ntpath", "posixpath",
    "genericpath", "parser", "cbook", "rcsetup", "ft2font", "backends", "backend_agg", "features",
    "version_feature", "check_feature", "version_module", "check_module", "version_codec", "check_codec",
    "font_manager", "get_font",
    # library entry points that run code, import modules or open files natively (Gate A round 3)
    "testing", "test", "runstring", "rundocs", "backend_registry", "load_backend_module", "resolve_backend",
    "resolve_gui_or_backend", "prepare_class", "resolve_bases", "read_iceberg",
    "update_wrapper", "wraps", "WRAPPER_ASSIGNMENTS", "WRAPPER_UPDATES", "getclosurevars", "getmembers",
    "getmembers_static", "getattr_static", "currentframe", "getouterframes", "getinnerframes", "get_referents",
    "get_referrers", "get_objects", "walk_stack", "walk_tb", "Formatter", "get_field", "vformat", "methodcaller",
    "CodeType", "FunctionType", "LambdaType", "MethodType", "new_class", "ModuleType", "gi_code", "cr_code",
    "ag_code", "ABCMeta", "EnumType", "EnumMeta", "make_dataclass", "register_dataframe_accessor",
    "register_series_accessor", "register_index_accessor", "register_extension_dtype",
})
# A dunder name inside a string ("__closure__", "{0.__globals__}") only serves attribute tricks.
_DUNDER_TEXT = re.compile(r"__\w+__")


def _forbidden_name(name: str) -> bool:
    return name in _FORBIDDEN_NAMES or name.startswith("__")


def _forbidden_attribute(name: str) -> bool:
    return name in _FORBIDDEN_ATTRIBUTES or name.startswith("_")


def validate_code(code: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"syntax error at line {exc.lineno}: {exc.msg}"]

    problems = []
    allowed = ", ".join(sorted(ALLOWED_MODULES))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.level:
                problems.append(f"line {node.lineno}: relative imports are not allowed")
                continue
            modules = [node.module] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names]
            for module in modules:
                if module not in ALLOWED_MODULES:
                    problems.append(f"line {node.lineno}: import of {module!r} is not allowed; allowed modules: {allowed}")
            for alias in node.names:
                if isinstance(node, ast.ImportFrom) and (alias.name == "*" or _forbidden_attribute(alias.name)):
                    problems.append(f"line {node.lineno}: import of name {alias.name!r} is not allowed")
                if alias.asname and _forbidden_name(alias.asname):
                    problems.append(f"line {node.lineno}: alias {alias.asname!r} is not allowed")
        elif isinstance(node, ast.Name) and _forbidden_name(node.id):
            problems.append(f"line {node.lineno}: name {node.id!r} is not allowed")
        elif isinstance(node, ast.Attribute) and _forbidden_attribute(node.attr):
            problems.append(f"line {node.lineno}: attribute {node.attr!r} is not allowed")
        elif isinstance(node, ast.MatchClass) and any(_forbidden_attribute(name) for name in node.kwd_attrs):
            problems.append(f"line {node.lineno}: class pattern uses a forbidden attribute")
        elif isinstance(node, ast.Constant):
            value = node.value
            if (isinstance(value, str) and "://" in value) or (isinstance(value, bytes) and b"://" in value):
                problems.append(f"line {node.lineno}: URLs are not allowed; use a staged local file")
            text = value.decode("latin-1") if isinstance(value, bytes) else value
            if isinstance(text, str) and _DUNDER_TEXT.search(text):
                problems.append(f"line {node.lineno}: names like __name__ are not allowed in strings")
        if isinstance(node, ast.ClassDef) and node.keywords:
            problems.append(f"line {node.lineno}: class keywords (metaclass=...) are not allowed")
        for bound in _bound_names(node):
            if _forbidden_name(bound):
                problems.append(f"line {getattr(node, 'lineno', '?')}: the name {bound!r} is not allowed")
    return problems


def _bound_names(node: ast.AST) -> list[str]:
    """Names a statement binds other than through ast.Name: a dunder method defined in a class body this way
    (def __fspath__, case __ne__, except E as __eq__, f(__setattr__=...)) changes how built-in operations behave."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return list(node.names)
    if isinstance(node, (ast.arg, ast.keyword)):
        return [node.arg] if node.arg else []
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return [node.name] if node.name else []
    if isinstance(node, ast.MatchMapping):
        return [node.rest] if node.rest else []
    type_params = tuple(getattr(ast, name) for name in ("TypeVar", "ParamSpec", "TypeVarTuple") if hasattr(ast, name))
    if type_params and isinstance(node, type_params):
        return [node.name]
    return []


def _run_analysis(allowed_modules, forbidden_names, forbidden_attributes):
    """Provide a self-contained entry point that can run under Python's isolated mode."""
    import builtins
    import functools
    import json
    import math
    import os

    # An AppContainer points TEMP at its own folder and needs LOCALAPPDATA (the user's) to start: temporary files
    # go to OUTPUT_DIR/tmp, where the guards allow writing, and the user's folder is not left for the analysis.
    os.environ["TEMP"] = os.environ["TMP"] = os.path.join(os.environ["OUTPUT_DIR"], "tmp")
    os.environ.pop("LOCALAPPDATA", None)
    if os.name != "nt":                 # Windows has the Job Object; here the process caps itself before any analysis
        # RLIMIT_AS counts address space, not memory in use: DuckDB, NumPy and the allocator reserve about 2 GiB they
        # never touch (measured on Linux with the thread pins set in _environment). 5 GiB leaves about the 3 GiB the
        # Job Object allows on Windows; at 3 GiB, DuckDB failed to allocate in a script that used 0.2 GB.
        import resource
        # a lower limit the container set, soft or hard, stays
        cap = min([5 * 1024**3, *(limit for limit in resource.getrlimit(resource.RLIMIT_AS)
                                  if limit != resource.RLIM_INFINITY)])
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    import re
    import socket
    import sys
    from datetime import date
    from decimal import Decimal
    from importlib import import_module
    from pathlib import Path

    import duckdb
    import matplotlib
    import numpy as np
    import pandas as pd

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    arrow = {}
    for suffix in ("", ".fs", ".parquet", ".dataset", ".csv", ".json", ".feather", ".orc", ".ipc"):
        try:
            arrow[suffix] = import_module("pyarrow" + suffix)
        except ImportError:
            continue
    try:
        import jinja2
    except ImportError:
        jinja2 = None
    import mimetypes
    # On Linux this reads /etc/mime.types; do it before the guards, because openpyxl builds a MimeTypes() on import.
    mimetypes.init()

    def wraps(original):
        """functools.wraps without __wrapped__: a guard must not hand its unguarded original to the analysis."""
        def apply(function):
            for attribute in ("__module__", "__name__", "__qualname__", "__doc__"):
                try:
                    setattr(function, attribute, getattr(original, attribute))
                except (AttributeError, TypeError):
                    pass
            return function
        return apply

    # functools.update_wrapper reads and writes any attribute names it is given, dunders included, so it could
    # walk a guard's closure to the unguarded original. Library decorators use only the default names.
    original_update_wrapper = functools.update_wrapper
    default_assigned, default_updated = frozenset(functools.WRAPPER_ASSIGNMENTS), frozenset(functools.WRAPPER_UPDATES)

    def update_wrapper(wrapper, wrapped, assigned=functools.WRAPPER_ASSIGNMENTS, updated=functools.WRAPPER_UPDATES):
        assigned, updated = tuple(assigned), tuple(updated)
        if not (all(type(name) is str and name in default_assigned for name in assigned)
                and all(type(name) is str and name in default_updated for name in updated)):
            raise PermissionError("functools.update_wrapper copies only its default attributes in the sandbox")
        return original_update_wrapper(wrapper, wrapped, assigned, updated)

    functools.update_wrapper = update_wrapper

    data = Path(os.environ["DATA_DIR"]).resolve()
    output = Path(os.environ["OUTPUT_DIR"]).resolve()
    readable = (data, output, *(Path(path).resolve() for path in (
        sys.prefix, sys.base_prefix, sys.exec_prefix, os.environ["MPLCONFIGDIR"],
    )))
    source = (output / "analysis.py").read_text(encoding="utf-8")
    facts_path = data / "extracted_facts.json"

    def deny_network(*args, **kwargs):
        raise PermissionError("network access is disabled in the sandbox")

    for name in ("connect", "connect_ex", "sendto", "sendall"):
        setattr(socket.socket, name, deny_network)
    for name in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex"):
        setattr(socket, name, deny_network)

    # Not Path.resolve: before Python 3.13 it calls self.stat(), which is guarded below and would call
    # check_path again, without end. os.path.realpath uses no Path method. Bound now, before the analysis runs.
    realpath = os.path.realpath

    def resolve_path(path):
        return Path(realpath(path))

    def check_path(path, write=False):
        if isinstance(path, int):
            raise PermissionError("file descriptors are disabled in the sandbox")
        raw = str.__str__(os.fsdecode(path))
        normalized = raw.replace("\\", "/")
        if "\0" in raw:
            raise PermissionError("NUL bytes are disabled in sandbox paths")
        if "://" in normalized or normalized.startswith("//"):
            raise PermissionError("network paths are disabled in the sandbox")
        path = Path(raw)
        remainder = normalized[len(path.drive):]
        if path.drive.replace("\\", "/").startswith("//") or ":" in remainder:
            raise PermissionError("device paths and alternate data streams are disabled in the sandbox")
        if os.name == "nt":
            is_reserved = getattr(os.path, "isreserved", None)
            if (is_reserved(remainder) if is_reserved else path.is_reserved()):
                raise PermissionError("device paths are disabled in the sandbox")
        resolved = resolve_path(path)
        if not any(resolved.is_relative_to(root) for root in ((output,) if write else readable)):
            if write:
                raise PermissionError(f"write outside OUTPUT_DIR is disabled: {raw}")
            raise PermissionError(f"read outside the sandbox's readable roots is disabled: {raw}")
        return resolved

    def guard_open(original):
        @wraps(original)
        def guarded(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None,
                    closefd=True, opener=None):
            if opener is not None:
                raise PermissionError("custom file openers are disabled in the sandbox")
            if not closefd:
                raise PermissionError("closefd=False is disabled in the sandbox")
            if not isinstance(mode, str):
                raise TypeError("open() mode must be a string")
            mode = str.__str__(mode)
            return original(check_path(file, any(flag in mode for flag in "wax+")), mode,
                            buffering, encoding, errors, newline, closefd)
        return guarded

    def guard_path_method(name, write=False, target_name=None, target_write=True):
        original = getattr(Path, name)

        @wraps(original)
        def guarded(path, *args, **kwargs):
            # Work on a plain Path built from the text that was checked, and pass the checked target on,
            # so an object whose path changes between two reads cannot reach the library unchecked.
            if not isinstance(path, Path):
                raise PermissionError("Path methods need a Path in the sandbox")
            path = Path(str.__str__(os.fsdecode(path)))
            check_path(path, write)
            if target_name:
                if args:
                    args = (Path(check_path(args[0], target_write)), *args[1:])
                else:
                    kwargs[target_name] = Path(check_path(kwargs[target_name], target_write))
            return original(path, *args, **kwargs)

        setattr(Path, name, guarded)

    for name in ("write_text", "write_bytes", "unlink", "rmdir", "touch", "mkdir", "chmod", "lchmod"):
        if hasattr(Path, name):
            guard_path_method(name, write=True)
    for name in ("rename", "replace", "symlink_to", "hardlink_to", "link_to", "move", "move_into",
                 "copy", "copy_into"):
        if hasattr(Path, name):
            guard_path_method(name, write=name not in ("copy", "copy_into"),
                              target_name="target_dir" if name.endswith("_into") else "target")
    for name in ("iterdir", "glob", "rglob", "walk", "exists", "stat", "lstat", "is_file", "is_dir",
                 "is_symlink", "is_mount", "is_junction", "resolve", "absolute", "readlink", "owner", "group"):
        if hasattr(Path, name):
            guard_path_method(name)
    guard_path_method("samefile", target_name="other_path", target_write=False)

    def denied_api(message):
        def denied(*args, **kwargs):
            raise PermissionError(message)
        return denied

    deny_home = denied_api("home directory access is disabled in the sandbox")
    Path.expanduser = deny_home
    Path.home = classmethod(deny_home)

    # The audit hook also sees Python-mediated I/O reached indirectly through a library.
    def audit(event, args):
        if event == "open":
            path, mode, flags = args
            write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
            write_mode = isinstance(mode, str) and any(flag in str.__str__(mode) for flag in "wax+")
            check_path(path, write_mode or bool(flags & write_flags))
        elif event in {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.utime", "os.truncate",
                       "os.setxattr", "os.removexattr"}:
            check_path(args[0], True)
            if event in {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.utime"}:
                if args[-1] not in (-1, None):
                    raise PermissionError("directory file descriptors are disabled in the sandbox")
        elif event in {"os.rename", "os.link", "os.symlink"}:
            check_path(args[0], True)
            check_path(args[1], True)
            if any(fd not in (-1, None) for fd in args[2:] if type(fd) is int):
                raise PermissionError("directory file descriptors are disabled in the sandbox")
        elif event in {"os.listdir", "os.scandir", "os.chdir", "os.walk", "os.fwalk"}:
            if args[0] is not None:
                check_path(args[0])
        elif event.startswith("socket."):
            deny_network()
        elif event.startswith(("subprocess.", "ctypes.", "os.exec", "os.spawn", "os.posix_spawn", "os.fork")) or event in {
            "os.system", "os.startfile", "os.startfile/2", "os.kill", "os.killpg", "os.putenv", "os.unsetenv",
            "winreg.OpenKey", "pickle.find_class",
        }:
            raise PermissionError(f"{event} is disabled in the sandbox")

    missing = object()

    def check_io(target, write, in_memory, canonicalize):
        if isinstance(target, (list, tuple)):
            checked = [check_io(item, write, in_memory, canonicalize) for item in target]
            return tuple(checked) if isinstance(target, tuple) else checked
        if in_memory and isinstance(target, in_memory):
            return target          # checked where it was made (an ExcelWriter is path-like: keep the object)
        if isinstance(target, (str, bytes, os.PathLike, int)):
            resolved = check_path(target, write)
            return str(resolved) if canonicalize else target
        if not isinstance(target, in_memory) and not (hasattr(target, "read") or hasattr(target, "write")):
            raise PermissionError(f"unsupported sandbox I/O target: {type(target).__name__}")
        return target

    # canonicalize: the library gets the checked, resolved path text instead of the caller's object, so a
    # path-like whose __fspath__ answers differently on a second call cannot redirect native code.
    def guard_io(original, *, write=False, keywords=(), position=0, allow_none=False, reject_pickle=False,
                 in_memory=(), canonicalize=True):
        @wraps(original)
        def guarded(*args, **kwargs):
            if reject_pickle or kwargs.get("allow_pickle"):
                raise PermissionError("pickle loading is disabled in the sandbox")
            positional = len(args) > position
            key = next((key for key in keywords if key in kwargs), None) if not positional else None
            target = args[position] if positional else kwargs.get(key, missing)
            if target is not missing and not (allow_none and target is None):
                checked = check_io(target, write, in_memory, canonicalize)
                if canonicalize:
                    if positional:
                        args = (*args[:position], checked, *args[position + 1:])
                    else:
                        kwargs[key] = checked
            return original(*args, **kwargs)
        return guarded

    pandas_readers = (
        "read_csv", "read_parquet", "read_excel", "read_json", "read_feather", "read_orc", "read_table",
        "read_fwf", "read_pickle", "read_stata", "read_sas", "read_spss", "read_hdf",
    )
    for name in pandas_readers:
        setattr(pd, name, guard_io(getattr(pd, name), keywords=("path", "filepath_or_buffer", "io",
                                                              "path_or_buf", "path_or_buffer"),
                                    reject_pickle=name == "read_pickle"))
    pd.ExcelFile.__init__ = guard_io(pd.ExcelFile.__init__, position=1, keywords=("path_or_buffer",))
    pd.ExcelWriter.__new__ = staticmethod(guard_io(pd.ExcelWriter.__new__, write=True, position=1,
                                                  keywords=("path",)))
    pd.HDFStore.__init__ = denied_api("pandas HDFStore is disabled in the sandbox")
    # ExcelWriter.__new__ picks the engine and drops its argument; __init__ opens the file: check (and pass on) the
    # path there too, so a path-like cannot answer differently the second time.
    pd.ExcelWriter.__init__ = guard_io(pd.ExcelWriter.__init__, write=True, position=1, keywords=("path",),
                                       in_memory=(pd.ExcelWriter,))
    np.memmap = denied_api("numpy memory maps are disabled in the sandbox")
    pd.test = np.test = denied_api("running test suites is disabled in the sandbox")

    # NumPy accepts allow_pickle positionally, so require it to stay false before loading native data.
    original_load = np.load

    def load(file, mmap_mode=None, allow_pickle=False, *args, **kwargs):
        if allow_pickle or mmap_mode not in (None, "r"):
            raise PermissionError("pickle loading and writable memory maps are disabled in the sandbox")
        return original_load(file, mmap_mode, False, *args, **kwargs)

    np.load = guard_io(load, keywords=("file",))
    for name in ("loadtxt", "genfromtxt", "fromfile"):
        setattr(np, name, guard_io(getattr(np, name), keywords=("fname", "file")))
    for name in ("save", "savez", "savez_compressed", "savetxt"):
        setattr(np, name, guard_io(getattr(np, name), write=True, keywords=("file", "fname")))

    pandas_writers = (
        "to_csv", "to_parquet", "to_excel", "to_json", "to_feather", "to_pickle", "to_html", "to_markdown",
        "to_hdf", "to_stata", "to_orc", "to_latex", "to_string",
    )

    for cls in (pd.DataFrame, pd.Series):
        for name in pandas_writers:
            if hasattr(cls, name):
                setattr(cls, name, guard_io(getattr(cls, name), write=True, position=1, allow_none=True,
                                            keywords=("path", "path_or_buf", "path_or_buffer", "buf", "excel_writer"),
                                            in_memory=(pd.ExcelWriter,)))

    from pandas.core import common as pandas_common
    from pandas.core.apply import Apply
    from pandas.core.groupby.generic import SeriesGroupBy
    from pandas.core.groupby.groupby import GroupBy
    from pandas.core.window.rolling import Rolling, RollingAndExpandingMixin

    def check_function_name(func):
        if isinstance(func, str):
            name = str.__str__(func)
            if name.startswith("_") or name in forbidden_attributes:
                raise PermissionError(f"pandas dispatch to {name!r} is disabled in the sandbox")

    def guard_dispatch(original, position, keyword="func"):
        @wraps(original)
        def guarded(*args, **kwargs):
            check_function_name(args[position] if len(args) > position else kwargs.get(keyword))
            return original(*args, **kwargs)
        return guarded

    # Apply.apply_str inspects the attribute before delegating to _apply_str. GroupBy has
    # additional direct lookups, and pipe also accepts a (callable, data_keyword) pair.
    original_apply_str = Apply.apply_str

    @wraps(original_apply_str)
    def apply_str(apply):
        check_function_name(apply.func)
        return original_apply_str(apply)

    Apply.apply_str = apply_str
    Apply._apply_str = guard_dispatch(Apply._apply_str, 2)
    original_transform = Apply.transform

    def check_transform_functions(func):
        if isinstance(func, dict):
            for operation in func.values():
                check_transform_functions(operation)
        elif isinstance(func, (list, tuple)):
            for operation in func:
                check_transform_functions(operation)
        else:
            check_function_name(func)

    @wraps(original_transform)
    def transform(apply):
        # pandas catches and translates exceptions from the actual transform dispatch.
        check_transform_functions(apply.func)
        return original_transform(apply)

    Apply.transform = transform
    GroupBy.apply = guard_dispatch(GroupBy.apply, 1)
    GroupBy._transform = guard_dispatch(GroupBy._transform, 1)
    SeriesGroupBy.aggregate = SeriesGroupBy.agg = guard_dispatch(SeriesGroupBy.aggregate, 1)
    for cls in (RollingAndExpandingMixin, Rolling):
        cls.apply = guard_dispatch(cls.apply, 1)
    original_pipe = pandas_common.pipe

    @wraps(original_pipe)
    def pipe(obj, func, *args, **kwargs):
        check_function_name(func[0] if isinstance(func, tuple) and func else func)
        return original_pipe(obj, func, *args, **kwargs)

    pandas_common.pipe = pipe
    deny_eval = denied_api("pandas expression evaluation is disabled (use boolean masks instead)")
    pd.eval = pd.DataFrame.eval = pd.DataFrame.query = pd.Series.eval = deny_eval
    pd.DataFrame.style = property(denied_api("pandas styling is disabled in the sandbox"))
    pd.read_xml = pd.DataFrame.to_xml = denied_api("pandas XML is disabled in the sandbox")
    if jinja2 is not None:
        jinja2.Environment.__init__ = denied_api("Jinja environments are disabled in the sandbox")

    def check_backend(backend):
        if not isinstance(backend, str) or str.lower(backend) != "agg":
            raise PermissionError("only the Agg matplotlib backend is allowed in the sandbox")

    original_use = matplotlib.use
    original_switch_backend = plt.switch_backend

    @wraps(original_use)
    def use_backend(backend, *, force=True):
        check_backend(backend)
        return original_use("Agg", force=force)

    @wraps(original_switch_backend)
    def switch_backend(newbackend):
        check_backend(newbackend)
        return original_switch_backend("Agg")

    matplotlib.use = use_backend
    plt.switch_backend = switch_backend
    from matplotlib.backends import backend_registry
    original_load_backend = backend_registry.load_backend_module

    def load_backend_module(backend):
        check_backend(backend)          # "module://..." would import any module
        return original_load_backend("agg")

    backend_registry.load_backend_module = load_backend_module
    type(backend_registry).load_backend_module = lambda self, backend: load_backend_module(backend)
    import pandas.plotting._core as pandas_plotting
    original_plot_backend = pandas_plotting._get_plot_backend

    def plot_backend(backend=None):
        if backend not in (None, "matplotlib"):     # any other name is imported as a module
            raise PermissionError("pandas plots use matplotlib in the sandbox")
        return original_plot_backend("matplotlib")

    pandas_plotting._get_plot_backend = plot_backend
    try:
        from types import MappingProxyType

        import PIL.features
        for table in ("features", "modules", "codecs"):          # their entries name modules and symbols to load
            setattr(PIL.features, table, MappingProxyType(dict(getattr(PIL.features, table))))
    except ImportError:
        pass
    original_set_rc = matplotlib.RcParams.__setitem__

    def set_rc(params, key, value):
        if key == "backend":
            check_backend(value)
            value = "Agg"
        original_set_rc(params, key, value)

    matplotlib.RcParams.__setitem__ = set_rc

    def update_rc_in_place(params, other):
        params.update(other)
        return params

    matplotlib.RcParams.__ior__ = update_rc_in_place

    if ".fs" in arrow:
        fs = arrow[".fs"]
        native_fs, native_local, native_python_fs = fs.FileSystem, fs.LocalFileSystem, fs.PyFileSystem
        deny_filesystem = denied_api("only the guarded local Arrow filesystem is allowed in the sandbox")

        class LocalHandler(fs.FileSystemHandler):
            def __init__(self, use_mmap):
                self._local = native_local(use_mmap=use_mmap)

            def get_type_name(self):
                return "sandbox-local"

            def normalize_path(self, path):
                return check_path(path).as_posix()

            def get_file_info(self, paths):
                return self._local.get_file_info([self.normalize_path(path) for path in paths])

            def get_file_info_selector(self, selector):
                root = check_path(selector.base_dir)
                pending = [root]
                infos = []
                while pending:
                    directory = pending.pop()
                    try:
                        with os.scandir(directory) as entries:
                            for entry in entries:
                                path = self.normalize_path(entry.path)
                                info = self._local.get_file_info(path)
                                infos.append(info)
                                if selector.recursive and info.type == fs.FileType.Directory and not (
                                    entry.is_symlink() or getattr(entry, "is_junction", lambda: False)()
                                ):
                                    pending.append(path)
                    except FileNotFoundError:
                        if not selector.allow_not_found or directory != root:
                            raise
                return infos

            def create_dir(self, path, recursive):
                self._local.create_dir(check_path(path, True).as_posix(), recursive=recursive)

            def delete_dir(self, path):
                self._local.delete_dir(check_path(path, True).as_posix())

            def delete_dir_contents(self, path, missing_dir_ok):
                self._local.delete_dir_contents(check_path(path, True).as_posix(), missing_dir_ok=missing_dir_ok)

            delete_root_dir_contents = deny_filesystem

            def delete_file(self, path):
                self._local.delete_file(check_path(path, True).as_posix())

            def move(self, src, dest):
                self._local.move(check_path(src, True).as_posix(), check_path(dest, True).as_posix())

            def copy_file(self, src, dest):
                self._local.copy_file(self.normalize_path(src), check_path(dest, True).as_posix())

            def open_input_stream(self, path):
                return self._local.open_input_stream(self.normalize_path(path))

            def open_input_file(self, path):
                return self._local.open_input_file(self.normalize_path(path))

            def open_output_stream(self, path, metadata):
                return self._local.open_output_stream(check_path(path, True).as_posix(), metadata=metadata)

            def open_append_stream(self, path, metadata):
                return self._local.open_append_stream(check_path(path, True).as_posix(), metadata=metadata)

        class FileSystemType(type):
            def __instancecheck__(cls, value):
                return isinstance(value, native_fs)

        class FileSystem(native_fs, metaclass=FileSystemType):
            from_uri = staticmethod(deny_filesystem)

        class LocalType(type):
            def __instancecheck__(cls, value):
                return isinstance(value, native_python_fs) and isinstance(value.handler, LocalHandler)

        class LocalFileSystem(native_python_fs, metaclass=LocalType):
            def __init__(self, *, use_mmap=False):
                super().__init__(LocalHandler(use_mmap))

            from_uri = staticmethod(deny_filesystem)

        class SubTreeFileSystem(fs.SubTreeFileSystem):
            # Arrow still uses this name in isinstance checks.
            __init__ = deny_filesystem
            from_uri = staticmethod(deny_filesystem)

        def ensure_filesystem(filesystem, *, use_mmap=False):
            if not isinstance(filesystem, LocalFileSystem):
                deny_filesystem()
            return filesystem

        def resolve_filesystem(path, filesystem=None, *, memory_map=False):
            if not isinstance(path, (str, bytes, os.PathLike)):
                if filesystem is not None:
                    raise ValueError("a filesystem requires a path")
                return None, path
            local = LocalFileSystem(use_mmap=memory_map) if filesystem is None else ensure_filesystem(filesystem)
            return local, check_path(path).as_posix()

        fs.FileSystem = FileSystem
        fs.LocalFileSystem = LocalFileSystem
        fs.SubTreeFileSystem = SubTreeFileSystem
        fs._ensure_filesystem = ensure_filesystem
        fs._resolve_filesystem_and_path = resolve_filesystem
        for name in ("S3FileSystem", "GcsFileSystem", "HadoopFileSystem", "AzureFileSystem", "PyFileSystem",
                     "FSSpecHandler", "resolve_s3_region", "copy_files"):
            setattr(fs, name, deny_filesystem)
        if ".parquet" in arrow:
            parquet_core = arrow[".parquet"].core
            parquet_core.LocalFileSystem = LocalFileSystem
            parquet_core._ensure_filesystem = ensure_filesystem
            parquet_core._resolve_filesystem_and_path = resolve_filesystem

    if "" in arrow:
        pa = arrow[""]
        arrow_buffers = (pa.Buffer,)

        def guard_arrow_file(original):
            @wraps(original)
            def guarded(path, mode="r", *args, **kwargs):
                mode = str.__str__(mode)
                checked = check_path(path, any(flag in mode for flag in "wax+"))
                return original(str(checked), mode, *args, **kwargs)
            return guarded

        pa.OSFile = pa.lib.OSFile = guard_arrow_file(pa.OSFile)
        pa.memory_map = pa.lib.memory_map = guard_arrow_file(pa.memory_map)

        def guard_arrow_api(suffix, names, keyword, *, write=False, position=0, in_memory=arrow_buffers):
            module = arrow.get(suffix)
            if module is None:
                return
            for name in names.split():
                original = getattr(module, name, None)
                if original is None:
                    continue
                options = dict(keywords=(keyword,), write=write, in_memory=in_memory, canonicalize=True)
                if isinstance(original, type):
                    try:
                        original.__init__ = guard_io(original.__init__, position=position + 1, **options)
                    except TypeError:
                        # Cython's native classes cannot be modified in place.
                        setattr(module, name, guard_io(original, position=position, **options))
                else:
                    setattr(module, name, guard_io(original, position=position, **options))

        guard_arrow_api("", "create_memory_map", "path", write=True)
        guard_arrow_api("", "input_stream", "source")
        guard_arrow_api("", "output_stream", "source", write=True)
        for name in ("create_memory_map", "input_stream", "output_stream"):
            setattr(pa.lib, name, getattr(pa, name))
        guard_arrow_api(".parquet", "read_table read_pandas ParquetFile", "source")
        guard_arrow_api(".parquet", "ParquetDataset", "path_or_paths")
        guard_arrow_api(".parquet", "read_metadata read_schema", "where")
        guard_arrow_api(".parquet", "write_table write_metadata", "where", write=True, position=1)
        guard_arrow_api(".parquet", "ParquetWriter", "where", write=True)
        guard_arrow_api(".parquet", "write_to_dataset", "root_path", write=True, position=1)
        if ".dataset" in arrow:
            dataset = arrow[".dataset"]
            guard_arrow_api(".dataset", "dataset", "source",
                            in_memory=(dataset.Dataset, pa.Table, pa.RecordBatch, pa.RecordBatchReader))
        guard_arrow_api(".dataset", "parquet_dataset", "metadata_path")
        guard_arrow_api(".dataset", "write_dataset", "base_dir", write=True, position=1)
        guard_arrow_api(".csv", "read_csv open_csv", "input_file")
        guard_arrow_api(".csv", "write_csv", "output_file", write=True, position=1)
        guard_arrow_api(".csv", "CSVWriter", "sink", write=True)
        guard_arrow_api(".json", "read_json open_json", "input_file")
        guard_arrow_api(".feather", "FeatherDataset", "path_or_paths")
        guard_arrow_api(".feather", "read_feather read_table", "source")
        guard_arrow_api(".feather", "_read_table_internal", "source")
        guard_arrow_api(".feather", "write_feather", "dest", write=True, position=1)
        guard_arrow_api(".orc", "ORCFile read_table", "source")
        guard_arrow_api(".orc", "ORCWriter", "where", write=True)
        guard_arrow_api(".orc", "write_table", "where", write=True, position=1)
        guard_arrow_api(".ipc", "open_file open_stream RecordBatchFileReader RecordBatchStreamReader", "source")
        guard_arrow_api(".ipc", "new_file new_stream RecordBatchFileWriter RecordBatchStreamWriter", "sink", write=True)

    original_connect = duckdb.connect
    setup_execute = duckdb.DuckDBPyConnection.execute
    original_extract = duckdb.DuckDBPyConnection.extract_statements

    def connect(database=":memory:", read_only=False, config=None):
        read_only = bool(read_only)
        if not isinstance(database, (str, bytes, os.PathLike)):
            raise PermissionError("DuckDB needs ':memory:' or a database file path in the sandbox")
        database = str.__str__(os.fsdecode(database))     # plain text: a str subclass cannot fake ':memory:'
        if database != ":memory:":
            database = str(check_path(database, write=not read_only))
        settings = {}
        for supplied_key, value in (config or {}).items():
            key = str.lower(supplied_key) if isinstance(supplied_key, str) else None
            if key == "threads" and type(value) is int and 1 <= value <= 8:
                settings[key] = value
            elif key in ("memory_limit", "max_memory") and isinstance(value, str):
                settings[key] = str.__str__(value)
            else:
                raise PermissionError(f"DuckDB config {supplied_key!r} is disabled or has an invalid value")
        if os.name != "nt":   # DuckDB starts a thread per core, each reserving address space under RLIMIT_AS
            settings.setdefault("threads", min(os.cpu_count() or 1, 8))
        settings.update(autoinstall_known_extensions=False, autoload_known_extensions=False,
                        allow_unsigned_extensions=False, allow_community_extensions=False,
                        allow_persistent_secrets=False, allowed_configs=[], temp_directory=str(output / "tmp"),
                        secret_directory=str(output / "tmp"), home_directory=str(output))
        connection = original_connect(database, read_only, settings)
        # DuckDB 1.5 requires directory access to be configured on a live connection, before locking it.
        setup_execute(connection, "SET allowed_directories = ?", [[str(data), str(output)]])
        setup_execute(connection, "SET enable_external_access = false")
        setup_execute(connection, "SET lock_configuration = true")
        return connection

    default_connection = connect()
    duckdb.connect = connect
    duckdb.set_default_connection(default_connection)
    # Refused by the static check too; denied here as well in case a script reaches them another way.
    deny_duckdb = denied_api("this DuckDB API is disabled in the sandbox")
    duckdb.set_default_connection = deny_duckdb
    for owner in (duckdb, duckdb.DuckDBPyConnection):
        for name in ("register_filesystem", "unregister_filesystem"):
            if hasattr(owner, name):
                setattr(owner, name, deny_duckdb)
    pd.read_html = denied_api("pandas HTML reading is disabled in the sandbox")

    def check_sql(connection, sql):
        for statement in original_extract(connection, sql):
            kind = statement.type.name
            if kind in {"ATTACH", "EXPORT", "IMPORT", "PREPARE", "EXECUTE", "EXPLAIN", "PRAGMA", "CALL", "LOAD"}:
                raise PermissionError(f"DuckDB {kind} is disabled in the sandbox")
            if kind != "COPY":
                continue
            # DuckDB's directory allowlist applies to both reads and writes. Check COPY destinations separately.
            tokens = duckdb.tokenize(statement.query)
            offsets = [offset for offset, _ in tokens] + [len(statement.query)]
            depth = 0
            for index, (offset, token_type) in enumerate(tokens):
                token = statement.query[offset:offsets[index + 1]].strip()
                if token == "(":
                    depth += 1
                elif token == ")":
                    depth -= 1
                elif depth == 0 and token_type.name == "keyword" and token.upper() in {"TO", "FROM"}:
                    match = re.match(r"'((?:[^']|'')*)'", statement.query[offsets[index + 1]:])
                    if match is None:
                        raise PermissionError("DuckDB COPY requires a literal local file path")
                    check_path(match[1].replace("''", "'"), write=token.upper() == "TO")
                    break
            else:
                raise PermissionError("could not verify the DuckDB COPY path")

    def guard_sql(original, query_position=0):
        @wraps(original)
        def guarded(instance, *args, **kwargs):
            sql = args[query_position] if len(args) > query_position else next(
                (kwargs[key] for key in ("query", "sql", "sql_query") if key in kwargs), None)
            if isinstance(sql, duckdb.Statement):
                sql = sql.query
            if not isinstance(sql, str):
                raise PermissionError("DuckDB requires SQL text in the sandbox")
            connection = instance if isinstance(instance, duckdb.DuckDBPyConnection) else default_connection
            check_sql(connection, sql)
            return original(instance, *args, **kwargs)
        return guarded

    connection_cls = duckdb.DuckDBPyConnection
    relation_cls = duckdb.DuckDBPyRelation
    for name in ("execute", "executemany", "sql", "query", "from_query"):
        setattr(connection_cls, name, guard_sql(getattr(connection_cls, name)))
    relation_cls.query = guard_sql(relation_cls.query, query_position=1)

    def convert_duckdb_result(original):
        @wraps(original)
        def convert(*args, **kwargs):
            # Native DuckDB imports NumPy and Arrow helpers using the calling Python frame.
            return original(*args, **kwargs)
        return convert

    for cls in (connection_cls, relation_cls):
        for name in ("df", "to_df", "fetchdf", "fetch_df", "fetch_df_chunk", "fetchnumpy", "arrow",
                     "fetch_arrow_reader", "fetch_arrow_table", "fetch_record_batch", "to_arrow_table",
                     "to_arrow_reader", "pl", "tf", "torch"):
            if hasattr(cls, name):
                setattr(cls, name, convert_duckdb_result(getattr(cls, name)))

    for cls, names, write in ((connection_cls, ("read_csv", "read_json", "read_parquet", "from_csv_auto", "from_parquet"), False),
                              (relation_cls, ("write_csv", "to_csv", "write_parquet", "to_parquet"), True)):
        for name in names:
            setattr(cls, name, guard_io(getattr(cls, name), write=write, position=1,
                                       keywords=("file_glob", "file_name", "path", "file", "path_or_buffer"),
                                       canonicalize=True))
    for name in ("execute", "executemany", "sql", "query", "from_query", "read_csv", "read_json", "read_parquet",
                 "from_csv_auto", "from_parquet"):
        setattr(duckdb, name, getattr(default_connection, name))
    duckdb.write_csv = lambda relation, *args, **kwargs: relation.write_csv(*args, **kwargs)
    duckdb.query_df = lambda frame, alias, query: default_connection.from_df(frame).query(alias, query)
    for name in ("df", "fetchdf", "fetch_df", "fetch_df_chunk", "fetchnumpy", "arrow", "fetch_arrow_table",
                 "fetch_record_batch", "to_arrow_table", "to_arrow_reader", "pl", "tf", "torch"):
        if hasattr(duckdb, name) and hasattr(default_connection, name):
            setattr(duckdb, name, getattr(default_connection, name))

    def clean(value, allow_dict=False):
        if value is None or value is pd.NA or value is pd.NaT:
            return None
        if isinstance(value, np.datetime64):
            return None if np.isnat(value) else pd.Timestamp(value).isoformat()
        if isinstance(value, np.timedelta64):
            return None if np.isnat(value) else pd.Timedelta(value).isoformat()
        if isinstance(value, pd.Timedelta):
            return value.isoformat()
        if isinstance(value, np.floating):
            value = float(value)
        if isinstance(value, np.generic):
            value = value.item()
        if isinstance(value, Decimal):
            value = float(value) if value.is_finite() else None
            if value is None:
                return None
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        if isinstance(value, (bool, int, str)):
            return value
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, np.ndarray) and value.ndim == 0:
            return clean(value[()])
        if isinstance(value, (list, tuple, np.ndarray, pd.Series, pd.Index)):
            return [clean(item) for item in value]
        if allow_dict and isinstance(value, dict) and all(isinstance(key, str) for key in value):
            return {key: clean(item) for key, item in value.items()}
        raise TypeError(f"unsupported computed value: {type(value).__name__}")

    def save_values(values):
        if not isinstance(values, dict) or not all(isinstance(key, str) for key in values):
            raise TypeError("save_values requires a dict with string keys")
        cleaned = {key: clean(value, allow_dict=key == "_units") for key, value in values.items()}
        (output / "computed_values.json").write_text(json.dumps(cleaned, ensure_ascii=False, allow_nan=False),
                                                      encoding="utf-8")

    def save_chart(fig=None):
        (plt.gcf() if fig is None else fig).savefig(output / "chart.png", dpi=150, bbox_inches="tight")

    real_import = builtins.__import__
    # Compiled library code borrows the analysis code's builtins for its own lazy imports (pandas'
    # Timestamp.strftime runs `import time`) and cannot be told apart from a direct call. These harmless modules
    # pass at run time only; the static check still refuses them in the analysis code, and the timeout bounds sleep.
    library_lazy = frozenset({"time"})

    def restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
        name = str.__str__(name) if isinstance(name, str) else None
        if type(level) is not int or level != 0 or (name not in allowed_modules and name not in library_lazy):
            raise PermissionError(f"import of {name!r} is disabled in the sandbox")
        names = tuple(str.__str__(item) if isinstance(item, str) else "" for item in fromlist or ())
        if any(not item.isidentifier() or item.startswith("_") or item in forbidden_attributes for item in names):
            raise PermissionError(f"import from {name!r} uses a forbidden name")
        return real_import(name, globals, locals, names, level)

    analysis_builtins = {name: value for name, value in vars(builtins).items() if name not in forbidden_names}
    analysis_builtins["__import__"] = restricted_import
    analysis_builtins["open"] = guard_open(builtins.open)
    real_type = builtins.type

    def type_of(obj, *rest):
        """type(x) only: the 3-argument form (and metaclasses) would build classes with dunder methods from
        computed names, which the static check cannot see."""
        if rest:
            raise PermissionError("creating classes with type() is disabled in the sandbox; use a class statement")
        kind = real_type(obj)
        if issubclass(kind, real_type):
            raise PermissionError("metaclasses are disabled in the sandbox")
        return kind

    analysis_builtins["type"] = type_of
    sys.addaudithook(audit)
    facts = {fact["key"]: fact for fact in json.loads(facts_path.read_text(encoding="utf-8"))} if facts_path.exists() else {}
    namespace = {"__name__": "__main__", "__builtins__": analysis_builtins,
                 "DATA_DIR": data, "OUTPUT_DIR": output, "FACTS": facts,
                 "save_values": save_values, "save_chart": save_chart,
                 # allowed modules under their usual names, so a forgotten import does not cost a repair
                 "pd": pd, "np": np, "plt": plt, "re": re, "math": math, "json": json}
    exec(compile(source, "analysis.py", "exec"), namespace)


def _seccomp_program(machine, pid):
    """The Linux kernel filter of a run as classic BPF instructions (code, jt, jf, k). Self-contained: the runner
    gets a copy. `pid` is the run's own process, the only one its signals and resource limits may reach."""
    load, jeq, jge, jset, ret = 0x20, 0x15, 0x35, 0x45, 0x06     # BPF_LD|W|ABS, BPF_JMP|JEQ|K, JGE, JSET, BPF_RET|K
    allow, stop = 0x7FFF0000, 0x80000000                         # SECCOMP_RET_ALLOW, SECCOMP_RET_KILL_PROCESS
    refuse, absent = 0x00050000 | 1, 0x00050000 | 38              # SECCOMP_RET_ERRNO with EPERM, with ENOSYS
    # Numbers every architecture shares (Linux 5.1 and later)
    newer = dict(pidfd_send_signal=424, io_uring_setup=425, io_uring_enter=426, io_uring_register=427,
                 open_tree=428, move_mount=429, fsopen=430, fsconfig=431, fsmount=432, fspick=433, pidfd_open=434,
                 pidfd_getfd=438, process_madvise=440, mount_setattr=442)
    if machine == "x86_64":
        arch, x32 = 0xC000003E, True
        calls = dict(socket=41, socketpair=53, clone=56, kill=62, rt_sigqueueinfo=129, sched_setaffinity=203,
                     tgkill=234, rt_tgsigqueueinfo=297, prlimit64=302)
        refused = dict(fork=57, vfork=58, execve=59, ptrace=101, pivot_root=155, chroot=161, mount=165, umount2=166,
                       tkill=200, add_key=248, request_key=249, keyctl=250, unshare=272, perf_event_open=298, setns=308,
                       process_vm_readv=310, process_vm_writev=311, kcmp=312, bpf=321, execveat=322, userfaultfd=323)
    elif machine in ("aarch64", "arm64"):
        arch, x32 = 0xC00000B7, False
        calls = dict(socket=198, socketpair=199, clone=220, kill=129, rt_sigqueueinfo=138, sched_setaffinity=122,
                     tgkill=131, rt_tgsigqueueinfo=240, prlimit64=261)
        refused = dict(umount2=39, mount=40, pivot_root=41, chroot=51, unshare=97, ptrace=117, tkill=130, add_key=217,
                       request_key=218, keyctl=219, execve=221, perf_event_open=241, setns=268, process_vm_readv=270,
                       process_vm_writev=271, kcmp=272, bpf=280, execveat=281, userfaultfd=282)
    else:
        raise OSError(f"the sandbox's kernel filter knows x86_64 and aarch64, not {machine}: run the app in a container "
                      "that can reach only the model service and set ANALYST_SANDBOX_ISOLATION=external")
    first = 16                                       # seccomp_data.args[0], its low 32 bits (little-endian)
    program = [(load, 0, 0, 4), (jeq, 1, 0, arch), (ret, 0, 0, stop),     # another ABI (32-bit calls): stop
               (load, 0, 0, 0)]                                           # the system call number
    if x32:
        program += [(jge, 0, 1, 0x40000000), (ret, 0, 0, stop)]
    for name in ("socket", "socketpair"):            # local Unix sockets only (AF_UNIX = 1): no network of any kind
        program += [(jeq, 0, 4, calls[name]), (load, 0, 0, first), (jeq, 0, 1, 1), (ret, 0, 0, allow),
                    (ret, 0, 0, refuse)]
    # Threads only (CLONE_THREAD), no new process. clone3 keeps its flags in memory a filter cannot read: it reports
    # itself missing, and the C library falls back to clone.
    program += [(jeq, 0, 4, calls["clone"]), (load, 0, 0, first), (jset, 0, 1, 0x10000), (ret, 0, 0, allow),
                (ret, 0, 0, refuse), (jeq, 0, 1, 435), (ret, 0, 0, absent)]
    for name in ("kill", "tgkill", "rt_sigqueueinfo", "rt_tgsigqueueinfo", "prlimit64", "sched_setaffinity"):
        # the run itself only: 0 (itself, or its own process group) or its pid
        program += [(jeq, 0, 5, calls[name]), (load, 0, 0, first), (jeq, 2, 0, 0), (jeq, 1, 0, pid),
                    (ret, 0, 0, refuse), (ret, 0, 0, allow)]
    for number in sorted({**refused, **newer}.values()):
        program += [(jeq, 0, 1, number), (ret, 0, 0, refuse)]
    return program + [(ret, 0, 0, allow)]


def _install_kernel_filter():
    """Make this process non-dumpable and install _seccomp_program for it and every thread it starts. Self-contained:
    the runner calls it first, before any library that starts threads is loaded and before any analysis code."""
    import ctypes
    import os

    class Instruction(ctypes.Structure):
        _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte), ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint32)]

    class Program(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(Instruction))]

    rules = _seccomp_program(os.uname().machine, os.getpid())
    program = Program(len(rules), (Instruction * len(rules))(*rules))
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    prctl.restype = ctypes.c_int
    # PR_SET_DUMPABLE 0: another run cannot open this one's memory through /proc. PR_SET_NO_NEW_PRIVS 1: required to
    # install a filter without privileges. PR_SET_SECCOMP with SECCOMP_MODE_FILTER. A filter cannot be removed.
    for option, value, address in ((4, 0, 0), (38, 1, 0), (22, 2, ctypes.addressof(program))):
        if prctl(option, value, address, 0, 0) != 0:
            number = ctypes.get_errno()
            raise OSError(number, f"the sandbox's kernel filter could not be set up (prctl {option}): "
                                  f"{os.strerror(number)}")


def _protect_server() -> None:
    """Linux: make the app's process non-dumpable before it starts a run. Its /proc/<pid>/environ and /proc/<pid>/mem,
    where the API key is, then stay closed to the run, although both run as the same user."""
    import ctypes
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    prctl.restype = ctypes.c_int
    if prctl(4, 0, 0, 0, 0) != 0:                     # PR_SET_DUMPABLE
        number = ctypes.get_errno()
        raise OSError(number, f"the app could not close its /proc entries to the sandbox: {os.strerror(number)}")


def _environment(data_dir: Path, output_dir: Path, cache_dir: Path | None) -> dict[str, str]:
    temp = output_dir / "tmp"
    temp.mkdir(exist_ok=True)
    mpl = cache_dir.resolve() if cache_dir is not None else output_dir / ".mpl"
    mpl.mkdir(parents=True, exist_ok=True)
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    env.update(TEMP=str(temp), TMP=str(temp), DATA_DIR=str(data_dir), OUTPUT_DIR=str(output_dir),
               MPLBACKEND="Agg", MPLCONFIGDIR=str(mpl), PYTHONIOENCODING="utf-8",
               HTTP_PROXY="", HTTPS_PROXY="", http_proxy="", https_proxy="", NO_PROXY="*")
    if os.name != "nt":
        # The address-space cap (see _run_analysis) must not depend on the number of cores: glibc keeps up to eight
        # malloc arenas per core and OpenBLAS a buffer per thread, each reserving address space. PyArrow sizes its CPU
        # pool from OMP_NUM_THREADS too (1 here, measured); its IO pool is a fixed 8 threads. DuckDB: see connect().
        env.update(MALLOC_ARENA_MAX="2", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    return env


def _create_windows_job():
    """A Job Object that allows one process, caps memory at 3 GiB and kills the process when it is closed."""
    import ctypes
    from ctypes import wintypes

    class BasicLimitInformation(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimitInformation), ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    for api, arguments in (
        (kernel.SetInformationJobObject, (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)),
        (kernel.AssignProcessToJobObject, (wintypes.HANDLE, wintypes.HANDLE)),
        (kernel.TerminateJobObject, (wintypes.HANDLE, wintypes.UINT)),
        (kernel.CloseHandle, (wintypes.HANDLE,)),
    ):
        api.argtypes = arguments
        api.restype = wintypes.BOOL

    limits = ExtendedLimitInformation()
    JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
    JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
    JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    limits.BasicLimitInformation.LimitFlags = (
        JOB_OBJECT_LIMIT_ACTIVE_PROCESS | JOB_OBJECT_LIMIT_JOB_MEMORY
        | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    limits.BasicLimitInformation.ActiveProcessLimit = 1
    limits.JobMemoryLimit = 3 * 1024**3
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    job_object_extended_limit_information, job_object_basic_ui_restrictions = 9, 4
    ui_restrictions = wintypes.DWORD(0xFF)      # handles, clipboard, system parameters, display, atoms, desktop, exit
    for information, value, size in ((job_object_extended_limit_information, ctypes.byref(limits),
                                      ctypes.sizeof(limits)),
                                     (job_object_basic_ui_restrictions, ctypes.byref(ui_restrictions), 4)):
        if not kernel.SetInformationJobObject(job, information, value, size):
            error = ctypes.WinError(ctypes.get_last_error())
            kernel.CloseHandle(job)
            raise error
    return kernel, job


def _run_in_windows_job(command, *, timeout, **options) -> int:
    import ctypes
    from ctypes import wintypes

    kernel, job = _create_windows_job()
    resume = ctypes.WinDLL("ntdll").NtResumeProcess
    resume.argtypes = (wintypes.HANDLE,)
    resume.restype = ctypes.c_long  # NTSTATUS
    process = None
    assigned = False
    try:
        create_suspended = 0x00000004
        process = subprocess.Popen(command, creationflags=create_suspended, **options)
        handle = int(process._handle)  # CPython's handle to the suspended process.
        if not kernel.AssignProcessToJobObject(job, handle):
            raise ctypes.WinError(ctypes.get_last_error())
        assigned = True
        status = resume(handle)
        if status < 0:
            raise OSError(f"NtResumeProcess failed with NTSTATUS 0x{status & 0xffffffff:08x}")
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            kernel.TerminateJobObject(job, 1)
            raise
    finally:
        kernel.CloseHandle(job)
        if process is not None and process.returncode is None:
            if not assigned:
                process.kill()
            process.wait()


APPCONTAINER_PREFIX = "agentic-analyst-run-"        # one profile per run, deleted when the run ends
OLD_APPCONTAINER_NAME = "agentic-analyst-sandbox"     # the shared profile of earlier versions: removed on first use
RUNTIME_CAPABILITY = "agenticAnalystRuntime"          # a custom capability: no Windows rights, only the grant to read
                                                      # the Python installation, so no run has to grant it again
STALE_PROFILE_SECONDS = 3600                          # profiles left by a crashed parent are deleted after an hour
_setup_lock = threading.Lock()
_runtime_capability: tuple[object, str] | None = None  # (SID pointer, SID text), derived once per process
_prepared_roots: set[str] = set()                      # Python installation folders the capability may read
_swept = False


def _system() -> str:
    return "windows" if os.name == "nt" else "linux" if sys.platform.startswith("linux") else sys.platform


def isolation() -> str:
    """The OS boundary around the sandbox (ANALYST_SANDBOX_ISOLATION).
    Windows: 'appcontainer' (default): a fresh AppContainer per run with no network capability, so Windows itself
        refuses network access and every file that is not granted to that run (the Python installation, DATA_DIR
        read-only, OUTPUT_DIR), inside the Job Object. A failure to set it up stops the run; it never falls back.
        'job': the Job Object and the Python guards only.
    Linux: 'seccomp' (default): each run installs a kernel filter (_seccomp_program) and the app closes its /proc
        entries to it; a failure to set either up stops the run. 'external': no boundary of our own, as below.
    Elsewhere there is no OS boundary of our own: the operator must run the app in a container or VM that can reach
        only the model service (with a local model, nothing outside it) and say so with 'external'; without it every
        run stops."""
    value = os.environ.get("ANALYST_SANDBOX_ISOLATION", "").strip().lower()
    system = _system()
    if system == "windows":
        value = value or "appcontainer"
        if value not in ("appcontainer", "job"):
            raise ValueError(f"ANALYST_SANDBOX_ISOLATION must be 'appcontainer' or 'job', not {value!r}")
        return value
    if system == "linux":
        value = value or "seccomp"
        if value not in ("seccomp", "external"):
            raise ValueError(f"ANALYST_SANDBOX_ISOLATION must be 'seccomp' or 'external' on Linux, not {value!r}")
        return value
    if value != "external":
        raise OSError("on this system the sandbox has no OS boundary of its own: run the app in a container or VM "
                      "that can reach only the model service, and set ANALYST_SANDBOX_ISOLATION=external")
    return value


def _icacls(path, *arguments) -> str:
    # by its full path: a bare "icacls" depends on the caller's PATH
    icacls = Path(os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows") / "System32" / "icacls.exe"
    done = subprocess.run([str(icacls), str(path), *arguments], capture_output=True, text=True, errors="replace",
                          creationflags=0x08000000)    # CREATE_NO_WINDOW
    if done.returncode:
        raise OSError(f"icacls {path} {' '.join(arguments)} failed: {(done.stdout + done.stderr).strip()[-300:]}")
    return done.stdout


def _win32():
    """ctypes bindings for the AppContainer helpers."""
    import ctypes
    from ctypes import wintypes

    userenv = ctypes.WinDLL("userenv")
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernelbase = ctypes.WinDLL("kernelbase", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32")
    sid_out = ctypes.POINTER(ctypes.c_void_p)
    userenv.CreateAppContainerProfile.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                                  ctypes.c_void_p, wintypes.DWORD, sid_out)
    userenv.CreateAppContainerProfile.restype = ctypes.c_long
    userenv.DeleteAppContainerProfile.argtypes = (wintypes.LPCWSTR,)
    userenv.DeleteAppContainerProfile.restype = ctypes.c_long
    userenv.DeriveAppContainerSidFromAppContainerName.argtypes = (wintypes.LPCWSTR, sid_out)
    userenv.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long
    advapi.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL
    advapi.FreeSid.argtypes = (ctypes.c_void_p,)
    advapi.GetNamedSecurityInfoW.argtypes = (wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                             ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, sid_out)
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = (
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), ctypes.c_void_p)
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
    kernelbase.DeriveCapabilitySidsFromName.argtypes = (
        wintypes.LPCWSTR, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)), ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)), ctypes.POINTER(wintypes.DWORD))
    kernelbase.DeriveCapabilitySidsFromName.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel.LocalFree.restype = ctypes.c_void_p
    return ctypes, wintypes, userenv, advapi, kernelbase, kernel


def _sid_text(sid) -> str:
    ctypes, wintypes, _, advapi, _, kernel = _win32()
    text = wintypes.LPWSTR()
    if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return text.value
    finally:
        kernel.LocalFree(text)


def _runtime_capability_sid() -> tuple[object, str]:
    """The custom capability every run's container carries. It gives no Windows rights (network and the like are
    other, well-known capabilities); the Python installation is granted to it once, so no run needs that grant."""
    global _runtime_capability
    if _runtime_capability is None:
        ctypes, wintypes, _, _, kernelbase, kernel = _win32()
        groups, group_count = ctypes.POINTER(ctypes.c_void_p)(), wintypes.DWORD()
        sids, sid_count = ctypes.POINTER(ctypes.c_void_p)(), wintypes.DWORD()
        if not kernelbase.DeriveCapabilitySidsFromName(RUNTIME_CAPABILITY, ctypes.byref(groups),
                                                       ctypes.byref(group_count), ctypes.byref(sids),
                                                       ctypes.byref(sid_count)):
            raise ctypes.WinError(ctypes.get_last_error())
        for index in range(group_count.value):
            kernel.LocalFree(groups[index])
        kernel.LocalFree(ctypes.cast(groups, ctypes.c_void_p))
        if sid_count.value < 1:
            raise OSError("Windows derived no capability SID")
        sid = ctypes.c_void_p(sids[0])          # kept for the life of the process
        for index in range(1, sid_count.value):
            kernel.LocalFree(sids[index])
        kernel.LocalFree(ctypes.cast(sids, ctypes.c_void_p))
        _runtime_capability = (sid, _sid_text(sid))
    return _runtime_capability


_SDDL_ACE = re.compile(r"\((A);([^;]*);([^;]*);[^;]*;[^;]*;([^)]*)\)")


def _sddl(root: str) -> str:
    """The access list of `root` as SDDL, whose SIDs and rights do not depend on the Windows display language."""
    ctypes, wintypes, _, advapi, _, kernel = _win32()
    descriptor = ctypes.c_void_p()
    dacl_security_information, se_file_object = 0x4, 1
    if advapi.GetNamedSecurityInfoW(root, se_file_object, dacl_security_information, None, None, None, None,
                                    ctypes.byref(descriptor)):
        raise OSError(f"could not read the permissions of {root}")
    text = wintypes.LPWSTR()
    try:
        if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, dacl_security_information,
                                                                          ctypes.byref(text), None):
            raise ctypes.WinError(ctypes.get_last_error())
        sddl = text.value
    finally:
        kernel.LocalFree(descriptor)
        if text:
            kernel.LocalFree(text)
    return sddl


def _readable_by(root: str, sids: tuple[str, ...]) -> bool:
    """Whether an allow entry on `root` itself (not only on its children) lets one of `sids` read and execute it
    ("AC" is ALL APPLICATION PACKAGES)."""
    read_execute = 0x1200A9
    for _, flags, rights, sid in _SDDL_ACE.findall(_sddl(root)):
        if sid not in sids or "IO" in flags:
            continue
        if rights.startswith("0x"):
            if int(rights, 16) & read_execute == read_execute:
                return True
        elif "FA" in rights or "GA" in rights or ("FR" in rights and "FX" in rights) or \
                ("GR" in rights and ("GX" in rights or "GE" in rights)):
            return True
    return False


def _prepare_installation(capability_text: str) -> None:
    """Let every run's container read the Python installation and the venv. The grant goes to the runtime
    capability, once per machine (a venv grant takes a few seconds), and is left in place."""
    for root in dict.fromkeys((sys.base_prefix, sys.prefix)):
        if root in _prepared_roots:
            continue
        if not _readable_by(root, ("AC", capability_text)):
            _icacls(root, "/grant", f"*{capability_text}:(OI)(CI)(RX)", "/Q")
        _prepared_roots.add(root)


def _delete_profile(name: str) -> None:
    _, _, userenv, _, _, _ = _win32()
    result = userenv.DeleteAppContainerProfile(name)
    if result not in (0, -2147024894, -2147024893):      # S_OK, or it is already gone (file / path not found)
        raise OSError(f"could not delete the AppContainer profile {name} (HRESULT 0x{result & 0xffffffff:08x})")


def _sweep_profiles() -> None:
    """Delete profiles that no run uses any more: the shared one of earlier versions (and its grants on the Python
    installation), and per-run profiles a crashed parent left behind more than an hour ago."""
    global _swept
    if _swept:
        return
    log = logging.getLogger(__name__)
    ctypes, _, userenv, advapi, _, _ = _win32()
    old = ctypes.c_void_p()
    if userenv.DeriveAppContainerSidFromAppContainerName(OLD_APPCONTAINER_NAME, ctypes.byref(old)) == 0:
        try:
            old_text = _sid_text(old)
        finally:
            advapi.FreeSid(old)
        for root in dict.fromkeys((sys.base_prefix, sys.prefix)):
            try:
                if old_text in _sddl(root):          # a removal walks the whole tree: only when there is one
                    _icacls(root, "/remove:g", f"*{old_text}", "/Q")
            except OSError as exc:
                log.warning("could not remove the old sandbox profile's grant on %s: %s", root, exc)
    names = [OLD_APPCONTAINER_NAME]
    local = os.environ.get("LOCALAPPDATA")
    packages = Path(local) / "Packages" if local else None
    if packages is not None and packages.is_dir():
        now = time.time()
        for profile in packages.glob(APPCONTAINER_PREFIX + "*"):
            try:
                if now - profile.stat().st_mtime > STALE_PROFILE_SECONDS:
                    names.append(profile.name)
            except OSError:              # another process deleted its own profile meanwhile
                continue
    for name in names:
        try:
            _delete_profile(name)
        except OSError as exc:
            log.warning("%s", exc)
    _swept = True


def _create_profile() -> tuple[str, object, str]:
    """A new AppContainer profile for one run: (name, SID pointer, SID text). No other run shares its SID."""
    ctypes, _, userenv, advapi, _, _ = _win32()
    name = APPCONTAINER_PREFIX + uuid.uuid4().hex[:24]
    sid = ctypes.c_void_p()
    result = userenv.CreateAppContainerProfile(name, name, "Agentic Analyst offline analysis run", None, 0,
                                               ctypes.byref(sid))
    if result != 0:
        raise OSError(f"could not create the sandbox AppContainer (HRESULT 0x{result & 0xffffffff:08x})")
    try:
        return name, sid, _sid_text(sid)
    except OSError:
        advapi.FreeSid(sid)
        _delete_profile(name)
        raise


def _run_in_appcontainer(command, *, timeout, env, cwd, stdout, stderr, stdin=None, executable=None) -> int:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class StartupInfo(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                    ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                    ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                    ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                    ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                    ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]

    class StartupInfoEx(ctypes.Structure):
        _fields_ = [("StartupInfo", StartupInfo), ("lpAttributeList", ctypes.c_void_p)]

    class ProcessInformation(ctypes.Structure):
        _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                    ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]

    class SecurityCapabilities(ctypes.Structure):
        _fields_ = [("AppContainerSid", ctypes.c_void_p), ("Capabilities", ctypes.c_void_p),
                    ("CapabilityCount", wintypes.DWORD), ("Reserved", wintypes.DWORD)]

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.InitializeProcThreadAttributeList.argtypes = (ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                                         ctypes.POINTER(ctypes.c_size_t))
    kernel.InitializeProcThreadAttributeList.restype = wintypes.BOOL
    kernel.UpdateProcThreadAttribute.argtypes = (ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                                 ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p)
    kernel.UpdateProcThreadAttribute.restype = wintypes.BOOL
    kernel.DeleteProcThreadAttributeList.argtypes = (ctypes.c_void_p,)
    kernel.CreateProcessW.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                      wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                      ctypes.POINTER(StartupInfoEx), ctypes.POINTER(ProcessInformation))
    kernel.CreateProcessW.restype = wintypes.BOOL
    kernel.ResumeThread.argtypes = (wintypes.HANDLE,)
    kernel.ResumeThread.restype = wintypes.DWORD
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

    try:
        with _setup_lock:
            capability, capability_text = _runtime_capability_sid()
            _prepare_installation(capability_text)
            _sweep_profiles()
        profile, sid, sid_text = _create_profile()
    except OSError as exc:
        raise OSError(f"AppContainer setup failed ({exc})") from exc
    env = dict(env)
    if "LOCALAPPDATA" in os.environ:     # Windows needs it to place the container's own TEMP (the runner drops it)
        env["LOCALAPPDATA"] = os.environ["LOCALAPPDATA"]
    granted = [(Path(env["DATA_DIR"]), "(RX)"), (Path(env["OUTPUT_DIR"]), "(M)")]
    cache = Path(env["MPLCONFIGDIR"])
    if not cache.is_relative_to(Path(env["OUTPUT_DIR"])):
        granted.append((cache, "(M)"))          # the run's font cache, shared by its attempts
    kernel_job = job = null = None
    process = ProcessInformation()
    started = False
    step = "creating the Job Object"
    try:
        kernel_job, job = _create_windows_job()
        null = open(os.devnull, "rb")
        step = "granting the run's folders"
        for path, rights in granted:
            _icacls(path, "/grant", f"*{sid_text}:(OI)(CI){rights}", "/Q")
        step = "starting the AppContainer process"
        error_stream = stdout if stderr == subprocess.STDOUT else stderr
        handles = []
        for stream in (null, stdout, error_stream):
            handle = msvcrt.get_osfhandle(stream.fileno())
            os.set_handle_inheritable(handle, True)
            handles.append(handle)
        size = ctypes.c_size_t()
        kernel.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        if not kernel.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            # only the runtime capability, which Windows attaches no rights to: no network at all
            runtime = SidAndAttributes(capability, 0x00000004)          # SE_GROUP_ENABLED
            capabilities = SecurityCapabilities(sid, ctypes.cast(ctypes.byref(runtime), ctypes.c_void_p), 1, 0)
            handle_list = (wintypes.HANDLE * len(set(handles)))(*dict.fromkeys(handles))
            for attribute, value, size_of in ((0x00020009, ctypes.byref(capabilities), ctypes.sizeof(capabilities)),
                                              (0x00020002, handle_list, ctypes.sizeof(handle_list))):
                if not kernel.UpdateProcThreadAttribute(attributes, 0, attribute, value, size_of, None, None):
                    raise ctypes.WinError(ctypes.get_last_error())
            info = StartupInfoEx()
            info.StartupInfo.cb = ctypes.sizeof(StartupInfoEx)
            info.StartupInfo.dwFlags = 0x00000100                       # STARTF_USESTDHANDLES
            info.StartupInfo.hStdInput, info.StartupInfo.hStdOutput, info.StartupInfo.hStdError = handles
            info.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
            # Windows wants each name once, ignoring case, and the block sorted the same way
            unique = {key.upper(): (key, value) for key, value in env.items()}
            block = "".join(f"{key}={value}\0" for _, (key, value) in sorted(unique.items())) + "\0"
            environment = ctypes.create_unicode_buffer(block, len(block))
            line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
            # EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | CREATE_NO_WINDOW
            flags = 0x00080000 | 0x00000004 | 0x00000400 | 0x08000000
            if not kernel.CreateProcessW(executable or command[0], line, None, None, True, flags, environment,
                                         str(cwd), ctypes.byref(info), ctypes.byref(process)):
                raise ctypes.WinError(ctypes.get_last_error())
            started = True
        finally:
            kernel.DeleteProcThreadAttributeList(attributes)
        step = "running the AppContainer process"
        if not kernel_job.AssignProcessToJobObject(job, process.hProcess):
            kernel.TerminateProcess(process.hProcess, 1)
            raise ctypes.WinError(ctypes.get_last_error())
        kernel.ResumeThread(process.hThread)
        if kernel.WaitForSingleObject(process.hProcess, max(1, int(timeout * 1000))) == 0x00000102:  # WAIT_TIMEOUT
            kernel_job.TerminateJobObject(job, 1)
            kernel.WaitForSingleObject(process.hProcess, 5000)
            raise subprocess.TimeoutExpired(command, timeout)
        code = wintypes.DWORD()
        kernel.GetExitCodeProcess(process.hProcess, ctypes.byref(code))
        return ctypes.c_int32(code.value).value
    except OSError as exc:
        raise OSError(f"{step}: {exc}") from exc
    finally:
        if job:
            kernel_job.CloseHandle(job)      # KILL_ON_JOB_CLOSE ends anything still running
        if started:
            kernel.WaitForSingleObject(process.hProcess, 5000)
            kernel.CloseHandle(process.hThread)
            kernel.CloseHandle(process.hProcess)
        if null is not None:
            null.close()
        # The profile is this run's alone and is deleted with its storage, so a grant left behind names a SID no
        # later run has; still, take them back and say so when that fails.
        log = logging.getLogger(__name__)
        for path, _ in granted:
            try:
                _icacls(path, "/remove:g", f"*{sid_text}", "/Q")
            except OSError as exc:
                log.warning("could not take back the sandbox grant on %s: %s", path, exc)
        try:
            _delete_profile(profile)
        except OSError as exc:
            log.warning("%s", exc)
        _win32()[3].FreeSid(sid)


def _run_process(command, *, timeout, **options) -> int:
    if os.name == "nt":
        # A Windows venv launcher starts a second process. Run its interpreter directly
        # and let CPython locate the same venv through its launcher environment variable.
        if sys.prefix != sys.base_prefix:
            options["executable"] = sys._base_executable
            options["env"]["__PYVENV_LAUNCHER__"] = sys.executable
        if isolation() == "appcontainer":
            return _run_in_appcontainer(command, timeout=timeout, **options)
        return _run_in_windows_job(command, timeout=timeout, **options)

    if isolation() == "seccomp":    # the run filters itself (see execute); the app closes its /proc entries first
        _protect_server()
    with subprocess.Popen(command, start_new_session=True, **options) as process:
        try:
            return process.wait(timeout=timeout)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise


def _tail(stream) -> str:
    # UTF-8 uses up to four bytes per character. Keep enough bytes for 8000 characters
    # even when the first code point at the seek boundary is incomplete.
    size = stream.seek(0, os.SEEK_END)
    stream.seek(max(0, size - (8000 * 4 + 3)))
    return stream.read(8000 * 4 + 3).decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")[-8000:]


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"invalid JSON number: {value}")


def _computed_values(path: Path) -> dict[str, object]:
    limit = 1024 * 1024
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > limit:
            raise ValueError("exceeds the 1 MB size limit")
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError("exceeds the 1 MB size limit")
    try:
        values = json.loads(content.decode("utf-8"), parse_constant=_reject_json_constant)
    except (RecursionError, ValueError) as exc:
        raise ValueError(f"is not valid JSON: {exc}") from exc
    if not isinstance(values, dict):
        raise ValueError("is not a JSON object")
    if not values:
        raise ValueError("is empty")

    def scalar(value):
        return value is None or type(value) in (bool, int, str) or (type(value) is float and math.isfinite(value))

    for key, value in values.items():
        if key == "_units":
            if not isinstance(value, dict) or not all(isinstance(unit, str) for unit in value.values()):
                raise ValueError("'_units' must be an object mapping strings to strings")
            continue
        if key == "_sources" and (not isinstance(value, list) or not all(isinstance(item, str) for item in value)):
            raise ValueError("'_sources' must be a list of strings")
        if isinstance(value, list):
            if len(value) > 1000:
                raise ValueError(f"{key!r} exceeds the 1000-item list limit")
            if not all(scalar(item) for item in value):
                raise ValueError(f"{key!r} must contain only JSON scalars and finite numbers")
        elif not scalar(value):
            raise ValueError(f"{key!r} must be a JSON scalar or a flat list of scalars, with finite numbers")
    return values


def execute(code: str, data_dir: Path, output_dir: Path, *, timeout_sec: float = 30.0,
            cache_dir: Path | None = None) -> SandboxResult:
    output_dir = output_dir.resolve()
    data_dir = data_dir.resolve()
    result = SandboxResult(success=False, code=code, output_dir=str(output_dir))
    problems = validate_code(code)
    if problems:
        result.error = "validation: " + "; ".join(problems)
        return result
    if output_dir.is_relative_to(data_dir) or data_dir.is_relative_to(output_dir):
        result.error = "DATA_DIR and OUTPUT_DIR must be separate directories"
        return result
    if cache_dir is not None:
        cache = cache_dir.resolve()
        if cache.is_relative_to(data_dir) or data_dir.is_relative_to(cache) or output_dir.is_relative_to(cache):
            result.error = "the cache directory must not contain or sit inside DATA_DIR, nor contain OUTPUT_DIR"
            return result

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        if any(output_dir.iterdir()):
            result.error = "OUTPUT_DIR must be empty"
            return result
        with (output_dir / "analysis.py").open("x", encoding="utf-8") as script:
            script.write(code)
        runner = output_dir / "_runner.py"
        arguments = ", ".join(repr(tuple(sorted(items))) for items in (
            ALLOWED_MODULES, _FORBIDDEN_NAMES, _FORBIDDEN_ATTRIBUTES,
        ))
        kernel_filter = ""
        if os.name != "nt" and isolation() == "seccomp":
            kernel_filter = "\n\n".join(inspect.getsource(part) for part in (_seccomp_program, _install_kernel_filter))
            kernel_filter += "\n\n_install_kernel_filter()\n\n\n"
        runner.write_text(kernel_filter + inspect.getsource(_run_analysis)
                          + f"\n_arguments = ({arguments})\n_run_analysis(*_arguments)\n", encoding="utf-8")
        env = _environment(data_dir, output_dir, cache_dir)
    except (OSError, ValueError) as exc:
        result.error = f"sandbox setup failed: {exc}"
        return result

    start = time.perf_counter()
    try:
        with (output_dir / "stdout.txt").open("x+b") as stdout, (output_dir / "stderr.txt").open("x+b") as stderr:
            try:
                returncode = _run_process([sys.executable, "-I", "-X", "utf8", str(runner)], cwd=output_dir,
                                          timeout=timeout_sec, stdin=subprocess.DEVNULL, stdout=stdout,
                                          stderr=stderr, env=env)
            finally:
                result.stdout, result.stderr = _tail(stdout), _tail(stderr)
    except subprocess.TimeoutExpired:
        result.error = f"timeout after {timeout_sec:g} s (the script was stopped)"
        return result
    except OSError as exc:
        result.error = f"sandbox failed to start: {exc}"
        return result
    finally:
        result.duration_sec = time.perf_counter() - start
        chart = output_dir / "chart.png"
        if chart.is_file() and chart.resolve().is_relative_to(output_dir):
            result.chart_path = str(chart)

    values_path = output_dir / "computed_values.json"
    if returncode:
        details = result.stderr.strip().splitlines()
        result.error = f"exit code {returncode}" + (f": {details[-1]}" if details else "")
    elif not values_path.is_file() or not values_path.resolve().is_relative_to(output_dir):
        result.error = "computed_values.json missing"
    else:
        try:
            result.computed_values = _computed_values(values_path)
        except OSError as exc:
            result.error = f"computed_values.json could not be read: {exc}"
        except ValueError as exc:
            result.error = f"computed_values.json {exc}"
        else:
            result.success = True
    return result
