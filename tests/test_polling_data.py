from __future__ import annotations

import hashlib
import json
from statistics import mean

from matplotlib.backends.backend_agg import FigureCanvasAgg
import pandas as pd
import pytest

from polling_data import polling


def _html(rows):
    headings = ["Date(s) conducted", "Pollster", "Client", "Area", "Sample size",
                "Lab", "Con", "Ref", "LD", "Grn", "RB", "Others", "Lead"]
    body, references = [], []
    for i, row in enumerate(rows):
        end = pd.Timestamp(row.get("end", "2024-08-01"))
        label = row.get("label", end.strftime("%d %b"))
        firm = row.get("firm", f"Firm {i}")
        shares = row.get("shares", (30, 25, 20, 10, 5))
        values = "".join(f"<td>{value}%</td>" if value is not None else "<td>-</td>"
                         for value in shares)
        sort_end = row.get("sort_end", end.strftime("%Y-%m-%d"))
        body.append(
            f'<tr><td data-sort-value="{sort_end}">{label}</td>'
            f'<td>{firm}<sup><a href="#cite_note-{i}">[{i}]</a></sup></td>'
            f'<td>Client</td><td>{row.get("area", "GB")}</td>'
            f'<td>{row.get("sample", "1,000")}</td>'
            f'{values}<td colspan="2">{row.get("others", "10%")}</td><td>5</td></tr>'
        )
        references.append(
            f'<li id="cite_note-{i}"><a class="external" '
            f'href="{row.get("url", f"https://example.org/poll-{i}")}">Published result</a></li>'
        )
    header = "".join(f"<th>{name}</th>" for name in headings)
    return ("<h2>National poll results</h2><h3>2024</h3><table><tr>" + header +
            "</tr>" + "".join(body) + "</table><ol>" + "".join(references) + "</ol>")


def _parse(rows):
    return polling.parse(_html(rows), "2026-10-18T20:00:00+00:00")


@pytest.fixture
def polls():
    return _parse([
        dict(firm="Firm A", end="2024-07-20", shares=(35, 25, 20, 10, 5)),
        dict(firm="Firm A", shares=(10, 25, 20, 10, 5)),
        dict(firm="Firm A", shares=(30, 25, 20, 10, 5)),
        dict(firm="Firm B", end="2024-07-31", shares=(25, 25, 20, 10, 5)),
        dict(firm="Firm C", shares=(39, 25, 20, 10, 5)),
    ])


def test_parser_preserves_spanned_results_and_uses_each_physical_rows_citation():
    html = _html([dict(firm="Firm A"), dict(firm="Firm B")])
    date = '<td data-sort-value="2024-08-01">01 Aug</td>'
    html = html.replace(date, date.replace("<td ", '<td rowspan="2" '), 1)
    html = html.replace(date, "", 1)
    html = html.replace("</table>", '<tr><td colspan="13">An editorial event</td></tr></table>')
    frame = polling.parse(html, "2026-10-18T20:00:00+00:00")
    assert len(frame) == 2
    assert frame["fieldwork_end"].eq(pd.Timestamp("2024-08-01")).all()
    assert dict(zip(frame["pollster"], frame["source_url"])) == {
        "Firm A": "https://example.org/poll-0", "Firm B": "https://example.org/poll-1",
    }
    assert all(json.loads(text)["RB / Others"] == "10%" for text in frame["reported_results"])
    assert frame["labour"].tolist() == [30, 30]
    assert frame["snapshot_sha256"].eq(hashlib.sha256(html.encode()).hexdigest()).all()


def test_parser_retains_exclusions_and_ignores_election_and_regional_rows():
    html = _html([
        {}, dict(area="UK"), dict(area="TBA"), dict(firm="Firm (MRP)"),
        dict(shares=(30, 25, 20, 10, None)), dict(end="2024-07-01"),
    ])
    html = html.replace(
        "</table>",
        '<tr><td>4 Jul 2024</td><td>2024 general election</td>'
        '<td colspan="11">Actual votes, not a poll</td></tr></table>',
    )
    html += _html([dict(firm="Regional firm")]).replace("National poll results", "Scotland")
    frame = polling.parse(html, "2026-10-18T20:00:00+00:00")
    assert len(frame) == 6
    assert frame["exclusion_reason"].value_counts().to_dict() == {
        "not explicitly Great Britain": 2, "": 1, "standalone MRP-labelled study": 1,
        "one or more selected parties unreported": 1, "before the post-election comparison": 1,
    }
    assert pd.isna(frame.loc[frame["greens"].isna(), "greens"].iloc[0])


