"""Offline tests for the age_data package: WB parsing, median derivation, stats, combine."""

from __future__ import annotations

import csv
import io
import json
import os
import zipfile
from unittest.mock import Mock

import pytest
import requests

from age_data import combine, config, fallback, fetch_age, median_age, pyramids, stats, worldbank


# --- make_row ---------------------------------------------------------------

def test_make_row_derives_country_region_unit():
    row = combine.make_row("GBR", 2024, "pop_share_65plus_pct", 19.5, "s")
    assert row["country"] == "United Kingdom"
    assert row["region"] == config.UK
    assert row["unit"] == "percent"
    assert row["age_band"] == "" and row["sex"] == ""


def test_make_row_us_region():
    assert combine.make_row("USA", 2024, "pop_share_65plus_pct", 17.9, "s")["region"] == config.US


def test_age_release_lag_only_allows_one_absent_unpublished_year(monkeypatch, tmp_path):
    end = fetch_age.dt.date.today().year - 1
    monkeypatch.setattr(config, "iso3_codes", lambda: ["GBR"])
    rows = [combine.make_row("GBR", end - 1, m, 20, "source") for m in worldbank.METRICS]
    monkeypatch.setattr(worldbank, "fetch", lambda *args: rows)
    args = ["--start", str(end - 1), "--sources", "structure", "--no-charts",
            "--out", str(tmp_path), "--charts-dir", str(tmp_path)]
    assert fetch_age.main(args) == 0
    with pytest.raises(RuntimeError, match="incomplete"):
        fetch_age.main(args + ["--end", str(end)])
    rows.append(combine.make_row("GBR", end, worldbank.METRICS[0], 20, "source"))
    with pytest.raises(RuntimeError, match="incomplete"):
        fetch_age.main(args)
    rows.pop()
    (tmp_path / "share_65plus_over_time.json").write_text(json.dumps({
        "series": [{"points": [[0, 0, str(end), "20%"]]}],
    }))
    with pytest.raises(RuntimeError, match="lost published"):
        fetch_age.main(args)


def test_make_row_rejects_unknown_metric():
    with pytest.raises(KeyError):
        combine.make_row("GBR", 2024, "not_a_metric", 1.0, "s")


@pytest.mark.parametrize("metric,renderer", [
    ("pop_share_65plus_pct", "share_65plus_over_time"),
    ("median_age_years", "median_age_over_time"),
])
def test_age_trends_distinguish_projections_without_duplicating_values(metric, renderer, monkeypatch, tmp_path):
    from age_data import charts
    from vizstyle.hover import observations

    rows = [combine.make_row(code, year, metric, 10 + i + year - 2022, "s")
            for i, code in enumerate(("GBR", "USA", "FRA")) for year in range(2022, 2026)]
    captured = []
    monkeypatch.setattr(charts, "save_chart", lambda fig, *a, **k: captured.append(fig))
    getattr(charts, renderer)(rows, str(tmp_path / "age.png"))
    fig = captured[0]
    ax = fig.axes[0]
    projected = [line for line in ax.lines if line.get_linestyle() == "--"]
    assert len(projected) == 3
    assert all(list(line.get_xdata()) == [2024, 2025] for line in projected)
    assert "projected age distributions" in " ".join(t.get_text() for t in ax.texts)
    assert len(ax.collections) == 3
    points = [(series["label"], point[2]) for series in observations(fig, dpi=200)
              for point in series["points"]]
    assert len(points) == len(set(points)) == 12
    assert {year for _, year in points} == {"2022", "2023", "2024", "2025"}


def test_age_projection_bridge_does_not_fill_missing_years(monkeypatch, tmp_path):
    from age_data import charts

    rows = [combine.make_row("GBR", year, "pop_share_65plus_pct", 20., "s")
            for year in (2022, 2024, 2025)]
    captured = []
    monkeypatch.setattr(charts, "save_chart", lambda fig, *a, **k: captured.append(fig))
    charts.share_65plus_over_time(rows, str(tmp_path / "age.png"))
    assert not captured[0].axes[0].collections


