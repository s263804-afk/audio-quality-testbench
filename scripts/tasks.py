"""One orchestration entry point for Windows, Linux and CI."""

import os
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
PY = sys.executable
PROJECT = "dotnet/AudioRenderer.Tests"
os.environ.update(
    DOTNET_CLI_TELEMETRY_OPTOUT="1",
    DOTNET_GENERATE_ASPNET_CERTIFICATE="false",
    DOTNET_CLI_HOME=str(ROOT / ".cache/dotnet"),
    NUGET_PACKAGES=str(ROOT / ".cache/nuget"),
    PIP_CACHE_DIR=str(ROOT / ".cache/pip"),
    PIP_DISABLE_PIP_VERSION_CHECK="1",
    MPLCONFIGDIR=str(ROOT / ".cache/matplotlib"),
    PYTHONUTF8="1",
)


def step(*cmd, timeout=240, env=None):
    print("+", *cmd, flush=True)
    subprocess.run(cmd, check=True, timeout=timeout, env=env)


def setup():
    if sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix:
        raise RuntimeError("Run setup with a local Python 3.12 venv")
    step("git", "--version")
    step(PY, "-m", "pip", "install", "--only-binary=:all:", "-r", "requirements.lock", timeout=600)
    step(PY, "-m", "pip", "install", "--no-deps", "--no-build-isolation", "-e", ".")
    step(PY, "-m", "pip", "check")
    # Start a new interpreter after installing the editable package.
    step(PY, __file__, "build", timeout=360)


def build():
    from aqt.process import sdk

    dotnet = sdk()
    step(dotnet, "restore", PROJECT, "--locked-mode")
    step(dotnet, "build", PROJECT, "-c", "Release", "--no-restore", "-warnaserror")
    step(PY, "-m", "aqt", "doctor")


def validate_regression(out):
    test = "tests/test_contract.py::test_transparent_pcm"
    for variant, code in (("regressed", 1), ("fixed", 0)):
        report = out / f"{variant}.xml"
        result = subprocess.run(
            check=False,
            args=[PY, "-m", "pytest", "-q", test, f"--junitxml={report}"],
            env={**os.environ, "AQT_CONTRACT_BUILD": variant},
            timeout=90,
        )
        if result.returncode != code:
            raise RuntimeError(f"Unexpected {variant} contract exit {result.returncode}")
        root = ET.parse(report)
        failures = root.findall(".//failure")
        if (
            root.findall(".//error")
            or root.findall(".//skipped")
            or len(root.findall(".//testcase")) != 1
        ):
            raise RuntimeError("Missing or unusable contract case")
        if len(failures) != code or (
            code and "PCM frame delta +4320" not in failures[0].get("message", "")
        ):
            raise RuntimeError("The controlled failure did not have the required audio signature")


def verify():
    from aqt.process import sdk

    out = Path("artifacts") / uuid.uuid4().hex[:12]
    out.mkdir(parents=True)
    step(PY, "-m", "ruff", "format", "--check", "src", "scripts", "tests")
    step(PY, "-m", "ruff", "check", "src", "scripts", "tests")
    step(PY, "-m", "pip", "check")
    step(sdk(), "format", PROJECT, "--no-restore", "--verify-no-changes", "--severity", "warn")
    step(
        sdk(),
        "test",
        PROJECT,
        "-c",
        "Release",
        "--no-restore",
        "--logger",
        "trx;LogFileName=renderer.trx",
        "--results-directory",
        str(out.resolve()),
    )
    step(PY, "-m", "pytest", "-q", f"--junitxml={out / 'pytest.xml'}", timeout=420)
    validate_regression(out)
    step(PY, "scripts/holdout.py")
    step(PY, "scripts/demo.py")
    print("Validated evidence:", out)


if __name__ == "__main__":
    try:
        {
            "setup": setup,
            "build": build,
            "verify": verify,
            "demo": lambda: step(PY, "scripts/demo.py"),
        }[sys.argv[1]]()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        sys.exit(3)