@pytest.mark.parametrize(("end", "label", "start"), [
    ("2026-10-14", "14 Oct", "2026-10-14"),
    ("2026-10-14", "5\u201314 Oct", "2026-10-05"),
    ("2026-10-14", "5-14 October", "2026-10-05"),
    ("2026-01-03", "30 Dec\u20133 Jan", "2025-12-30"),
    ("2026-01-03", "30\u20133 Jan", "2025-12-30"),
    ("2026-05-05", "16 Apr\u20145 May", "2026-04-16"),
    ("2026-01-03", "30 Dec 2025\u20133 Jan 2026", "2025-12-30"),
    ("2026-10-14", "2026-10-14", "2026-10-14"),
])
def test_parser_fieldwork_dates_cross_month_and_year_boundaries(end, label, start):
    row = _parse([dict(end=end, label=label)]).iloc[0]
    assert row["fieldwork_start"] == pd.Timestamp(start)
    assert row["fieldwork_end"] == pd.Timestamp(end)


def test_reported_fieldwork_takes_precedence_over_a_different_hidden_sort_day():
    row = _parse([dict(end="2025-09-11", label="1 Aug\u201311 Sep", sort_end="2025-09-15")]).iloc[0]
    assert row["fieldwork_start"] == pd.Timestamp("2025-08-01")
    assert row["fieldwork_end"] == pd.Timestamp("2025-09-11")
    assert row["fieldwork_sort_date"] == "2025-09-15"


@pytest.mark.parametrize(("old", "new"), [
    ('data-sort-value="2024-08-01"', ""),
    ("01 Aug", "32 Aug"), ("30%", "not published"), ("30%", "101%"),
    ('href="#cite_note-0"', 'href="#missing"'),
])
def test_parser_refuses_malformed_substantive_poll_rows(old, new):
    html = _html([{}]).replace(old, new)
    with pytest.raises(ValueError):
        polling.parse(html, "2026-10-18T20:00:00+00:00")


def test_duplicate_polls_are_coalesced_but_conflicting_results_fail():
    row = dict(firm="Firm", url="https://example.org/same-report")
    assert len(_parse([row, row])) == 1
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        _parse([row, {**row, "shares": (31, 25, 20, 10, 5)}])


@pytest.mark.parametrize(("field", "value"), [
    ("labour", float("inf")), ("labour", -1), ("labour", 31),
    ("poll_id", "made up"), ("pollster_id", "wrong-firm"),
    ("snapshot_sha256", "not-a-hash"), ("source_url", "https:///missing-host"),
    ("exclusion_reason", "unexpected exclusion"),
    ("retrieved_utc", "2099-01-01T00:00:00+00:00"),
])
def test_source_validation_refuses_inconsistent_values_and_provenance(polls, field, value):
    frame = polls.copy()
    frame.loc[0, field] = value
    with pytest.raises(ValueError):
        polling.validate_polls(frame, as_of=pd.Timestamp("2026-10-18"))


def test_source_validation_guards_freshness_history_future_dates_and_lost_records(polls):
    with pytest.raises(ValueError, match="45 days"):
        polling.validate_polls(polls, require_recent=True)
    with pytest.raises(ValueError, match="incomplete post-2024"):
        polling.validate_polls(polls, require_history=True)
    with pytest.raises(ValueError, match="previously published"):
        polling.validate_polls(polls.iloc[1:], previous=polls)
    frame = polls.copy()
    frame.loc[0, "fieldwork_end"] = pd.Timestamp("2099-01-01")
    with pytest.raises(ValueError, match="future-dated"):
        polling.validate_polls(frame)
    frame = polls.copy()
    frame.loc[0, "area"] = "UK"
    frame.loc[0, "exclusion_reason"] = "not explicitly Great Britain"
    with pytest.raises(ValueError, match="qualifying poll coverage"):
        polling.validate_polls(frame, previous=polls)