def test_population_pyramid_labels_projections_and_keeps_legend_off_the_bars(monkeypatch, tmp_path):
    from age_data import charts
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    rows = [_band_rows("GBR", year, {band: 100 / len(config.BAND_ORDER) for band in config.BAND_ORDER})
            for year in (1960, 2025)]
    captured = []
    monkeypatch.setattr(charts, "save_chart", lambda fig, *a, **k: captured.append(fig))
    charts.uk_population_pyramid([row for profile in rows for row in profile], str(tmp_path / "age.png"))
    fig = captured[0]
    ax = fig.axes[0]
    assert all(bar.get_hatch() == "//" for container in ax.containers for bar in container.patches)
    assert "2025 age shares use UN-based projections" in " ".join(t.get_text() for t in ax.texts)
    labels = [text.get_text() for text in fig.legends[0].get_texts()]
    assert "Male 1960 (outline)" in labels and "Female 1960 (outline)" in labels
    assert all("projected age shares" in label for label in labels if "2025" in label)
    FigureCanvasAgg(fig).draw()
    assert not fig.legends[0].get_window_extent(fig.canvas.get_renderer()).overlaps(ax.bbox)


# --- World Bank parsing (monkeypatched network) -----------------------------

def _wb_payload(rows):
    return [{"pages": 1}, rows]


def test_worldbank_parse(monkeypatch):
    def fake_get_json(url, params=None, timeout=60, **kwargs):
        # Return the same 2-country payload for every indicator call.
        return _wb_payload([
            {"countryiso3code": "GBR", "date": "2024", "value": 19.5},
            {"countryiso3code": "USA", "date": "2024", "value": 17.9},
            {"countryiso3code": "XXX", "date": "2024", "value": 99.0},  # unknown -> dropped
            {"countryiso3code": "FRA", "date": "2024", "value": None},   # null -> dropped
        ])

    monkeypatch.setattr(worldbank, "get_json", fake_get_json)
    rows = worldbank.fetch(2024, 2024, iso3s=["GBR", "USA"])
    assert {r["iso3"] for r in rows} == {"GBR", "USA"}
    # 5 broad indicators x 2 valid countries = 10 rows.
    assert len(rows) == 10


def test_age_source_batches_preserve_country_order():
    codes = [f"C{i:02d}" for i in range(23)]
    assert list(worldbank._batches(codes)) == [codes[:10], codes[10:20], codes[20:]]
    assert list(pyramids._batches(codes)) == [codes[:10], codes[10:20], codes[20:]]
    assert set(worldbank.METRICS) == set(config.BROAD_INDICATORS)


# --- median-age derivation (hand-verified) ----------------------------------

def _band_rows(iso3, year, shares_by_band):
    """Build a complete two-sex profile, splitting each band equally by sex."""
    return [
        combine.make_row(iso3, year, "pop_band_share_pct",
                         shares_by_band.get(band, 0.0) / 2, "s", age_band=band, sex=sex)
        for band in config.BAND_ORDER for sex in config.SEXES.values()
    ]


def test_median_age_first_band():
    # 60% in 0-4 (lower=0), 40% in 5-9. Median crosses in the first band:
    # 0 + ((50 - 0) / 60) * 5 = 4.1667.
    rows = _band_rows("GBR", 2024, {"0-4": 60.0, "5-9": 40.0})
    (m,) = median_age.derive(rows)
    assert m["value"] == pytest.approx(4.17, abs=0.01)
    assert m["metric"] == "median_age_years"
    assert m["source"] == config.SOURCE_WB_DERIVED  # clearly labelled as derived


def test_median_age_mid_distribution():
    # Five equal 20% bands. Cumulative hits 50 inside 10-14 (lower=10):
    # 10 + ((50 - 40) / 20) * 5 = 12.5.
    rows = _band_rows("GBR", 2024,
                      {"0-4": 20.0, "5-9": 20.0, "10-14": 20.0, "15-19": 20.0, "20-24": 20.0})
    (m,) = median_age.derive(rows)
    assert m["value"] == pytest.approx(12.5, abs=0.01)


