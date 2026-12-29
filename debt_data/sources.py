"""Official UK debt snapshots, OECD monthly yields and daily UK gilt yields."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import math
import re
import subprocess

from bs4 import BeautifulSoup
import pandas as pd
from pandas.tseries.holiday import (
    AbstractHolidayCalendar, EasterMonday, GoodFriday, Holiday, MO,
    next_monday, next_monday_or_tuesday,
)
from pandas.tseries.offsets import DateOffset
import requests

from europe_data._http import get_text

DEBT_URL = (
    "https://www.ons.gov.uk/economy/governmentpublicsectorandtaxes/"
    "publicsectorfinance/timeseries/hf6x/pusf"
)
ONS_CSV = "https://www.ons.gov.uk/generator"
DEBT_METRIC = "public_sector_net_debt_pct_gdp"
YIELD_METRIC = "government_bond_yield_10y"
YIELD_SERIES = {
    "United Kingdom": "IRLTLT01GBM156N",
    "United States": "IRLTLT01USM156N",
    "Germany": "IRLTLT01DEM156N",
    "France": "IRLTLT01FRM156N",
    "Italy": "IRLTLT01ITM156N",
}
FIELDS = ["date", "country", "metric", "value", "unit", "source", "series_id"]
START = "2000-01-01"
DAILY_METRIC = "uk_gilt_yield_10y_daily"
DAILY_SERIES = "IUDMNPY"
DAILY_URL = (
    "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
    "?csv.x=yes&Datefrom=01/Jan/2000&Dateto=now&SeriesCodes=IUDMNPY"
    "&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N"
)


class _UKBankHolidays(AbstractHolidayCalendar):
    """England and Wales bank holidays for the daily series' 2000+ coverage."""

    rules = [
        Holiday("New Year", month=1, day=1, observance=next_monday),
        GoodFriday, EasterMonday,
        Holiday("Early May", month=5, day=1, offset=DateOffset(weekday=MO(1))),
        Holiday("Spring", month=5, day=31, offset=DateOffset(weekday=MO(-1))),
        Holiday("Summer", month=8, day=31, offset=DateOffset(weekday=MO(-1))),
        Holiday("Christmas", month=12, day=25, observance=next_monday),
        Holiday("Boxing Day", month=12, day=26, observance=next_monday_or_tuesday),
    ]