def test_refresh_accepts_unambiguous_date_correction_without_duplicating_the_poll():
    original = dict(firm="BMG Research", end="2026-07-30", label="29-30 Jul",
                    url="https://example.org/july-tables.xlsx")
    previous = _parse([original])
    current = _parse([{**original, "end": "2026-07-29", "label": "28-29 Jul"}])
    corrected = polling.validate_polls(current, previous=previous)
    assert len(corrected) == 1
    revision, = polling.source_revisions(corrected, previous)
    assert revision["previous"]["poll_id"] == previous.iloc[0]["poll_id"]
    assert revision["current"]["poll_id"] == corrected.iloc[0]["poll_id"]
    assert revision["previous"]["fieldwork_end"].startswith("2026-07-30")
    assert revision["current"]["fieldwork_end"].startswith("2026-07-29")
    assert revision["source_url"] == original["url"]
    assert revision["previous"]["snapshot_sha256"] != revision["current"]["snapshot_sha256"]
    assert polling.source_revisions(corrected, corrected) == []


@pytest.mark.parametrize("change", [
    {"url": "https://example.org/different-report"},
    {"firm": "Different firm"},
    {"shares": (31, 25, 20, 10, 5)},
    {"area": "UK"},
    {"end": "2026-08-05", "label": "4-5 Aug"},
])
def test_date_correction_does_not_hide_deleted_or_substantively_changed_polls(change):
    row = dict(firm="Firm", end="2026-07-30", label="29-30 Jul",
               url="https://example.org/report")
    anchor = dict(firm="Unchanged firm", url="https://example.org/unchanged")
    previous = _parse([row, anchor])
    current = _parse([{**row, "end": "2026-07-29", "label": "28-29 Jul", **change}, anchor])
    with pytest.raises(ValueError, match="lost previously published poll records.*Firm"):
        polling.validate_polls(current, previous=previous)


def test_date_correction_rejects_reused_citations_and_changed_sample_sizes():
    row = dict(firm="Firm", end="2026-07-30", label="29-30 Jul",
               url="https://example.org/report")
    corrected = {**row, "end": "2026-07-29", "label": "28-29 Jul"}
    other = {**row, "end": "2026-07-28", "label": "27-28 Jul"}
    for previous, current in [
        (_parse([row, other]), _parse([corrected, other])),
        (_parse([row]), _parse([corrected, other])),
    ]:
        with pytest.raises(ValueError, match="lost previously published"):
            polling.validate_polls(current, previous=previous)
    current = _parse([corrected])
    current["sample_size_reported"] = "2,000"
    with pytest.raises(ValueError, match="lost previously published"):
        polling.validate_polls(current, previous=_parse([row]))


@pytest.mark.parametrize("sample", ["TBA", "2,023"])
def test_refresh_accepts_unique_citation_upgrade_and_only_completes_unreported_metadata(sample):
    row = dict(firm="Deltapoll", end="2026-10-09", label="6-9 Oct", sample=sample,
               others="TBA", url="https://example.org/preliminary-post")
    previous = _parse([row])
    current = _parse([{**row, "url": "https://example.org/full-report.pdf",
                       "sample": "2,023", "others": "10%"}])
    revised = polling.validate_polls(current, previous=previous)
    assert len(revised) == 1
    revision, = polling.source_revisions(revised, previous)
    assert "citation update" in revision["reason"]
    assert revision["previous"]["source_url"] == row["url"]
    assert revision["previous"]["sample_size_reported"] == sample
    assert revision["current"]["source_url"] == "https://example.org/full-report.pdf"
    assert revision["current"]["sample_size_reported"] == "2,023"
    assert json.loads(revision["previous"]["reported_results"])["RB / Others"] == "TBA"
    assert json.loads(revision["current"]["reported_results"])["RB / Others"] == "10%"


@pytest.mark.parametrize("change", [
    {"shares": (31, 25, 20, 10, 5)}, {"sample": "2,023"}, {"sample": "TBA"},
    {"others": "11%"}, {"others": "TBA"}, {"area": "UK"},
    {"end": "2026-10-08", "label": "6-8 Oct"},
])
def test_citation_upgrade_rejects_changed_results_sample_scope_or_dates(change):
    row = dict(firm="Firm", end="2026-10-09", label="6-9 Oct",
               url="https://example.org/preliminary")
    anchor = dict(firm="Unchanged firm", url="https://example.org/unchanged")
    previous = _parse([row, anchor])
    current = _parse([{**row, "url": "https://example.org/full-report", **change}, anchor])
    with pytest.raises(ValueError, match="lost previously published"):
        polling.validate_polls(current, previous=previous)


