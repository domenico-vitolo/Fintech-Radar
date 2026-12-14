from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from radar.__main__ import main
from radar.config import CONFIG_DIR, load_companies, load_config, load_settings
from radar.models import TOPIC_ORDER
from radar.store import read_json, updates_path, write_json_atomic


def test_real_config_loads():
    cfg = load_config()
    assert len(cfg.companies) == 16
    assert cfg.settings.topics == TOPIC_ORDER
    assert cfg.settings.run.timezone == "Europe/Vienna"
    assert {c.category for c in cfg.companies} == {"neobank", "broker", "platform"}
    assert cfg.company("bitpanda").home_country == "AT"
    assert sum(c.availability == "UK" for c in cfg.companies) == 2  # Monzo, Starling


def _write(tmp_path: Path, name: str, data) -> Path:
    p = tmp_path / name
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return p


def _settings():
    return yaml.safe_load((CONFIG_DIR / "settings.yaml").read_text(encoding="utf-8"))


def _companies():
    return yaml.safe_load((CONFIG_DIR / "companies.yaml").read_text(encoding="utf-8"))


def test_settings_topics_must_match_taxonomy(tmp_path):
    s = _settings()
    s["topics"] = list(reversed(s["topics"]))
    with pytest.raises(ValidationError):
        load_settings(_write(tmp_path, "settings.yaml", s))


def test_settings_need_one_wait_per_retry(tmp_path):
    s = _settings()
    s["limits"]["retries_on_overload"] = 3
    with pytest.raises(ValidationError):
        load_settings(_write(tmp_path, "settings.yaml", s))


@pytest.mark.parametrize(
    "change",
    [
        {"category": "bank"},
        {"availability": "UK-only"},
        {"id": "Trade Republic"},
        {"sources": {"newsroom": {"listing_url": "not a url", "fetch": "firecrawl"}}},
        {"sources": {"newsroom": {"listing_url": None, "fetch": "selenium"}}},
        {"unexpected": True},
    ],
)
def test_bad_company_rejected(tmp_path, change):
    cs = _companies()
    cs[0].update(change)
    with pytest.raises(ValidationError):
        load_companies(_write(tmp_path, "companies.yaml", cs))


def test_duplicate_company_ids_rejected(tmp_path):
    cs = _companies()
    cs[1]["id"] = cs[0]["id"]
    _write(tmp_path, "companies.yaml", cs)
    _write(tmp_path, "settings.yaml", _settings())
    with pytest.raises(ValidationError):
        load_config(tmp_path)


def test_atomic_json_write_and_read(tmp_path):
    p = updates_path("2026-W50", data_dir=tmp_path)
    write_json_atomic(p, [{"title": "Überweisung €"}])
    assert read_json(p) == [{"title": "Überweisung €"}]
    assert list(p.parent.iterdir()) == [p]  # no temp files left behind
    assert read_json(tmp_path / "missing.json", default={}) == {}


def test_cli_check_and_bad_arguments(capsys):
    assert main(["check"]) == 0
    assert "companies OK: 16" in capsys.readouterr().out
    # never a live command here: "backfill" without --fixtures would call Gemini and write data/
    assert main(["backfill", "--weeks", "0"]) == 2
    with pytest.raises(SystemExit):
        main(["run", "--week", "2026-50"])