def _uk_bank_holidays(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    holidays = _UKBankHolidays().holidays(start=start, end=end)
    # Moved holidays and exceptional closures during the series' coverage.
    moved = {"2002-05-27": "2002-06-04", "2012-05-28": "2012-06-04",
             "2020-05-04": "2020-05-08", "2022-05-30": "2022-06-02"}
    extra = ["2002-06-03", "2011-04-29", "2012-06-05", "2022-06-03",
             "2022-09-19", "2023-05-08"]
    holidays = holidays.difference(pd.to_datetime(list(moved)))
    additions = pd.to_datetime([*moved.values(), *extra])
    return holidays.union(additions[(additions >= start) & (additions <= end)])


def parse_daily_yields(text: str) -> pd.DataFrame:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    fields = [
        str(field).lstrip("\ufeff").strip() if field is not None else ""
        for field in (reader.fieldnames or [])
    ]
    if fields != ["DATE", DAILY_SERIES]:
        raise ValueError("Unexpected Bank of England daily 10-year par-yield columns")
    rows = []
    seen = set()
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Malformed Bank of England daily yield: {row!r}")
        date = datetime.strptime(row["DATE"], "%d %b %Y").strftime("%Y-%m-%d")
        if date in seen:
            raise ValueError(f"Duplicate Bank of England daily yield: {date}")
        seen.add(date)
        if row[DAILY_SERIES].strip() in {"", ".."}:
            continue
        rows.append({
            "date": date, "country": "United Kingdom", "metric": DAILY_METRIC,
            "value": _number(row[DAILY_SERIES]), "unit": "percent per annum",
            "source": "Bank of England, daily 10-year nominal par gilt yield",
            "series_id": DAILY_SERIES,
        })
    if not rows:
        raise ValueError("Bank of England returned no daily gilt yields")
    return pd.DataFrame(rows)


def validate_daily(
    frame: pd.DataFrame, previous: pd.DataFrame | None = None, *,
    require_recent: bool = False, as_of: pd.Timestamp | None = None,
    check_only: bool = False,
) -> pd.DataFrame:
    if not set(FIELDS).issubset(frame.columns) or frame.empty or frame[FIELDS].isna().any().any():
        raise ValueError("Daily gilt-yield data has missing fields or observations")
    frame = frame[FIELDS].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="raise")
    frame["value"] = pd.to_numeric(frame["value"], errors="raise")
    today = pd.Timestamp(as_of if as_of is not None else datetime.now(timezone.utc).date())
    if (
        not frame["value"].map(math.isfinite).all()
        or frame["date"].duplicated().any()
        or frame["date"].dt.dayofweek.ge(5).any()
        or frame["date"].lt(START).any()
        or frame["date"].gt(today).any()
        or not frame["country"].eq("United Kingdom").all()
        or not frame["metric"].eq(DAILY_METRIC).all()
        or not frame["series_id"].eq(DAILY_SERIES).all()
        or not frame["unit"].eq("percent per annum").all()
    ):
        raise ValueError("Invalid daily gilt-yield dates, values, series or units")
    counts = frame.groupby(frame["date"].dt.year).size()
    if any(counts.get(year, 0) < 200 for year in range(2000, 2026)):
        raise ValueError("Daily gilt-yield source lost historical annual coverage")
    if previous is not None:
        old = pd.to_datetime(previous["date"], errors="raise")
        if not old.isin(frame["date"]).all():
            raise ValueError("Daily gilt-yield refresh lost previously published observations")
    if require_recent:
        latest = frame["date"].max().normalize()
        weekdays = pd.bdate_range(latest + pd.Timedelta(days=1), today.normalize())
        working_days = weekdays.difference(_uk_bank_holidays(latest, today.normalize()))
        if len(working_days) > 5:
            message = (
                "Bank of England daily gilt yields are more than five UK working days old "
                f"(latest {latest:%Y-%m-%d}, checked {today:%Y-%m-%d})"
            )
            if not check_only or previous is None or previous.empty:
                raise ValueError(message)
            print(f"::warning::{message}. This delay would block publication.", flush=True)
    return frame.sort_values("date").reset_index(drop=True)


def fetch_daily() -> pd.DataFrame:
    # The Bank's download server rejects requests' client; curl serves the public CSV.
    result = subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--location",
         "--max-time", "90", "--retry", "2", DAILY_URL],
        capture_output=True, text=True, check=True, timeout=300,
    )
    # The caller checks freshness alongside coverage of the published history.
    return parse_daily_yields(result.stdout)


def _number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite debt or bond-yield observation: {value!r}")
    return number


def parse_debt(text: str) -> list[dict]:
    records = list(csv.reader(io.StringIO(text)))
    metadata = {row[0]: row[1] for row in records if len(row) == 2}
    if (
        metadata.get("CDID") != "HF6X" or metadata.get("Source dataset ID") != "PUSF"
        or metadata.get("Unit") != "%"
        or "Net Debt (excluding public sector banks)" not in metadata.get("Title", "")
    ):
        raise ValueError("ONS response is not the expected public-sector net-debt/GDP series")
    rows = []
    seen = set()
    for record in records:
        if not record or not re.fullmatch(r"\d{4} [A-Z]{3}", record[0]):
            continue
        if len(record) != 2:
            raise ValueError(f"Malformed ONS monthly debt observation: {record!r}")
        date = datetime.strptime(record[0], "%Y %b").strftime("%Y-%m-%d")
        if date in seen:
            raise ValueError(f"Duplicate ONS monthly debt observation: {date}")
        seen.add(date)
        if record[1] == "" or date < START:
            continue
        rows.append({
            "date": date, "country": "United Kingdom", "metric": DEBT_METRIC,
            "value": _number(record[1]), "unit": "percent of GDP",
            "source": "ONS, Public sector finances, HF6X", "series_id": "HF6X",
        })
    if not rows:
        raise ValueError("ONS returned no monthly debt observations from 2000 onward")
    return rows


