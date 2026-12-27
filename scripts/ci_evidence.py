"""Standard-library-only CI allowlist, including when setup failed."""

import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path


def clean_xml(source, target):
    root = ET.parse(source)
    for element in root.iter():
        tag = element.tag.split("}")[-1].lower()
        # VSTest embeds username and hostname together in these two fields.
        if tag == "testrun" and "name" in element.attrib:
            element.set("name", "offline")
        for key in list(element.attrib):
            if key.lower() in {
                "hostname",
                "computername",
                "runuser",
                "codebase",
                "storage",
                "deploymentroot",
                "rundeploymentroot",
                "file",
                "path",
            }:
                element.set(key, "redacted")
            elif key.lower() == "message":
                reason = "See local diagnostics"
                if "PCM frame delta +4320" in element.attrib[key]:
                    reason = "PCM frame delta +4320"
                element.set(key, reason)
        if tag in {
            "failure",
            "error",
            "message",
            "stacktrace",
            "stdout",
            "stderr",
            "system-out",
            "system-err",
            "textmessages",
        }:
            element.text = "Details retained locally"
    root.write(target, encoding="utf-8", xml_declaration=True)


def main():
    out = Path("artifacts/public")
    out.mkdir(parents=True, exist_ok=True)
    for source in Path("artifacts").glob("*/*"):
        if source.parent == out or source.name not in {
            "pytest.xml",
            "renderer.trx",
            "fixed.xml",
            "regressed.xml",
        }:
            continue
        clean_xml(source, out / (source.parent.name + "-" + source.name))
    summary = []
    for path in Path("runs").glob("*/results.json"):
        folder = path.parent
        if not re.fullmatch(r"\d{8}T\d{12}Z_[0-9a-f]{8}", folder.name):
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("errors") or result.get("build_id") not in {
            "reference",
            "regressed",
            "fixed",
        }:
            continue
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("mode") not in {"check", "simulated"}:
            continue
        if not re.fullmatch(
            r"(aqt check --(?:build (reference|fixed|regressed) --scenario short-read|mute 96480 100800)|python scripts/demo.py)",
            manifest["command"],
        ):
            continue
        html = (folder / "report.html").read_text(encoding="utf-8")
        if re.search(r"(?i)([a-z]:[\\/]|/home/|/users/|token=|password=|<script)", html):
            raise ValueError("Unexpected private or active content in the offline demo")
        target = out / folder.name
        target.mkdir(exist_ok=True)
        for name in (
            "report.html",
            "events.csv",
            "figures/overview.png",
            "figures/detail.png",
            "figures/spectrum.png",
        ):
            if (folder / name).is_file():
                (target / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(folder / name, target / name)
        summary.append(
            {"id": folder.name, "decision": result["decision"], "code": result["exit_code"]}
        )
    (out / "diagnostics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