def _others_revision(old, new):
    frames = []
    for others, url in ((old, "article"), (new, "tables.pdf")):
        html = _html([dict(firm="YouGov", url=f"https://example.org/{url}")])
        html = html.replace('<td colspan="2">10%</td>', f'<td>4%</td><td>{others}</td>')
        frames.append(polling.parse(html, "2026-10-18T20:00:00+00:00"))
    return frames


@pytest.mark.parametrize("old,new", [
    ("2% YP 0% Other 2%", "2%"),
    ("2%", "2% YP 0% Other 2%"),
    ("2.5% YP 0% Other 2.5%", "2.5%"),
])
def test_citation_upgrade_accepts_redundant_zero_party_detail_and_audits_original(old, new):
    previous, current = _others_revision(old, new)
    accepted = polling.validate_polls(current, previous=previous)
    assert len(accepted) == 1
    revision, = polling.source_revisions(accepted, previous)
    assert json.loads(revision["previous"]["reported_results"])["Others"] == old
    assert json.loads(revision["current"]["reported_results"])["Others"] == new
    assert revision["previous"]["poll_id"] != revision["current"]["poll_id"]
    assert polling.source_revisions(accepted, accepted) == []


@pytest.mark.parametrize("old,new", [
    ("2% YP 0% Other 2%", "3%"),
    ("2% YP 1% Other 1%", "2%"),
    ("2% YP 0% Other 3%", "2%"),
    ("2% YP TBA Other 2%", "2%"),
    ("2% YP 0%", "2%"),
    ("2% Other 2% Other 2%", "2%"),
    ("2% YP 0% Other 2% trailing text", "2%"),
])
def test_citation_upgrade_rejects_changed_unknown_or_lost_nonzero_others_detail(old, new):
    previous, current = _others_revision(old, new)
    with pytest.raises(ValueError, match="lost previously published"):
        polling.validate_polls(current, previous=previous)


@pytest.mark.parametrize("side", ["previous", "current"])
def test_citation_upgrade_rejects_ambiguous_same_firm_fieldwork(side):
    row = dict(firm="Firm", end="2026-10-09", label="6-9 Oct",
               url="https://example.org/preliminary")
    other = {**row, "url": "https://example.org/another-poll"}
    previous = _parse([row, other] if side == "previous" else [row])
    current_rows = [{**row, "url": "https://example.org/full-report"}]
    current = _parse([*current_rows, other] if side == "current" else current_rows)
    with pytest.raises(ValueError, match="lost previously published"):
        polling.validate_polls(current, previous=previous)


def test_date_and_citation_revisions_cannot_merge_two_old_polls_into_one():
    row = dict(firm="Firm", end="2026-07-30", label="29-30 Jul",
               url="https://example.org/report")
    other = {**row, "end": "2026-07-29", "label": "28-29 Jul",
             "url": "https://example.org/different-report"}
    previous = _parse([row, other])
    current = _parse([{**other, "url": row["url"]}])
    with pytest.raises(ValueError, match="lost previously published"):
        polling.validate_polls(current, previous=previous)


@pytest.mark.parametrize("kind", ["date", "citation"])
@pytest.mark.parametrize("deleted", [False, True])
def test_refresh_records_corrections_once_but_preserves_files_when_polls_disappear(
    monkeypatch, tmp_path, deleted, kind,
):
    row = dict(firm="Firm", end="2026-07-30", label="29-30 Jul",
               url="https://example.org/report")
    anchors = [dict(firm=f"Other {i}", end="2026-07-28", url=f"https://example.org/other-{i}")
               for i in range(3)]
    previous = _parse([row, *anchors])
    raw, averages, revisions = (tmp_path / name for name in ("polls.csv", "averages.csv", "revisions.json"))
    previous.to_csv(raw, index=False)
    averages.write_text("unchanged")
    revisions.write_text("[]")
    before = raw.read_bytes(), averages.read_bytes(), revisions.read_bytes()
    monkeypatch.setattr(polling, "SAVED_POLLS", raw)
    monkeypatch.setattr(polling, "SAVED_AVERAGES", averages)
    monkeypatch.setattr(polling, "REVISIONS", revisions)
    monkeypatch.setattr("sys.argv", ["polling_data"])
    change = (
        {"end": "2026-07-29", "label": "28-29 Jul"} if kind == "date"
        else {"url": "https://example.org/full-report"}
    )
    current = anchors if deleted else [{**row, **change}, *anchors]
    monkeypatch.setattr(polling, "get_text", lambda *args, **kwargs: _html(current))
    monkeypatch.setattr(polling, "make_chart", lambda frame: tmp_path / "chart.png")
    validate = polling.validate_polls

    def small_snapshot(frame, previous=None, **kwargs):
        return validate(frame, previous=previous)

    monkeypatch.setattr(polling, "validate_polls", small_snapshot)
    if deleted:
        with pytest.raises(ValueError, match="lost previously published"):
            polling.main()
        assert (raw.read_bytes(), averages.read_bytes(), revisions.read_bytes()) == before
    else:
        polling.main()
        audit = json.loads(revisions.read_text())
        assert len(audit) == 1
        assert audit[0]["previous"]["poll_id"] == previous.loc[
            previous["pollster"].eq("Firm"), "poll_id"
        ].iloc[0]
        assert len(pd.read_csv(raw)) == len(previous)
        polling.main()
        assert json.loads(revisions.read_text()) == audit


