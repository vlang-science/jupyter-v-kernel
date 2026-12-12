# Jupyter kernel for the V programming language

Run [V](https://vlang.io) code in Jupyter notebooks. V is compiled, so the
kernel compiles each cell with the V toolchain and runs the result:
imports and top-level declarations (`fn`, `struct`, `enum`, `const`,
`type`, `interface`) persist across cells, statements run in a generated
`fn main`, and a cell that defines its own `fn main` runs standalone. A
cell that fails to compile is rolled back so the session stays usable.

This is **not** the abandoned `rodabt/jupyter-v-kernel` skeleton (whose
README states it never worked); it is an independent implementation.

## Install

Requires Python 3.9+, a Jupyter installation, and `v` on `PATH`.

```bash
pip install .
python -m jupyter_v_kernel.install            # per-user kernelspec
# or: python -m jupyter_v_kernel.install --sys-prefix
jupyter kernelspec list                       # shows `v`
```

## Usage notes

- Statements just work: `println(1 + 2)`.
- Imports/declarations persist: define a `fn` in one cell, call it later.
- Rich output: print a line `::display::<json mimebundle>` from V to emit
  `display_data`, e.g.
  `println('::display::{"text/html":"<b>hi</b>"}')`.
- Ecosystem modules under `~/.vmodules` (vsl, vtl, vdl, ...) import as
  usual, e.g. `import vsl.stats`.
- `V_JUPYTER_FLAGS` adds compiler flags, `V_JUPYTER_TIMEOUT` sets the
  per-cell timeout in seconds (default 60).

## Security

Like every Jupyter kernel, this executes arbitrary code with your user
privileges. Only open notebooks you trust. It has no relation to the
sandboxed `studio` notebook runtime, which never executes arbitrary code.

## Development

```bash
pip install -e . pytest
python -m jupyter_v_kernel.install
pytest
```

MIT licensed.