def test_median_age_sums_over_sex():
    # Two sexes each contribute; derive sums them before computing.
    rows = _band_rows("GBR", 2024, {"0-4": 60.0, "5-9": 40.0})
    (m,) = median_age.derive(rows)
    # 60% in 0-4 -> same as the first-band case: 4.1667.
    assert m["value"] == pytest.approx(4.17, abs=0.01)


@pytest.mark.parametrize("defect", ["missing", "duplicate", "negative", "nan", "total"])
def test_median_age_rejects_invalid_profiles(defect):
    rows = _band_rows("GBR", 2024, {"0-4": 60.0, "5-9": 40.0})
    if defect == "missing":
        rows.pop()
    elif defect == "duplicate":
        rows.append(dict(rows[0]))
    elif defect == "negative":
        rows[0]["value"] = -1
    elif defect == "nan":
        rows[0]["value"] = float("nan")
    else:
        rows[0]["value"] += 10
    with pytest.raises(ValueError):
        median_age.derive(rows)


def test_median_age_does_not_invent_a_width_for_the_open_ended_band():
    rows = _band_rows("GBR", 2024, {"80+": 100.0})
    with pytest.raises(ValueError, match="open-ended"):
        median_age.derive(rows)


# --- pyramids share computation ---------------------------------------------

@pytest.fixture
def hnp_rows():
    return [
        {"Country Code": iso3, "Indicator Code": f"SP.POP.{band}.{sex}",
         "2024": "100", "2025": "100"}
        for iso3 in ("GBR", "USA")
        for band, _label, _mid in config.AGE_BANDS for sex in config.SEXES
    ]


def _hnp_archive(rows, name="HNP_StatsCSV.csv", years=("2024", "2025")):
    text = io.StringIO()
    writer = csv.DictWriter(
        text, fieldnames=["Country Code", "Indicator Code", *years], extrasaction="ignore",
    )
    writer.writeheader()
    writer.writerows(rows)
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr(name, text.getvalue())
    return content.getvalue()


def test_live_bulk_pyramids_preserve_all_bands_and_exact_requested_scope(monkeypatch, hnp_rows):
    hnp_rows[0].update({"2024": "not requested", "2025": "300"})
    hnp_rows[1]["2025"] = "200"
    for row in hnp_rows:
        if row["Country Code"] == "USA":
            row["2025"] = "not requested"
    download = Mock(return_value=_hnp_archive(hnp_rows))
    monkeypatch.setattr(pyramids, "get_bytes", download)
    monkeypatch.setattr(pyramids, "_fetch_api_counts", Mock(side_effect=AssertionError("API used")))
    rows = pyramids.fetch(2025, 2025, ["GBR"])
    assert len(rows) == 34
    assert {(r["iso3"], r["year"]) for r in rows} == {("GBR", 2025)}
    assert sum(r["value"] for r in rows) == pytest.approx(100)
    male = next(r for r in rows if r["age_band"] == "0-4" and r["sex"] == "male")
    assert male["value"] == pytest.approx(100 * 300 / 3700)
    assert download.call_count == 1


@pytest.mark.parametrize(
    "defect", ["missing_cell", "duplicate", "negative", "nan", "wrong_table", "missing_year"],
)
def test_invalid_population_archive_retries_same_live_database_atomically(
    monkeypatch, hnp_rows, defect,
):
    name, years = "HNP_StatsCSV.csv", ("2024", "2025")
    if defect == "missing_cell":
        hnp_rows[0]["2025"] = ""
    elif defect == "duplicate":
        hnp_rows.append(hnp_rows[0].copy())
    elif defect in ("negative", "nan"):
        hnp_rows[0]["2025"] = "-1" if defect == "negative" else "nan"
    elif defect == "wrong_table":
        name = "HNP_StatsCountry.csv"
    elif defect == "missing_year":
        years = ("2024",)
    monkeypatch.setattr(pyramids, "get_bytes", lambda *a, **k: _hnp_archive(hnp_rows, name, years))
    current = {("GBR", 2025, "0-4", "male"): 999.0}
    api = Mock(return_value=current)
    monkeypatch.setattr(pyramids, "_fetch_api_counts", api)
    assert pyramids._fetch_counts(["GBR"], 2025, 2025) is current
    api.assert_called_once_with(["GBR"], 2025, 2025)


