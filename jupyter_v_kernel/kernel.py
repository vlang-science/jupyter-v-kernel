"""A Jupyter kernel for the V programming language.

Execution model (compiled language, no REPL in V itself):

- A cell that defines ``fn main`` is compiled and run as-is.
- Otherwise the cell is split into persistent declarations (``import``,
  ``fn``, ``struct``, ``enum``, ``const``, ``type``, ``interface`` blocks,
  tracked by brace depth) and statements. Declarations accumulate in a
  session prelude; statements run inside a generated ``fn main``.
- If compilation fails, the cell's declarations are rolled back so a bad
  cell cannot poison the session.
- Lines of stdout of the form ``::display::<json mimebundle>`` are turned
  into ``display_data`` messages instead of plain stream output, e.g.
  from V: ``println('::display::{"text/html":"<b>hi</b>"}')``.

Extra compiler flags can be passed with the ``V_JUPYTER_FLAGS``
environment variable (shell-split), and the per-cell timeout (seconds)
with ``V_JUPYTER_TIMEOUT`` (default 60).
"""

import json
import os
import shlex
import subprocess
import tempfile

from ipykernel.kernelbase import Kernel

DISPLAY_PREFIX = "::display::"
DECL_STARTERS = (
    "fn ",
    "pub fn ",
    "struct ",
    "pub struct ",
    "enum ",
    "pub enum ",
    "const ",
    "pub const ",
    "type ",
    "pub type ",
    "interface ",
    "pub interface ",
)


def split_cell(code):
    """Split a cell into (imports, declarations, statements)."""
    imports, decls, stmts = [], [], []
    lines = code.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("import "):
            imports.append(stripped)
            i += 1
            continue
        if stripped.startswith(DECL_STARTERS) or stripped.startswith("@["):
            block = [line]
            depth = line.count("{") - line.count("}")
            i += 1
            while depth > 0 and i < len(lines):
                block.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
            decls.extend(block)
            continue
        stmts.append(line)
        i += 1
    return imports, decls, stmts


class VKernel(Kernel):
    implementation = "jupyter_v_kernel"
    implementation_version = "0.1.0"
    language = "v"
    language_info = {
        "name": "v",
        "mimetype": "text/x-v",
        "file_extension": ".v",
    }
    banner = "V kernel — compiled cells via the V toolchain."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            out = subprocess.run(
                ["v", "version"], capture_output=True, text=True, timeout=10
            )
            ver = (out.stdout or out.stderr).strip().split()
            if len(ver) >= 2:
                self.language_info = dict(self.language_info, version=ver[1])
        except Exception:
            pass
        self._workdir = tempfile.mkdtemp(prefix="jupyter-v-")
        self._imports = []
        self._decls = []
        self._timeout = float(os.environ.get("V_JUPYTER_TIMEOUT", "60"))
        self._vflags = shlex.split(os.environ.get("V_JUPYTER_FLAGS", ""))

    # -- helpers ---------------------------------------------------------
    def _stream(self, name, text):
        if text:
            self.send_response(
                self.iopub_socket, "stream", {"name": name, "text": text}
            )

    def _emit_stdout(self, text):
        plain = []
        for line in text.splitlines(keepends=True):
            stripped = line.strip()
            if stripped.startswith(DISPLAY_PREFIX):
                if plain:
                    self._stream("stdout", "".join(plain))
                    plain = []
                try:
                    bundle = json.loads(stripped[len(DISPLAY_PREFIX):])
                    self.send_response(
                        self.iopub_socket,
                        "display_data",
                        {"data": bundle, "metadata": {}},
                    )
                    continue
                except (ValueError, TypeError):
                    pass  # malformed marker: fall through to plain stdout
            plain.append(line)
        if plain:
            self._stream("stdout", "".join(plain))

    def _build_source(self, imports, decls, stmts):
        parts = ["module main", ""]
        seen = set()
        for imp in imports:
            if imp not in seen:
                seen.add(imp)
                parts.append(imp)
        if decls:
            parts.append("")
            parts.extend(decls)
        parts.append("")
        parts.append("fn main() {")
        parts.extend("\t" + s if s.strip() else s for s in stmts)
        parts.append("}")
        return "\n".join(parts) + "\n"

    def _compile_and_run(self, source):
        src = os.path.join(self._workdir, "cell.v")
        exe = os.path.join(self._workdir, "cell")
        with open(src, "w") as f:
            f.write(source)
        build = subprocess.run(
            ["v", *self._vflags, "-o", exe, src],
            capture_output=True,
            text=True,
            timeout=self._timeout,
            cwd=self._workdir,
        )
        if build.returncode != 0:
            return ("compile", build.stdout + build.stderr, "")
        try:
            run = subprocess.run(
                [exe],
                capture_output=True,
                text=True,
                timeout=self._timeout,
                cwd=self._workdir,
            )
            return ("run", run.stdout, run.stderr, run.returncode)
        except subprocess.TimeoutExpired:
            return ("timeout", "", f"cell exceeded {self._timeout:g}s timeout", -1)

    # -- kernel protocol ---------------------------------------------------
    def do_execute(self, code, silent, store_history=True,
                   user_expressions=None, allow_stdin=False):
        base = {
            "status": "ok",
            "execution_count": self.execution_count,
            "payload": [],
            "user_expressions": {},
        }
        if not code.strip():
            return base
        if "fn main" in code:
            source = code if code.lstrip().startswith("module ") else "module main\n\n" + code
            imports_snapshot = None
        else:
            imports, decls, stmts = split_cell(code)
            imports_snapshot = (list(self._imports), list(self._decls))
            self._imports.extend(imports)
            self._decls.extend(decls)
            source = self._build_source(self._imports, self._decls, stmts)
        try:
            result = self._compile_and_run(source)
        except subprocess.TimeoutExpired:
            if imports_snapshot is not None:
                self._imports, self._decls = imports_snapshot
            if not silent:
                self._stream("stderr", "V compilation timed out\n")
            return dict(base, status="error", ename="Timeout",
                        evalue="compilation", traceback=["compilation timed out"])
        if result[0] == "compile":
            if imports_snapshot is not None:
                self._imports, self._decls = imports_snapshot
            err = result[1]
            if not silent:
                self._stream("stderr", err)
            return dict(base, status="error", ename="VCompileError",
                        evalue="compilation failed",
                        traceback=err.splitlines())
        _, stdout, stderr, rc = result
        if not silent:
            self._emit_stdout(stdout)
            self._stream("stderr", stderr)
        if result[0] == "timeout" or rc != 0:
            return dict(base, status="error", ename="VRuntimeError",
                        evalue=f"exit code {rc}",
                        traceback=(stderr or "non-zero exit").splitlines())
        return base

    def do_complete(self, code, cursor_pos):
        return {
            "matches": [],
            "cursor_start": cursor_pos,
            "cursor_end": cursor_pos,
            "metadata": {},
            "status": "ok",
        }

    def do_is_complete(self, code):
        depth = code.count("{") - code.count("}")
        return {"status": "incomplete" if depth > 0 else "complete"}