def test_average_weights_firms_equally_and_averages_latest_day_ties_within_firm(polls):
    averages = polling.average(polls)
    assert averages["date"].unique().tolist() == [pd.Timestamp("2024-08-01")]
    labour = averages[averages["party_id"].eq("labour")].iloc[0]
    assert labour["value"] == 28  # ((10 + 30) / 2 + 25 + 39) / 3, not a four-poll mean.
    assert labour["pollster_count"] == 3
    assert labour["poll_count"] == 4
    assert labour["window_poll_count"] == 5
    old_id = polls.loc[polls["fieldwork_end"].eq("2024-07-20"), "poll_id"].iloc[0]
    assert old_id not in json.loads(labour["poll_ids"])
    assert averages["value"].sum() == 88
    assert averages["poll_ids"].nunique() == 1


def test_average_has_inclusive_30_day_boundary_minimum_coverage_gaps_and_no_extrapolation():
    polls = _parse([dict(end=end, firm=f"Firm {i}")
                    for i, end in enumerate(["2024-07-12"] * 3 + ["2024-08-20"] * 3)])
    averages = polling.average(polls)
    dates = set(averages["date"])
    assert min(dates) == pd.Timestamp("2024-07-12")
    assert pd.Timestamp("2024-08-10") in dates
    assert all(date not in dates for date in pd.date_range("2024-08-11", "2024-08-19"))
    assert max(dates) == pd.Timestamp("2024-08-20")
    with pytest.raises(ValueError, match="at least three"):
        polling.average(polls.iloc[:2])


@pytest.mark.parametrize(("field", "value"), [
    ("value", float("nan")), ("value", 101), ("pollster_count", 2),
    ("pollster_count", 3.5), ("window_days", 31), ("method", "all-poll mean"),
    ("party", "Different party"), ("poll_ids", "[]"), ("unit", "raw respondents"),
    ("source_url", "https://example.org/unrelated"),
])
def test_average_validation_rejects_invalid_values_and_definitions(polls, field, value):
    frame = polling.average(polls)
    if field == "pollster_count":
        frame[field] = frame[field].astype(float)
    frame.loc[0, field] = value
    with pytest.raises(ValueError):
        polling.validate_average(frame)


def test_average_validation_requires_shared_dates_and_contributor_sets(polls):
    frame = polling.average(polls)
    with pytest.raises(ValueError):
        polling.validate_average(frame.iloc[1:])
    frame.loc[0, "poll_ids"] = json.dumps(["a" * 20, "b" * 20, "c" * 20, "d" * 20])
    with pytest.raises(ValueError, match="identical contributors"):
        polling.validate_average(frame)