def test_population_transport_outage_never_substitutes_saved_data(monkeypatch):
    monkeypatch.setattr(pyramids, "get_bytes", Mock(side_effect=requests.ReadTimeout("bulk down")))
    api = Mock(side_effect=requests.HTTPError("API down"))
    monkeypatch.setattr(pyramids, "_fetch_api_counts", api)
    with pytest.raises(requests.HTTPError, match="API down"):
        pyramids.fetch(2025, 2025, ["GBR"])
    api.assert_called_once_with(["GBR"], 2025, 2025)


def test_pyramid_rows_from_counts_sum_to_100():
    counts = {
        ("GBR", 2024, band, sex): 100.0
        for _code, band, _mid in config.AGE_BANDS
        for sex in config.SEXES.values()
    }
    rows = pyramids.rows_from_counts(counts)
    assert sum(r["value"] for r in rows) == pytest.approx(100.0)
    assert all(r["metric"] == "pop_band_share_pct" for r in rows)


def test_pyramid_rows_drop_incomplete_profiles():
    counts = {
        ("GBR", 2024, "0-4", "male"): 100.0,
        ("GBR", 2024, "0-4", "female"): 100.0,
    }
    assert pyramids.rows_from_counts(counts) == []


# --- stats ------------------------------------------------------------------

def test_summarize_uk_us_europe():
    rows = [
        combine.make_row("GBR", 2024, "pop_share_65plus_pct", 19.5, "s"),
        combine.make_row("USA", 2024, "pop_share_65plus_pct", 17.9, "s"),
        combine.make_row("FRA", 2024, "pop_share_65plus_pct", 22.0, "s"),
        combine.make_row("DEU", 2024, "pop_share_65plus_pct", 23.0, "s"),
        combine.make_row("ITA", 2024, "pop_share_65plus_pct", 24.0, "s"),
    ]
    (s,) = stats.summarize(rows)
    assert s["uk"] == 19.5 and s["us"] == 17.9
    assert s["europe_median"] == 23.0 and s["europe_n"] == 3


def test_summarize_pins_year_with_uk_data():
    rows = [
        combine.make_row("GBR", 2020, "median_age_years", 40.0, "s"),
        combine.make_row("FRA", 2024, "median_age_years", 43.0, "s"),  # later, UK absent
    ]
    (s,) = stats.summarize(rows)
    assert s["year"] == 2020 and s["uk"] == 40.0


# --- combine + manifest citations -------------------------------------------

def test_combine_writes_files_and_citations(tmp_path):
    rows = [
        combine.make_row("GBR", 2024, "pop_share_65plus_pct", 19.5, "s"),
        combine.make_row("USA", 2024, "pop_share_65plus_pct", 17.9, "s"),
    ]
    written = combine.combine([("age_structure", rows)], str(tmp_path))
    for key in ("age_structure", "combined_long", "combined_wide", "manifest"):
        assert os.path.exists(written[key])
    manifest = json.loads(open(written["manifest"]).read())
    assert manifest["n_rows"] == 2
    # Proper bibliographic citations must be present.
    assert "un_wpp" in manifest["citations"]
    assert "World Population Prospects" in manifest["citations"]["un_wpp"]
    assert "World Bank" in manifest["citations"]["world_bank_wdi"]


def test_combine_dedupes(tmp_path):
    import csv as _csv
    a = combine.make_row("GBR", 2024, "pop_share_65plus_pct", 19.5, "live")
    b = combine.make_row("GBR", 2024, "pop_share_65plus_pct", 99.0, "fallback")
    written = combine.combine([("x", [a]), ("y", [b])], str(tmp_path))
    with open(written["combined_long"]) as fh:
        got = list(_csv.DictReader(fh))
    assert len(got) == 1 and got[0]["value"] == "19.5"


# --- fallback ---------------------------------------------------------------

def test_fallback_loads_snapshot():
    rows = fallback.load()
    assert rows, "expected the curated manual_age.csv snapshot"
    assert all(r["metric"] in config.METRICS for r in rows)
    assert any(r["iso3"] == "GBR" and r["metric"] == "pop_share_65plus_pct" for r in rows)


