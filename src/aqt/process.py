"""The executable is measured as an external process."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DLL = ROOT / "dotnet/AudioRenderer/bin/Release/net10.0/AudioRenderer.dll"


def sdk():
    name = "dotnet.exe" if os.name == "nt" else "dotnet"
    options = [
        Path(os.getenv("DOTNET_ROOT", ".")) / name,
        Path(os.getenv("LOCALAPPDATA", ".")) / "PortfolioTools/dotnet-10.0.404" / name,
        Path(shutil.which("dotnet") or name),
    ]
    for path in options:
        if path.is_file() and (path.resolve().parent / "sdk").is_dir():
            return str(path.resolve())
    raise RuntimeError("Install a .NET 10 SDK or set DOTNET_ROOT for this session.")


def run_child(command, timeout=30):
    import psutil

    p = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL
    )
    try:
        out, err = p.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        try:
            children = psutil.Process(p.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        for child in reversed(children):
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        p.kill()
        p.communicate(timeout=5)
        raise
    if p.returncode:
        raise RuntimeError(f"Child exit {p.returncode}: {err[:512].decode('utf-8', 'replace')}")
    return out.decode("utf-8").strip()


def render(source, output, plan, build="fixed", executable=DLL, timeout=30):
    import json

    from .audio import save_json, sha

    executable = Path(executable).resolve()
    command = [str(executable)]
    if executable.suffix.lower() == ".dll":
        command.insert(0, sdk())
    config = output.with_suffix(".plan.json")
    trace = output.with_suffix(".reads.jsonl")
    if any(path.exists() for path in (output, config, trace)):
        raise FileExistsError("Output, read plan or trace already exists")
    save_json(config, plan)
    plan_digest = sha(config)
    digest = sha(executable)
    identity = json.loads(run_child(command + ["--identity"], timeout))
    if not isinstance(identity, dict) or identity.get("protocol") != 1:
        raise ValueError("Incompatible renderer protocol")
    run_child(
        command
        + [
            "--input",
            str(source),
            "--output",
            str(output),
            "--plan",
            str(config),
            "--trace",
            str(trace),
            "--implementation",
            build,
        ],
        timeout,
    )
    if not output.is_file() or not trace.is_file():
        raise RuntimeError("Renderer omitted output or read trace")
    if sha(config) != plan_digest:
        raise RuntimeError("Renderer modified the input plan")
    if sha(executable) != digest:
        raise RuntimeError("Renderer binary changed during execution")
    return {
        "implementation": build,
        "identity": identity,
        "binary_sha256": digest,
        "plan_sha256": sha(config),
    }