@pytest.mark.parametrize(("offsets", "shown"), [
    ([0, 1, 2], [0, 1, 2]),
    ([0, 3, 4], [3, 4]),
    ([0, 2, 3, 6, 7, 8], [6, 7, 8]),
])
def test_chart_shows_only_continuous_history_with_exact_values_and_readable_geometry(
    polls, tmp_path, monkeypatch, offsets, shown,
):
    initial = polling.average(polls)
    averages = pd.concat([
        initial.assign(date=initial["date"] + pd.Timedelta(days=offset),
                       window_start=initial["window_start"] + pd.Timedelta(days=offset))
        for offset in offsets
    ])
    before = averages.copy(deep=True)
    captured = {}
    original = polling.save_chart

    def save(fig, *args, **kwargs):
        captured["figure"] = fig
        original(fig, *args, **kwargs)

    monkeypatch.setattr(polling, "save_chart", save)
    path = polling.make_chart(averages, tmp_path)
    fig = captured["figure"]
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer, ax = canvas.get_renderer(), fig.axes[0]
    assert ax.get_ylim()[0] == 0
    assert ax.get_legend() is None
    for line in ax.lines:
        if line.get_label() in {label for label, _ in polling.PARTIES.values()}:
            assert not pd.isna(line.get_ydata()).any()
            assert list(line.get_ydata()) == [
                initial.loc[initial["party"].eq(line.get_label()), "value"].iloc[0]
            ] * len(shown)
            assert pd.to_datetime(line.get_xdata()).to_list() == [
                initial["date"].iloc[0] + pd.Timedelta(days=offset) for offset in shown
            ]
    bounds = sorted((text.get_window_extent(renderer) for text in ax.texts), key=lambda b: b.y0)
    assert all(left.y1 < right.y0 for left, right in zip(bounds, bounds[1:]))
    assert all(box.y0 > ax.bbox.y0 and box.y1 < ax.bbox.y1 for box in bounds)
    title, subtitle, footnote = fig.texts
    start = initial["date"].iloc[0] + pd.Timedelta(days=shown[0])
    assert f"continuous coverage shown from {start:%d %b %Y}" in " ".join(footnote.get_text().split())
    assert title.get_window_extent(renderer).y0 > subtitle.get_window_extent(renderer).y1 + 5 * fig.dpi / 72
    assert footnote.get_window_extent(renderer).y1 < ax.xaxis.label.get_window_extent(renderer).y0
    assert max(box.x1 for box in bounds) < fig.bbox.x1
    data = json.loads(path.with_suffix(".json").read_text())
    assert data["image_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert {series["label"] for series in data["series"]} == {label for label, _ in polling.PARTIES.values()}
    for series in data["series"]:
        expected = averages[averages["party"].eq(series["label"]) & averages["date"].ge(start)]
        assert [point[2] for point in series["points"]] == expected["date"].dt.strftime("%Y-%m-%d").tolist()
        assert [float(point[3].rstrip("%")) for point in series["points"]] == expected["value"].tolist()
    pd.testing.assert_frame_equal(averages, before)


def test_chart_refuses_an_isolated_latest_day_instead_of_showing_an_empty_trend(polls, tmp_path):
    initial = polling.average(polls)
    with pytest.raises(ValueError, match="two consecutive days"):
        polling.make_chart(initial, tmp_path)
    late = initial.assign(
        date=initial["date"] + pd.Timedelta(days=3),
        window_start=initial["window_start"] + pd.Timedelta(days=3),
    )
    with pytest.raises(ValueError, match="two consecutive days"):
        polling.make_chart(pd.concat([initial, late]), tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not polling.SAVED_POLLS.exists(), reason="Saved polling snapshot is not available")
def test_saved_average_reconciles_every_day_party_and_contributor_to_the_complete_source():
    raw = polling.validate_polls(pd.read_csv(polling.SAVED_POLLS, keep_default_na=False))
    saved = polling.validate_average(pd.read_csv(
        polling.SAVED_AVERAGES, keep_default_na=False, float_precision="round_trip",
    )).set_index(["date", "party_id"])
    eligible = raw[raw["exclusion_reason"].eq("")].to_dict("records")
    dates = set()
    for date in pd.date_range(min(row["fieldwork_end"] for row in eligible),
                              max(row["fieldwork_end"] for row in eligible)):
        window = [row for row in eligible
                  if date - pd.Timedelta(days=29) <= row["fieldwork_end"] <= date]
        firms = {}
        for row in window:
            firm = firms.setdefault(row["pollster_id"], [])
            if not firm or row["fieldwork_end"] > firm[0]["fieldwork_end"]:
                firms[row["pollster_id"]] = [row]
            elif row["fieldwork_end"] == firm[0]["fieldwork_end"]:
                firm.append(row)
        if len(firms) < 3:
            continue
        dates.add(date)
        ids = sorted(row["poll_id"] for firm in firms.values() for row in firm)
        for party in polling.PARTIES:
            expected = mean(mean(row[party] for row in firm) for firm in firms.values())
            observed = saved.loc[(date, party)]
            assert observed["value"] == pytest.approx(expected, abs=1e-12)
            assert json.loads(observed["poll_ids"]) == ids
            assert observed["pollster_count"] == len(firms)
            assert observed["poll_count"] == len(ids)
            assert observed["window_poll_count"] == len(window)
    assert set(saved.index.get_level_values("date")) == dates
