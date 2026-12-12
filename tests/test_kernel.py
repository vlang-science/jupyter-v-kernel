"""End-to-end tests driving the V kernel through jupyter_client.

Requires a working `v` on PATH; skipped otherwise.
"""
import queue
import shutil

import pytest
from jupyter_client.manager import start_new_kernel

pytestmark = pytest.mark.skipif(shutil.which("v") is None, reason="v not on PATH")


@pytest.fixture(scope="module")
def kc():
    km, client = start_new_kernel(kernel_name="v")
    yield client
    client.stop_channels()
    km.shutdown_kernel(now=True)


def run_cell(kc, code, timeout=120):
    msg_id = kc.execute(code)
    outputs, status = [], None
    while True:
        try:
            msg = kc.get_iopub_msg(timeout=timeout)
        except queue.Empty:
            raise AssertionError(f"timeout waiting for cell: {code!r}")
        if msg["parent_header"].get("msg_id") != msg_id:
            continue
        msg_type = msg["msg_type"]
        if msg_type == "status" and msg["content"]["execution_state"] == "idle":
            break
        if msg_type in ("stream", "display_data", "error", "execute_result"):
            outputs.append((msg_type, msg["content"]))
    reply = kc.get_shell_msg(timeout=timeout)
    status = reply["content"]["status"]
    return status, outputs


def stdout_of(outputs):
    return "".join(c.get("text", "") for t, c in outputs if t == "stream" and c.get("name") == "stdout")


def test_statement_cell_is_wrapped(kc):
    status, out = run_cell(kc, "println(1 + 2)")
    assert status == "ok"
    assert stdout_of(out).strip() == "3"


def test_import_and_declaration_persist(kc):
    status, _ = run_cell(kc, "import math\nfn double(x f64) f64 {\n\treturn 2.0 * x\n}")
    assert status == "ok"
    status, out = run_cell(kc, "println(double(math.pi))")
    assert status == "ok"
    assert abs(float(stdout_of(out).strip()) - 6.283185307179586) < 1e-12


def test_full_program_cell(kc):
    status, out = run_cell(kc, "fn main() {\n\tprintln('standalone')\n}")
    assert status == "ok"
    assert stdout_of(out).strip() == "standalone"


def test_compile_error_rolls_back(kc):
    status, _ = run_cell(kc, "fn broken( {\n}")
    assert status == "error"
    # Session still healthy, earlier declaration intact.
    status, out = run_cell(kc, "println(double(21.0))")
    assert status == "ok"
    assert stdout_of(out).strip() == "42.0"


def test_display_data_marker(kc):
    code = "println('::display::{\"text/html\":\"<b>hi</b>\",\"text/plain\":\"hi\"}')"
    status, out = run_cell(kc, code)
    assert status == "ok"
    displays = [c for t, c in out if t == "display_data"]
    assert displays and displays[0]["data"]["text/html"] == "<b>hi</b>"
    assert "::display::" not in stdout_of(out)


def test_vsl_cell(kc):
    # Uses the ecosystem: mean of [1,2,3,4] via vsl.stats.
    code = (
        "import vsl.stats\n"
        "s := stats.summarize([1.0, 2.0, 3.0, 4.0], 1) or { panic(err) }\n"
        "println(s.mean)"
    )
    status, out = run_cell(kc, code)
    assert status == "ok", out
    assert abs(float(stdout_of(out).strip()) - 2.5) < 1e-12
