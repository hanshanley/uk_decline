<div align="center">
  <h1>Social, Economic, and Political Change in the United Kingdom</h1>
  <p>
    <a href="#uk-since-2007">Overview</a> ·
    <a href="#explore-the-evidence">Analyses</a> ·
    <a href="#setup">Setup</a> ·
    <a href="https://www.themarginoferror.com/uk_decline/">Live site</a>
  </p>
</div>

---

## UK since 2007

The overview combines eight source-backed indicators, including official statistics,
charity administrative counts and a constructed tuition-fee series. It uses 2007 as
the common framing; each panel uses its own available baseline and latest year.
It is not a composite index or an exhaustive measure of UK performance. Colours
describe the selected direction of change between endpoints, not the latest annual trend.
The overview uses **year-only labels**: financial and academic years use their
starting year; pooled trust surveys and CSEW periods use their ending year.
Monthly waiting-list and company counts use the latest available snapshot in
each year. These periods are not interchangeable annual observations.

<p align="center">
  <img src="outputs/uk_decline_scorecard.png" width="1200" alt="Eight source-backed indicators showing change in the UK since 2007">
</p>

The GDP comparison uses **constant-price purchasing-power parity (PPP)**, not
market-exchange-rate dollars. 

## Explore the evidence

**Economy and living standards:** [GDP and incomes](europe_data/README.md),
[stock markets](markets_data/README.md), [sterling](sterling_data/README.md),
[trade](trade_data/README.md), [London's economy](london_data/README.md), and
[purchasing power parity](ppp_data/README.md).
[Government debt and borrowing costs](debt_data/README.md) distinguish the UK
public-debt stock relative to GDP from market yields on government bonds.
[Unemployment and youth unemployment](unemployment_data/README.md) compare the UK
with EU and US reference rates in separate charts, with explicit age bands,
labour-force denominators and reference periods.

**Public services and infrastructure:** [austerity](austerity_data/README.md),
[NHS performance](nhs_data/README.md), and [rail performance](rail_data/README.md).
[Infrastructure investment, research funding and defence](investment_data/README.md)
compare five distinct spending measures as shares of GDP, with source limitations explicit.

**Household pressure:** [tax](tax/README.md), [tuition](tuition/README.md), and
[food-bank use](foodbank_data/README.md).

**Population and institutions:** [migration](uk_migration/README.md),
[ageing](age_data/README.md), [crime](crime_data/README.md), and
[institutional trust](trust_data/README.md).

## Working with the charts

Each analysis is a self-contained pipeline with its own methodology, caveats, charts, and
primary-source citations. The complete figure collection is in [`outputs/`](outputs).

Separate [page-background versions](outputs/page_background) use **#F5F5F5** to
match the article background. Filenames and analysis folders mirror the originals;
only opaque background pixels change, preserving chart colours, labels, dimensions
and transparency. Original plots are unchanged. Regenerate these copies after
rendering charts with:

```bash
./.venv/bin/python -m scripts.export_page_plots
```

Automatic source refreshes regenerate these versions too.

## Automatic updates

The enabled [Update site workflow](.github/workflows/update-site.yml) is scheduled
for **Monday at 06:37 UTC** on `master`. It runs every source group in
`scripts/refresh_data.py`, including household and industrial energy prices,
polling, and all income and inflation comparison variants. It regenerates the
overview, hover-data sidecars and page-background copies as well.

Every retained original PNG and its sidecar must be regenerated before the
complete-refresh date advances. Source failures, lost required coverage or stale
figures stop publication. A partial `--only` run does not claim a complete refresh.
The workflow tests and builds the result before pushing refreshed inputs.

At the start of a year, the World Bank age structure series and US tuition
CPI may still lack the previous year's annual release. Automatic refreshes
allow one entirely absent trailing year for each source and use live data
through the prior year. Age pyramids follow the structure series' end year.
If you specify `--end`, age data must cover that year. Partial age releases,
missing historical years and loss of a published year still block publication.

Source JSON, HTML, spreadsheet and streamed downloads share bounded transient-error
retries: at most five attempts, cache revalidation on retry, and immediate failure
for permanent HTTP errors. World Bank indicator endpoints also recover boundedly
from intermittent HTTP 400 rejections of valid queries; structured API errors
still fail immediately. These rejections include bounded response diagnostics
and trigger the existing atomic country/year partition recovery.
Rate-limit and service-unavailable `Retry-After` delays
are honoured up to 60 seconds. Existing host checks, download limits and Northern
Ireland request pacing remain enforced; interrupted streams restart from zero.
Failure-injection tests cover production transport entry points and prevent source
modules from bypassing the shared Python HTTP policy. The Bank of England retains
its separately bounded curl transport for provider compatibility.
Trade, crime and stock-market refreshes also reject lost historical observations,
duplicate keys and nonfinite values before replacing their published CSVs.
Their complete source CSVs are tracked so these checks retain the previous
successful history on a fresh GitHub runner, not just on a developer's machine.

Full refreshes first download the official WDI database-2 and WGI database-3 CSV
archives from `databankfiles.worldbank.org`, independently of the indicator API.
Selected indicators are shared between source subprocesses in a new temporary
directory for that refresh only. The directory is deleted afterward and never
restored from a previous run. GDP, markets, trade, broad age structure and governance
and military expenditure retain their existing definitions, countries and years. Missing year columns,
country profiles, duplicate records or nonfinite values reject the bulk query;
an unavailable or invalid archive tries the live API, never saved observations.

Homicide comparisons, migration background series, tuition FX/CPI and purchasing-power
comparisons also use this fresh WDI archive. Their API path shares complete-page
validation and bounded country/year partition recovery; malformed pagination fails
before any partial indicator is returned. PIP survey incomes use their separate API.

If PIP's country-list or targeted survey endpoint exhausts transient-error retries,
income refreshes request fresh all-country PIP surveys and filter locally. Both
paths retain the 2021 PPP vintage, national observed surveys and original welfare
definitions. If both all-year queries fail transiently, fresh annual all-country
queries recover the requested years with the same parameters. Malformed annual
responses or any failed year still block publication.

All World Bank clients use the same pooled HTTP helper, including trade, homicide,
age structure and population pyramids. Requests revalidate cached responses from
the first attempt and retry network/HTTP failures up to five times with backoff.
Retries preserve the country, year, indicator, source database and pagination
parameters. Persistent upstream failures still stop publication; saved data is
not substituted for a successful live refresh.
GDP, stock-market, trade, age-structure, population-pyramid and governance queries split transiently
failing country/year ranges into smaller equivalent live queries. Pages are
buffered until complete, so restarting a query cannot duplicate partial results;
an indivisible query still has at most five attempts and must succeed.
Population-pyramid counts explicitly request their existing World Bank database 16;
governance estimates retain database 3. Tuition/BLS JSON requests share the central
revalidation policy while still retrying only transient failures.
Pyramid counts prefer the official, freshly downloaded HNP database-16 CSV archive
on the World Bank's separate download host, avoiding hundreds of fragile API calls.
Every requested country/year/age/sex cell must be present and valid; an unavailable
or invalid archive retries the same live database through the API, never saved data.
The offline suite blocks external HTTP so incomplete mocks cannot turn validation
into an accidental, flaky live-source check; loopback test servers remain allowed.

Tuesday-Sunday runs at the same scheduled time check all live sources, tests and
the site build without committing or deploying. Manual `source_check_only` runs
do the same on any branch; `refresh_data` on a non-`master` branch also checks
without publishing. Only `master` may publish, and check-only takes precedence
when both inputs are enabled. Pending runs queue instead of replacing one another.

The live host, `hanshanley/margin_of_error`, independently checks out the latest
`master` and is scheduled to republish at **09:20 and 21:20 UTC each day**. This
picks up weekly refresh commits without relying on a workflow-authored push to
trigger another workflow. GitHub can delay scheduled runs; these are scheduled
times, not exact publication guarantees.

The host fingerprints the staged UK downloads and verifies their live bytes after
deployment. A green Pages API response alone is not sufficient. Stale content or
a failed deployment gets one delayed, deployment-only retry; an unverified retry
fails without rerunning the data refresh.

Regression tests check that every public analysis has a refresh command and that
the default energy command fetches both household and industrial data and renders
every energy chart registered on the website.

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

Pandas is pinned to the validated parser release so scheduled updates do not
silently change spreadsheet parsing. Its upgrade requires rerunning the tests
and a complete source refresh; ORR header matching tolerates multiline ODS cells.

Each analysis runs as a module from the repo root, e.g.:

```bash
./.venv/bin/python -m europe_data.fetch_data      # fetch data -> data/
./.venv/bin/python -m europe_data.plot_uk_decline # figures -> outputs/gdp_income/
./.venv/bin/python -m markets_data                # UK vs US markets -> outputs/stock_markets/
./.venv/bin/python -m austerity_data              # austerity -> outputs/austerity/
./.venv/bin/python -m debt_data                   # debt/GDP and bond yields -> outputs/debt/
./.venv/bin/python -m unemployment_data           # UK overall and youth unemployment -> outputs/unemployment/
./.venv/bin/python -m foodbank_data               # food-bank use -> outputs/food_banks/
./.venv/bin/python -m sterling_data               # pound exchange rates -> outputs/sterling/
./.venv/bin/python -m trade_data                  # trade share of GDP -> outputs/trade/
./.venv/bin/python -m nhs_data                    # NHS -> outputs/nhs/
./.venv/bin/python -m rail_data                   # London rail delays -> outputs/rail/
./.venv/bin/python -m london_data                 # London's share of UK GDP -> outputs/london/
./.venv/bin/python -m crime_data                  # crime trend & homicide -> outputs/crime/
./.venv/bin/python -m ppp_data                    # PPP alternative view -> outputs/ppp/
```

See each analysis's README for its exact commands and full source citations.

## Data integrity
No API keys are required. Derived measures, source-published estimates, method breaks and coverage limitations 
are documented in each analysis. Downloaded/intermediate data generally lives under `data/`
(git-ignored, regenerable); cited historical input snapshots are tracked where needed.
The curated figures are under `outputs/` . Series reflecttheir available source vintages; 
revisions and missing observations can change future releases.
