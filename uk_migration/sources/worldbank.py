"""World Bank WDI client: UK migrant stock and net-migration backdrop.

Provides the long historical context that the flow-based UK sources lack:
  * ``SM.POP.TOTL``    -> international migrant stock (people)
  * ``SM.POP.TOTL.ZS`` -> international migrant stock (% of population)
  * ``SM.POP.NETM``    -> net migration (people; modelled annual estimate)

No API key required. Only the UK (``GBR``) is fetched.
"""

from __future__ import annotations

from datetime import datetime

from europe_data._http import get_json
from europe_data._worldbank import observations

from .. import schema

BASE = "https://api.worldbank.org/v2"
SOURCE = "World Bank WDI"

# indicator -> (metric, category, unit, legality, flow_type)
INDICATORS: dict[str, tuple[str, str, str, str, str]] = {
    "SM.POP.TOTL": ("migrant_stock", "all", "people", schema.TOTAL, schema.STOCK),
    "SM.POP.TOTL.ZS": ("migrant_stock_pct", "all", "% of population", schema.TOTAL, schema.STOCK),
    "SM.POP.NETM": ("net_migration_wb", "all", "people", schema.TOTAL, schema.NET),
    # UK total population — real denominator for population-normalising the flow series.
    "SP.POP.TOTL": ("uk_population", "all", "people", schema.TOTAL, schema.STOCK),
}


def _fetch_indicator(indicator: str, start: int, end: int) -> list[dict]:
    metric, category, unit, legality, flow_type = INDICATORS[indicator]
    out: list[dict] = []
    for record in observations(indicator, ["GBR"], start, end, download=get_json):
        value = record.get("value")
        if value is None:
            continue
        out.append(
            schema.row(
                period=int(record["date"]),
                metric=metric,
                value=float(value),
                unit=unit,
                legality=legality,
                flow_type=flow_type,
                source=SOURCE,
                category=category,
            )
        )
    return out


def fetch(start: int = 1960, end: int | None = None) -> list[dict]:
    """Fetch UK migrant-stock and net-migration backdrop rows (tidy schema)."""
    if end is None:
        end = datetime.now().year
    out: list[dict] = []
    for indicator in INDICATORS:
        rows = _fetch_indicator(indicator, start, end)
        if not rows:
            raise RuntimeError(f"World Bank returned no observations for {indicator}")
        out.extend(rows)
    return out
