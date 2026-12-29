# Government debt and borrowing costs

Three distinct questions: **how large is the UK's public debt relative to its economy,
what market interest rates apply to new borrowing, and how much of
central-government spending is used for interest on existing debt?**

## Public debt relative to GDP

![UK public-sector net debt as a share of GDP](../outputs/debt/uk_public_debt_pct_gdp.png)

The Office for National Statistics' monthly **public-sector net debt excluding
public-sector banks** series (`HF6X`, dataset `PUSF`) is used without calculating
a replacement GDP denominator. It covers the public sector, including the Bank
of England, and subtracts liquid financial assets. It is **not general-government
gross debt**, which has a different institutional scope and asset treatment.

Each point is a monthly debt snapshot relative to the ONS GDP denominator, not
the amount borrowed during the month or a calendar-year average. GDP estimates and
debt classifications can revise the historical ratio. This is an official ratio:
the GDP denominator may include ONS estimates of quarters not yet observed.
No separate forecast series is appended.

The comparison begins in 2000. The debt ratio rose sharply around the financial
crisis and pandemic; subsequent movements reflect both changes in the debt stock
and changes in nominal GDP. A falling ratio need not mean the cash debt stock fell.

## Market borrowing rates

![Recent daily UK gilt yields](../outputs/debt/uk_borrowing_costs_daily.png)

The Bank of England's **daily 10-year nominal par gilt yield** (`IUDMNPY`)
provides the recent UK view. It is a fitted yield-curve observation, shown from
2020 onward, not Bank Rate or the actual interest bill on existing debt.
The last observation's full date and value are printed above the plot.
Non-trading days and missing observations are not filled.
Publication rejects observations older than five UK working days, excluding
weekends and England and Wales bank holidays, including substitute holidays.
Nonpublishing source checks warn about a delay if the live download retains
all previously published dates. Missing history or invalid data still fails the check.

This daily series is shown separately from the international monthly comparison
below. The two sources differ in frequency and construction and are never spliced.

![Monthly government-bond yields](../outputs/debt/government_borrowing_costs.png)

The OECD's **10-year government-bond benchmark yields**, published in its Main
Economic Indicators and reproduced by the Federal Reserve Bank of St. Louis,
provide comparable monthly long-term interest-rate observations for the UK,
United States, Germany, France and Italy. UK government bonds are called **gilts**.
These are nominal annualised yields, shown as monthly averages, not a Bank Rate
series, a daily market quote or an inflation-adjusted return.

The UK yield fell to very low levels during the pandemic before rising materially
from 2022. Higher yields raise the market cost of new borrowing and refinancing,
but **do not immediately reprice every outstanding bond**. Actual interest
expenditure also depends on maturities, earlier coupons, index-linked gilts,
inflation and the public sector's other liabilities.

The countries borrow in different currencies. Differences in expected inflation,
monetary policy, term premia and credit/liquidity risk all affect yields. Do not
interpret a UK-US or UK-Germany spread as a pure measure of fiscal credibility.
Nor should net debt multiplied by the 10-year yield be presented as the actual
interest bill: neither the debt base nor the interest rate matches that calculation.

## Central/federal spending used for interest

![Interest payments as a share of central/federal government spending](../outputs/debt/debt_interest_budget_share.png)

The UK, United States, Germany, France and Italy are compared using
**central/federal government only**. State and local government budgets are not
added to either the interest bill or the spending denominator.

For each country and calendar year, the calculation is:

**100 x central/federal interest payable / that government's total expenditure.**

For the four European countries, both components come from **OECD National Accounts
Table 12, sector S1311 (central government)**: interest payable `D41`, divided by
total expenditure `OTE`. This excludes sector S1312 (state government), S1313
(local government), and separately classified social-security funds. Germany's
series is federal government, not the combined federal and state budgets.

For the US, the complete 2000–2025 line uses **BEA federal national accounts**,
distributed by FRED: annual federal monetary interest paid (`A091RC1A027NBEA`),
divided by annual federal total expenditure (`W019RC1A027NBEA`). The title,
frequency, dollar units and federal scope of both series are validated. The
European central-government series are available through 2025, but the same OECD
US series currently stops in 2024; a BEA-only US history avoids splicing one new
US observation onto a different source.

Both amounts use the same country, national currency and calendar year. Unit
multipliers are applied before division; no exchange-rate conversion or GDP
denominator is involved. Total expenditure includes current spending, investment,
interest and transfers paid by central government. It does **not** add the budgets
of the recipient state/local governments. It is not tax revenue, GDP, or the UK's
broader public-sector Total Managed Expenditure.

