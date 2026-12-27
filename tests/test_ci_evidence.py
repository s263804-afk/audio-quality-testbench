"""CI output must preserve test outcomes without exposing the workstation."""

import runpy
import xml.etree.ElementTree as ET
from pathlib import Path


def test_ci_evidence_removes_execution_identity(tmp_path):
    module = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/ci_evidence.py"))
    raw, share = tmp_path / "renderer.trx", tmp_path / "public.trx"
    raw.write_text(
        """<TestRun xmlns="urn:trx" name="PRIVATE_USER@PRIVATE_HOST 13:00" runUser="PRIVATE_USER">
          <TestSettings><Deployment runDeploymentRoot="PRIVATE_USER_PRIVATE_HOST"/></TestSettings>
          <Results><UnitTestResult testName="PreservesSamples" computerName="PRIVATE_HOST"
            outcome="Failed"><Output><StdOut>PRIVATE_PATH</StdOut>
            <ErrorInfo><Message>PRIVATE_DEVICE</Message></ErrorInfo></Output>
          </UnitTestResult></Results>
          <ResultSummary><Counters total="1" failed="1"/></ResultSummary>
        </TestRun>""",
        encoding="utf-8",
    )
    module["clean_xml"](raw, share)
    assert "PRIVATE_" not in share.read_text(encoding="utf-8")
    report = ET.parse(share)
    case = report.find(".//{*}UnitTestResult")
    assert case.get("testName") == "PreservesSamples" and case.get("outcome") == "Failed"
    assert report.find(".//{*}Counters").get("failed") == "1"