def test_fallback_missing_file(tmp_path):
    assert fallback.load(str(tmp_path / "nope.csv")) == []


@pytest.mark.parametrize("source", ["structure", "pyramids"])
@pytest.mark.parametrize("defect", ["missing", "wrong_year", "wrong_metric"])
def test_unusable_fallback_preserves_saved_outputs(source, defect, monkeypatch, tmp_path):
    module = worldbank if source == "structure" else pyramids
    metric = "pop_share_65plus_pct" if source == "structure" else "pop_band_share_pct"
    if defect == "wrong_metric":
        metric = "pop_band_share_pct" if source == "structure" else "pop_share_65plus_pct"
    snapshot = [] if defect == "missing" else [
        combine.make_row("GBR", 2024 if defect == "wrong_year" else 2025, metric, 20, "snapshot")
    ]
    monkeypatch.setattr(module, "fetch", lambda *args: [])
    monkeypatch.setattr(fallback, "load", lambda: snapshot)
    saved = [tmp_path / f"age_combined_{kind}.csv" for kind in ("long", "wide")]
    saved.append(tmp_path / "age_manifest.json")
    for path in saved:
        path.write_text("preserved source data\n")
    with pytest.raises(RuntimeError, match="snapshot fallback has no observations matching"):
        fetch_age.main([
            "--sources", source, "--out", str(tmp_path), "--no-charts",
            "--start", "2025", "--end", "2025", "--allow-snapshot-fallback",
        ])
    assert all(path.read_text() == "preserved source data\n" for path in saved)
    assert not (tmp_path / f"age_{source}.csv").exists()


@pytest.mark.parametrize("live", [False, True])
def test_access_date_records_live_retrieval_only(live, monkeypatch, tmp_path):
    rows = [
        combine.make_row("GBR", 2025, metric, 20, "source")
        for metric in worldbank.METRICS
    ]
    monkeypatch.setattr(config, "iso3_codes", lambda: ["GBR"])
    monkeypatch.setattr(worldbank, "fetch", lambda *args: rows if live else [])
    monkeypatch.setattr(fallback, "load", lambda: rows)
    assert fetch_age.main([
        "--sources", "structure", "--out", str(tmp_path), "--no-charts",
        "--start", "2025", "--end", "2025", "--allow-snapshot-fallback",
    ]) == 0
    manifest = json.loads((tmp_path / "age_manifest.json").read_text())
    assert manifest["source_accessed"] == {
        "structure": fetch_age.dt.date.today().isoformat() if live else None,
    }


# --- charts -----------------------------------------------------------------

def test_charts_render(tmp_path):
    from age_data import charts

    rows = []
    for iso3 in ("GBR", "USA", "FRA", "DEU"):
        for y in (1960, 2024):
            rows.append(combine.make_row(iso3, y, "pop_share_0_14_pct", 20.0, "s"))
            rows.append(combine.make_row(iso3, y, "pop_share_15_64_pct", 63.0, "s"))
            rows.append(combine.make_row(iso3, y, "pop_share_65plus_pct", 17.0, "s"))
            rows.append(combine.make_row(iso3, y, "median_age_years", 38.0 + (y - 1960) * 0.1, "d"))
    # UK pyramid bands for two years.
    for y in (1960, 2024):
        for band in config.BAND_ORDER:
            for sex in ("male", "female"):
                rows.append(combine.make_row("GBR", y, "pop_band_share_pct", 100.0 / (2 * len(config.BAND_ORDER)), "s", band, sex))
    written = charts.render_all(rows, str(tmp_path))
    assert len(written) == 4
    assert all(os.path.exists(p) and os.path.getsize(p) > 0 for p in written)


def test_pyramid_missing_band_is_not_plotted_as_zero(tmp_path):
    from age_data import charts

    rows = [
        combine.make_row("GBR", year, "pop_band_share_pct", 1., "source", band, sex)
        for year in (1960, 2025) for band in config.BAND_ORDER for sex in ("male", "female")
    ]
    rows.pop()
    with pytest.raises(ValueError, match="Incomplete or duplicate"):
        charts.uk_population_pyramid(rows, str(tmp_path / "pyramid.png"))
    assert not (tmp_path / "pyramid.png").exists()
