"""Verify separate-host bulk recovery without snapshots or silent missing data."""

import csv
from datetime import date
import io
import os
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
import requests

from europe_data import _worldbank, _worldbank_bulk as bulk
from europe_data import _http
from tenacity import wait_none

YEAR = date.today().year - 1
INDICATOR = "NY.GDP.PCAP.KD"


def archive(source=2, defect=None, latest=YEAR):
    fields = [*bulk.FIELDS, str(latest - 1), str(latest)]
    data = io.StringIO()
    writer = csv.DictWriter(data, fieldnames=fields)
    writer.writeheader()
    row = {
        "Country Name": "United Kingdom", "Country Code": "GBR",
        "Indicator Name": "GDP", "Indicator Code": INDICATOR,
        str(latest - 1): "42", str(latest): "43",
    }
    if defect == "nonfinite":
        row[str(YEAR)] = "nan"
    if defect == "missing":
        row["Country Code"] = "USA"
    writer.writerow(row)
    if defect == "duplicate":
        writer.writerow(row)
    result = io.BytesIO()
    with ZipFile(result, "w") as zipped:
        zipped.writestr(bulk.ARCHIVES[source][1], data.getvalue())
    return result.getvalue()


def prepare(monkeypatch, tmp_path, source=2, defect=None):
    monkeypatch.setattr(bulk, "get_bytes", lambda *a, **k: archive(source, defect))
    bulk.prepare(tmp_path, source, {INDICATOR})
    monkeypatch.setenv(bulk.ENV, str(tmp_path))


@pytest.mark.parametrize("source", [2, 3])
def test_fresh_bulk_serves_exact_requested_database_countries_and_years_without_api(
    monkeypatch, tmp_path, source,
):
    prepare(monkeypatch, tmp_path, source)
    download = Mock(side_effect=AssertionError("API should not be required"))
    rows = _worldbank.observations(INDICATOR, ["GBR"], YEAR, YEAR, source=source, download=download)
    assert [(row["countryiso3code"], row["date"], row["value"]) for row in rows] == [
        ("GBR", str(YEAR), 43),
    ]
    download.assert_not_called()


@pytest.mark.parametrize("defect", ["nonfinite", "missing", "duplicate"])
def test_invalid_bulk_profiles_use_live_api_without_returning_partial_bulk_rows(
    monkeypatch, tmp_path, defect,
):
    prepare(monkeypatch, tmp_path, defect=defect)
    download = Mock(return_value=[{"pages": 1}, [{"date": str(YEAR), "value": 99}]])
    assert _worldbank.observations(INDICATOR, ["GBR"], YEAR - 1, YEAR, download=download) == [
        {"date": str(YEAR), "value": 99},
    ]
    download.assert_called_once()


@pytest.mark.parametrize("source", [2, 3])
def test_pending_annual_release_keeps_history_available(monkeypatch, tmp_path, source):
    monkeypatch.setattr(bulk, "get_bytes", lambda *a, **k: archive(source, latest=YEAR - 1))
    bulk.prepare(tmp_path, source, {INDICATOR})
    monkeypatch.setenv(bulk.ENV, str(tmp_path))
    download = Mock(side_effect=AssertionError("history should come from the live archive"))
    rows = _worldbank.observations(
        INDICATOR, ["GBR"], YEAR - 2, YEAR + 1, source=source, download=download,
    )
    assert [int(row["date"]) for row in rows] == [YEAR - 2, YEAR - 1]
    assert bulk.observations(INDICATOR, ["GBR"], YEAR, YEAR, source) is None


def test_bulk_rejects_two_missing_annual_releases(monkeypatch, tmp_path):
    monkeypatch.setattr(bulk, "get_bytes", lambda *a, **k: archive(latest=YEAR - 2))
    with pytest.raises(ValueError, match="missing recent years"):
        bulk.prepare(tmp_path, 2, {INDICATOR})


def test_bulk_preparation_never_installs_a_partial_indicator_set(monkeypatch, tmp_path):
    monkeypatch.setattr(bulk, "get_bytes", lambda *a, **k: archive())
    with pytest.raises(ValueError, match="lacks indicators"):
        bulk.prepare(tmp_path, 2, {INDICATOR, "MISSING"})
    assert not (tmp_path / "2").exists()


