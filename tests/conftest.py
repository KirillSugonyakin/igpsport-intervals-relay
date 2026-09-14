"""Offline shell runner shared by Windows/WSL and native Linux tests."""

import os
import re
import shlex
import shutil
import subprocess
import uuid
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def bash_path(path):
    text = str(Path(path).resolve())
    if os.name != "nt":
        return text
    if text.startswith("\\\\wsl.localhost\\") or text.startswith("\\\\wsl$\\"):
        return "/" + "/".join(text.split("\\")[4:])
    if len(text) > 2 and text[1] == ":":
        return "/mnt/" + text[0].lower() + text[2:].replace("\\", "/")
    raise ValueError("unsupported_test_path")


def linux_run(args, *, timeout=10, check=True):
    if os.name == "nt":
        prefix = ["wsl"]
        if os.environ.get("TEST_WSL_DISTRO"):
            prefix += ["-d", os.environ["TEST_WSL_DISTRO"]]
        command = prefix + ["--cd", bash_path(ROOT), "--exec", "bash", "-s"]
        result = subprocess.run(
            command,
            input=(shlex.join(args) + "\n").encode(),
            cwd=ROOT,
            capture_output=True,
            check=check,
            timeout=timeout,
        )
        return subprocess.CompletedProcess(
            result.args,
            result.returncode,
            result.stdout.decode(),
            result.stderr.decode(),
        )
    return subprocess.run(
        args, cwd=ROOT, capture_output=True, text=True, check=check, timeout=timeout
    )


def run_bash(script, *, env, timeout=10):
    exports = " ".join(f"{key}={shlex.quote(value)}" for key, value in env.items())
    command = "env -i " + exports + " bash " + shlex.quote(bash_path(script))
    return linux_run(["bash", "-lc", command], timeout=timeout, check=False)


@pytest.fixture
def workspace_tmp_path():
    path = ROOT / ".test-tmp" / uuid.uuid4().hex
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
