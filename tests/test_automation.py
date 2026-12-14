"""Milestone 6: run summary, CLI and the weekly workflow file (TDD §11)."""

from pathlib import Path

import yaml

from radar.__main__ import main
from radar.config import ROOT, load_config
from radar.summary import run_summary_markdown
from radar.weeks import Week

W50 = Week.parse("2026-W50")
WORKFLOW = ROOT / ".github" / "workflows" / "weekly.yml"


def _fixture_run(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    assert main(["run", "--fixtures", "-q", "--data-dir", str(data)]) == 0
    return data


def test_summary_from_fixture_run(tmp_path):
    data = _fixture_run(tmp_path)
    md = run_summary_markdown(load_config(), W50, data, site_url="https://example.org/")
    assert md.startswith("## Fintech Radar: 2026-W50")
    assert "✅ complete" in md and "**Report #1:**" in md and "https://example.org/" in md
    for name in ("Revolut", "Wise", "Trade Republic"):
        assert f"| {name} | ✅ ok |" in md
    assert "`gemini-3.5-flash-lite`" in md and "Firecrawl:" in md


def test_summary_without_run_log(tmp_path):
    md = run_summary_markdown(load_config(), W50, tmp_path)
    assert "No run log for 2026-W50" in md


def test_summary_cli_appends(tmp_path):
    data = _fixture_run(tmp_path)
    out = tmp_path / "summary.md"
    out.write_text("earlier step\n", encoding="utf-8")
    assert main(["summary", "--week", "2026-W50", "--data-dir", str(data), "--append", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("earlier step\n## Fintech Radar")


def test_weekly_workflow_shape():
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = wf[True]  # YAML 1.1 reads the key "on" as True
    modes = set(on["workflow_dispatch"]["inputs"]["mode"]["options"])
    assert modes == {"weekly", "catchup", "rerun", "backfill"}
    assert wf["permissions"] == {"contents": "write", "pages": "write", "id-token": "write"}
    assert wf["concurrency"]["cancel-in-progress"] is False
    run_steps = wf["jobs"]["run"]["steps"]
    text = WORKFLOW.read_text(encoding="utf-8")
    # secrets only reach the pipeline step, and user input never goes into a script directly
    secret_steps = [s.get("name") for s in run_steps if "secrets." in str(s)]
    assert secret_steps == ["Run the pipeline"]
    assert "${{ inputs.week }}" not in "".join(str(s.get("run", "")) for s in run_steps)
    assert "python -m radar build-site" in text and "deploy-pages" in text
    assert wf["jobs"]["deploy"]["environment"]["name"] == "github-pages"


def test_weekly_workflow_monday_schedule():
    # M8: the two Monday crons are on, and the MODE expression recognises the catch-up one
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    crons = [c["cron"] for c in wf[True]["schedule"]]
    assert crons == ["0 5 * * 1", "0 11 * * 1"]
    mode = wf["jobs"]["run"]["env"]["MODE"]
    assert f"github.event.schedule == '{crons[1]}' && 'catchup'" in mode
