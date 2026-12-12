"""Install the V kernelspec: python -m jupyter_v_kernel.install [--user]"""

import json
import os
import sys
import tempfile

from jupyter_client.kernelspec import KernelSpecManager

KERNEL_JSON = {
    "argv": [sys.executable, "-m", "jupyter_v_kernel", "-f", "{connection_file}"],
    "display_name": "V",
    "language": "v",
}


def install(user=True, prefix=None):
    ksm = KernelSpecManager()
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "kernel.json"), "w") as f:
            json.dump(KERNEL_JSON, f, indent=2)
        ksm.install_kernel_spec(td, kernel_name="v", user=user, prefix=prefix)
    print("Installed kernelspec 'v' (display name: V)")


if __name__ == "__main__":
    install(user="--sys-prefix" not in sys.argv,
            prefix=sys.prefix if "--sys-prefix" in sys.argv else None)