def test_missing_historical_year_column_cannot_silently_truncate_a_query(monkeypatch, tmp_path):
    prepare(monkeypatch, tmp_path)
    path = tmp_path / "2" / f"{INDICATOR}.csv"
    text = path.read_text().splitlines()
    text[0] = text[0].replace(f",{YEAR - 1}", "")
    text[1] = text[1].replace(",42", "")
    path.write_text("\n".join(text) + "\n")
    download = Mock(side_effect=requests.HTTPError("API unavailable", response=Mock(status_code=404)))
    with pytest.raises(requests.HTTPError, match="API unavailable"):
        _worldbank.observations(INDICATOR, ["GBR"], YEAR - 1, YEAR, download=download)
    download.assert_called_once()


def test_governance_retains_documented_nonannual_early_years_and_nulls(monkeypatch, tmp_path):
    prepare(monkeypatch, tmp_path, source=3)
    path = tmp_path / "3" / f"{INDICATOR}.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[*bulk.FIELDS, "1996", "1998", "2000"])
        writer.writeheader()
        writer.writerow({
            "Country Name": "United Kingdom", "Country Code": "GBR",
            "Indicator Name": "Governance", "Indicator Code": INDICATOR,
            "1996": "1.5", "1998": "", "2000": "-0.2",
        })
    rows = bulk.observations(INDICATOR, ["GBR"], 1996, 2000, source=3)
    assert [(row["date"], row["value"]) for row in rows] == [
        ("1996", 1.5), ("1998", None), ("2000", -0.2),
    ]


def test_population_database_sixteen_never_uses_wdi_bulk(monkeypatch, tmp_path):
    prepare(monkeypatch, tmp_path)
    assert bulk.observations(INDICATOR, ["GBR"], YEAR, YEAR, source=16) is None


@pytest.mark.parametrize("failure", [requests.ReadTimeout("offline"), ValueError("invalid archive")])
def test_bulk_outage_preserves_live_api_recovery_and_never_uses_an_old_directory(
    monkeypatch, tmp_path, failure,
):
    monkeypatch.setenv(bulk.ENV, str(tmp_path / "old"))
    monkeypatch.setattr(bulk, "required_indicators", lambda: {2: {INDICATOR}})
    monkeypatch.setattr(bulk, "prepare", Mock(side_effect=failure))
    with bulk.fresh_bulk([2]):
        fresh = Path(os.environ[bulk.ENV])
        assert fresh != tmp_path / "old"
        client = Mock()
        client.get.side_effect = requests.ReadTimeout("API offline too")
        monkeypatch.setattr(_http, "session", lambda: client)
        monkeypatch.setattr(_http, "wait_exponential", lambda **k: wait_none())
        with pytest.raises(requests.ReadTimeout, match="API offline too"):
            _worldbank.observations(INDICATOR, ["GBR"], YEAR, YEAR)
        assert client.get.call_count == 5
    assert not fresh.exists()
    assert os.environ[bulk.ENV] == str(tmp_path / "old")


def test_bulk_cache_is_deleted_after_success_and_next_refresh_downloads_again(monkeypatch):
    monkeypatch.delenv(bulk.ENV, raising=False)
    monkeypatch.setattr(bulk, "required_indicators", lambda: {2: {INDICATOR}})
    download = Mock(return_value=archive())
    monkeypatch.setattr(bulk, "get_bytes", download)
    directories = []
    for _ in range(2):
        with bulk.fresh_bulk([2]):
            directory = Path(os.environ[bulk.ENV])
            directories.append(directory)
            assert _worldbank.observations(INDICATOR, ["GBR"], YEAR, YEAR)[0]["value"] == 43
        assert not directory.exists()
    assert directories[0] != directories[1]
    assert download.call_count == 2
    assert bulk.ENV not in os.environ


@pytest.mark.parametrize("selection, expected", [
    ([], [2, 3]), (["--only", "investment-funding"], [2]),
    (["--only", "crime"], [2]), (["--only", "migration"], [2]),
    (["--only", "tuition"], [2]), (["--only", "purchasing-power"], [2]),
])
def test_refresh_entrypoint_prepares_live_databases_before_sources(monkeypatch, selection, expected):
    from contextlib import contextmanager
    from scripts import refresh_data
    events = []

    @contextmanager
    def fresh(sources):
        events.append(("prepare", sources))
        yield
        events.append(("cleanup",))

    monkeypatch.setattr(bulk, "fresh_bulk", fresh)
    monkeypatch.setattr(refresh_data, "refresh", lambda **kwargs: events.append(("refresh",)))
    monkeypatch.setattr("sys.argv", ["refresh_data.py", "--check-all", *selection])
    refresh_data.main()
    assert events == [("prepare", expected), ("refresh",), ("cleanup",)]