The comparison has complete annual coverage from **2000 through 2025 for all five
countries**, with **26 published annual values per country**.
Every endpoint is explicitly dated.
These are calendar-year national accounts, not UK April-March financial years or
US federal fiscal years. Missing observations are not filled, and 2026 onward
projections are excluded. These are published national-account estimates, not
Treasury cash-budget totals. National accounting conventions, social-insurance
classification and central-government programme responsibilities differ, so the
levels are **not a perfectly harmonised fiscal-performance ranking**.
The BEA numerator and denominator must share an update date; OECD source versions
are also checked. The CSV retains each component's exact source and retrieval date.

Interest is measured before subtracting government interest receipts. Principal
repayments are not interest. National-account timing and financial-service
adjustments can differ from cash interest outlays; relevant index-linked interest
is accrued rather than treated as a new cash coupon payment. Source estimates can be revised.
Source flags are retained in the CSV, with endpoint flags explained in the footnote
rather than appended to country labels; breaks use dotted links between genuinely
adjacent observed years, not fabricated observations.

## Sources and reproducibility

- [ONS public-sector net debt, HF6X](https://www.ons.gov.uk/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/hf6x/pusf);
  downloadable monthly CSV. Latest edition fetched: **22 September 2026**.
- OECD (2026), *Main Economic Indicators*, monthly long-term interest rates,
  percent per year, not seasonally adjusted. Published by the
  [Federal Reserve Bank of St. Louis](https://fred.stlouisfed.org/):
  [UK](https://fred.stlouisfed.org/series/IRLTLT01GBM156N),
  [US](https://fred.stlouisfed.org/series/IRLTLT01USM156N),
  [Germany](https://fred.stlouisfed.org/series/IRLTLT01DEM156N),
  [France](https://fred.stlouisfed.org/series/IRLTLT01FRM156N),
  [Italy](https://fred.stlouisfed.org/series/IRLTLT01ITM156N).
  All sources accessed **14 October 2026**.
- [Bank of England daily 10-year nominal par gilt yield, IUDMNPY](https://www.bankofengland.co.uk/boeapps/database/index.asp?SeriesCodes=IUDMNPY&UsingCodes=Y).
  The [documented CSV download interface](https://www.bankofengland.co.uk/boeapps/database/help.asp)
  is requested from January 2000 through `now`, without a fixed end date.
  Downloads use `curl`, which is available on the GitHub-hosted Ubuntu runner.
- [OECD central-government national accounts, current structure](https://sdmx.oecd.org/public/rest/v1/dataflow/OECD.SDD.NAD/DSD_NASEC10@DF_TABLE12/latest?references=none):
  sector `S1311`, annual `D41` payable and `OTE`, current-price national currency.
  The parser rejects general-government `S13`, state/local sectors and other
  definitions rather than silently relabelling them as central government.
- BEA annual federal national accounts via FRED:
  [federal interest](https://fred.stlouisfed.org/series/A091RC1A027NBEA) and
  [federal total expenditure](https://fred.stlouisfed.org/series/W019RC1A027NBEA).
  Both are annual, not seasonally adjusted, billions of current dollars.
  [BEA's government-spending definitions](https://www.bea.gov/help/faq/552) and
  [comparison of government-finance and national-account conventions](https://apps.bea.gov/scb/other/comparing-gfs-and-bea-estimates.htm)
  explain why these should not be confused with Treasury cash-budget outlays.

```bash
./.venv/bin/python -m debt_data
./.venv/bin/python -m debt_data --from-csv data/debt_borrowing_long.csv
```

The tracked [long-format CSV](../data/debt_borrowing_long.csv) contains date,
country, metric, value, unit, source and series identifier. Monthly dates are
labelled with the first day of the reference month; this does not turn a monthly
average or month-end debt snapshot into a daily observation.
The separate [daily UK CSV](../data/uk_gilt_yields_daily.csv) uses actual observation
dates and the same explicit source and unit fields. Both tables are saved for offline
reconstruction; `--daily-csv` can select an alternative daily input path.
The [annual interest-budget CSV](../data/debt_interest_budget.csv) stores every
percentage, its unrounded interest and expenditure amounts in national currency,
both series identifiers, source status, both component URLs and retrieval time.
`--interest-csv` selects an alternative annual input/output path.

The **Monday 06:37 UTC** full refresh includes this analysis, including the daily
UK source and the international annual interest comparison. All sources must be
downloaded and validated before outputs are replaced. Wrong series, wrong units,
duplicate observations, non-finite values, missing published 2000-2025 coverage,
or loss of any previously saved observation stop the refresh. A live daily-yield
response more than seven calendar days old also blocks publication; offline
rebuilds do not impose this freshness check. Missing source observations are never
interpolated, and chart lines do not bridge absent months or business days.
The annual comparison also requires both same-country/year components, matching
currencies and central/federal scope, a positive expenditure denominator and
complete previously published annual coverage. Forecast flags block inclusion.

All four figures are embedded in the public topic page. This documentation
and the underlying data remain on GitHub, not in a duplicated website methods section.