def parse_yields(html: str, country: str, series_id: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    metadata = {}
    for table in soup.find_all("table"):
        if table.get("id") == "data-table-observations":
            continue
        for row in table.find_all("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])]
            if len(cells) == 2:
                metadata[cells[0]] = cells[1]
    if (
        metadata.get("Series ID") != series_id or metadata.get("Units") != "Percent"
        or metadata.get("Frequency") != "Monthly"
        or metadata.get("Source") != "Organization for Economic Co-operation and Development"
        or "10-Year" not in metadata.get("Title", "")
        or country not in metadata.get("Title", "")
    ):
        raise ValueError(f"Unexpected OECD/Federal Reserve yield-series metadata: {series_id}")
    table = soup.find("table", id="data-table-observations")
    if table is None:
        raise ValueError(f"Missing Federal Reserve observations table: {series_id}")
    records = [
        [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])]
        for row in table.find_all("tr")
    ]
    if not records or records[0] != ["DATE", "VALUE"]:
        raise ValueError(f"Unexpected Federal Reserve observations columns: {series_id}")
    rows = []
    seen = set()
    for record in records[1:]:
        if len(record) != 2 or not re.fullmatch(r"\d{4}-\d{2}-01", record[0]):
            raise ValueError(f"Malformed monthly government-bond yield: {record!r}")
        date = datetime.strptime(record[0], "%Y-%m-%d").strftime("%Y-%m-%d")
        if date in seen:
            raise ValueError(f"Duplicate monthly government-bond yield: {series_id} {date}")
        seen.add(date)
        if record[1] in {"", "."} or date < START:
            continue
        rows.append({
            "date": date, "country": country, "metric": YIELD_METRIC,
            "value": _number(record[1]), "unit": "percent per annum",
            "source": "OECD Main Economic Indicators, via Federal Reserve Bank of St. Louis",
            "series_id": series_id,
        })
    if not rows:
        raise ValueError(f"No government-bond yields from 2000 onward: {series_id}")
    return rows


def validate(frame: pd.DataFrame, previous: pd.DataFrame | None = None) -> pd.DataFrame:
    if not set(FIELDS).issubset(frame.columns) or frame[FIELDS].isna().any().any():
        raise ValueError("Debt and borrowing-cost data has missing fields")
    frame = frame[FIELDS].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="raise")
    frame["value"] = pd.to_numeric(frame["value"], errors="raise")
    if (
        not frame["value"].map(math.isfinite).all()
        or frame.duplicated(["metric", "country", "date"]).any()
        or frame["date"].dt.day.ne(1).any()
    ):
        raise ValueError("Invalid values, duplicate months or non-monthly debt/yield data")
    expected = {(DEBT_METRIC, "United Kingdom"): ("HF6X", "percent of GDP")}
    expected.update({
        (YIELD_METRIC, country): (code, "percent per annum")
        for country, code in YIELD_SERIES.items()
    })
    groups = frame.groupby(["metric", "country"])
    if set(groups.groups) != set(expected):
        raise ValueError("Debt analysis is missing required series or contains unexpected series")
    baseline = pd.date_range(START, "2025-12-01", freq="MS")
    for key, sub in groups:
        code, unit = expected[key]
        if not sub["series_id"].eq(code).all() or not sub["unit"].eq(unit).all():
            raise ValueError(f"Incompatible debt/yield series or units: {key}")
        if missing := baseline.difference(pd.DatetimeIndex(sub["date"])).tolist():
            raise ValueError(f"Debt/yield source lost historical coverage: {key} {missing[:5]}")
    if previous is not None:
        old = previous[["metric", "country", "date"]].copy()
        old["date"] = pd.to_datetime(old["date"], errors="raise")
        current_keys = pd.MultiIndex.from_frame(frame[["metric", "country", "date"]])
        if not pd.MultiIndex.from_frame(old).isin(current_keys).all():
            raise ValueError("Debt/yield refresh lost previously published observations")
    return frame.sort_values(["metric", "country", "date"]).reset_index(drop=True)


def fetch() -> pd.DataFrame:
    debt = get_text(ONS_CSV, params={
        "format": "csv",
        "uri": "/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/hf6x/pusf",
    }, timeout=90)
    rows = parse_debt(debt)
    for country, series_id in YIELD_SERIES.items():
        rows.extend(parse_yields(
            get_text(
                f"https://fred.stlouisfed.org/data/{series_id}", timeout=90,
                headers={"Accept": "text/html", "User-Agent": requests.utils.default_user_agent()},
            ),
            country, series_id,
        ))
    return validate(pd.DataFrame(rows))