@pytest.mark.parametrize("consumer, indicator", [
    ("crime", "VC.IHR.PSRC.P5"),
    ("migration", "SM.POP.TOTL"),
    ("tuition", "PA.NUS.FCRF"),
    ("ppp", "NY.GDP.PCAP.PP.KD"),
])
def test_remaining_wdi_consumers_use_fresh_bulk_during_api_outage(
    monkeypatch, consumer, indicator,
):
    from crime_data import homicide
    from uk_migration.sources import worldbank as migration
    from tuition import rates
    from ppp_data import worldbank as ppp

    required = bulk.required_indicators()
    assert {homicide.INDICATOR, *migration.INDICATORS,
            *ppp.GDP_INDICATORS, *ppp.CONVERSION_INDICATORS}.issubset(required[2])
    data = io.StringIO()
    writer = csv.DictWriter(data, fieldnames=[*bulk.FIELDS, str(YEAR - 1), str(YEAR)])
    writer.writeheader()
    writer.writerow({
        "Country Name": "United Kingdom", "Country Code": "GBR",
        "Indicator Name": indicator, "Indicator Code": indicator,
        str(YEAR - 1): "", str(YEAR): "43",
    })
    content = io.BytesIO()
    with ZipFile(content, "w") as zipped:
        zipped.writestr(bulk.ARCHIVES[2][1], data.getvalue())
    monkeypatch.setattr(bulk, "required_indicators", lambda: {2: {indicator}})
    monkeypatch.setattr(bulk, "get_bytes", lambda *a, **k: content.getvalue())
    client = Mock()
    client.get.side_effect = AssertionError("API unavailable; use fresh bulk")
    monkeypatch.setattr(_http, "session", lambda: client)
    with bulk.fresh_bulk([2]):
        if consumer == "crime":
            rows = homicide.build_rows(YEAR - 1, YEAR, iso3s=["GBR"])
        elif consumer == "migration":
            rows = migration._fetch_indicator(indicator, YEAR - 1, YEAR)
        elif consumer == "tuition":
            assert rates.fetch_series(indicator, ["GBR"], YEAR - 1, YEAR) == {"GBR": {YEAR: 43}}
            rows = None
        else:
            rows = list(ppp._fetch_indicator(indicator, ["GBR"], YEAR - 1, YEAR))
    if rows is not None:
        assert len(rows) == 1 and rows[0]["value"] == 43
    client.get.assert_not_called()


def test_military_expenditure_uses_fresh_archive_when_api_is_unavailable(monkeypatch):
    from investment_data import sources

    output = io.StringIO()
    years = [str(year) for year in range(sources.START, YEAR + 1)]
    writer = csv.DictWriter(output, fieldnames=[*bulk.FIELDS, *years])
    writer.writeheader()
    for code in sources.BASELINES[sources.MILITARY]:
        writer.writerow({
            "Country Name": sources.COUNTRIES[code], "Country Code": code,
            "Indicator Name": "Military expenditure (% of GDP)",
            "Indicator Code": sources.MILITARY_INDICATOR,
            **{year: "2.3" for year in years},
        })
    content = io.BytesIO()
    with ZipFile(content, "w") as archive_file:
        archive_file.writestr(bulk.ARCHIVES[2][1], output.getvalue())
    required = bulk.required_indicators()
    assert sources.MILITARY_INDICATOR in required[2]
    monkeypatch.setattr(bulk, "required_indicators", lambda: {2: {sources.MILITARY_INDICATOR}})
    monkeypatch.setattr(bulk, "get_bytes", lambda *a, **k: content.getvalue())
    monkeypatch.setattr(sources, "get_json", Mock(side_effect=AssertionError("API offline")))
    with bulk.fresh_bulk([2]):
        rows = sources.fetch_military("2026-11-17T00:00:00Z", YEAR)
    assert len(rows) == len(years) * 4
    assert {row["iso3"] for row in rows} == {"GBR", "USA", "POL", "EUU"}
    assert all(row["value"] == 2.3 and row["status"] == "" for row in rows)
    sources.get_json.assert_not_called()
