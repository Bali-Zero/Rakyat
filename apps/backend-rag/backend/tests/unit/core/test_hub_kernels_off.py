"""Loading a model must not download layer code from the Hugging Face Hub (transformers 5.25 and later do by default)."""

import os
import subprocess
import sys


def test_importing_the_package_turns_hub_kernels_off_whatever_the_environment_says() -> None:
    probe = (
        "import backend\n"
        "from transformers.integrations.hub_kernels import _kernels_enabled\n"
        "print(_kernels_enabled())"
    )
    out = subprocess.run(
        [sys.executable, "-c", probe],
        env={**os.environ, "USE_HUB_KERNELS": "1"},
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert out.stdout.strip().splitlines()[-1] == "False"
