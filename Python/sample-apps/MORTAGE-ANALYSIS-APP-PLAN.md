# Mortgage Analysis App — Plan

A sample Flask web app for a mortgage company. It keeps customers' mortgage applications in a SQLite database, together with the loan officers' notes analysing each applicant. In the web page you pick an analysis and some filters, then click **Analyze Data**. Behind the scenes, SQL extracts the data, Pandas applies the underwriting business rules, and the result appears on the page as a set of light-green boxes, one per report section, with real tables.

The app lives in `mortgage-analysis-app/` next to this plan. All data is **synthetic**, and the risk formulas are simplified models for learning. This is not real underwriting guidance.

---

## 1. Goals

1. **Show a realistic Pandas + SQL workflow.** SQL does what databases are good at: joining 8 tables and filtering with a parameterized `WHERE`. Pandas does what DataFrames are good at: vectorized business rules, `groupby`, `merge`, `pd.cut`, `crosstab`, `pivot_table` and text formatting.
2. **Model the questions a loan officer actually asks:**
   - Is the applicant credit-worthy?
   - Where does their income come from, and how stable is it?
   - How risky is the property? How likely is its price to fall?
   - How likely is the borrower to lose their job?
   - If the bank has to foreclose, what percentage of principal does it lose?
3. **Store the loan officer's own analysis.** Each application gets mortgage notes with ratings, estimates and narrative, so the app can compare human judgement against the model.
4. **Be transparent.** A "Show SQL & Pandas steps" option prints every SQL query and every Pandas step used to build a report.
5. **A clear, readable page.** The same navy top bar as the project's documents, the form in a light-blue panel with a dark-blue border, and each section of the result in its own light-green box. Text and tables wrap, so nothing ever scrolls sideways. Copy / Download still give the plain-text report.

---

## 2. Architecture

```
Browser (templates/index.html)
   │  analysis type + filters + scenario  ──►  POST /api/analyze (JSON)
   ▼
app.py (Flask)
   │
   ▼
analysis.py  ── run_analysis()
   │
   ├─ 1. SQL     APPLICATIONS_SQL: 8-table join, WHERE built from the filters (parameterized)
   ├─ 2. SQL     EMPLOYMENT_SQL: every income source + its industry layoff rate
   ├─ 3. Pandas  income_summary(): groupby customer → total / verified / secondary income
   ├─ 4. Pandas  merge income onto applications
   ├─ 5. Pandas  compute_metrics(): payment, DTI, LTV, reserves, job-loss & price-fall odds,
   │             foreclosure loss (LGD), probability of default (PD), expected loss, risk grade
   ├─ 6. Pandas  apply_rules(): 8 hard rules + 9 warnings → system decision and reasons
   ├─ 7. SQL     mortgage notes (for the Notes Review and Applicant reports)
   └─ 8. Pandas  the chosen report: groupby / crosstab / pivot_table → formatted text
   │
   ▼
{ text, blocks, rows, seconds }  ──►  blocks drawn as green boxes; text kept for Copy / Download
```

### Folder layout

| File | Purpose |
|---|---|
| `app.py` | Flask routes: `/` (the page), `/api/analyze`, `/api/database` (row counts). Builds the database on first run. |
| `analysis.py` | The engine: SQL queries, `compute_metrics`, `apply_rules`, the six reports, and `Trace` (records SQL/Pandas steps). |
| `seed_data.py` | Generates the synthetic data and decides each application's status using the same rules engine. |
| `db.py` | Schema (11 tables, constraints, indexes), `connect()`, `session()`, `ensure_database()`. |
| `config.py` | Paths, port, random seed, and every underwriting threshold and model parameter. `MORTGAGE_DB` environment variable picks another database. |
| `scale_test.py` | The 100,000-applicant benchmark: Python loop vs. Pandas vs. DuckDB (section 10). |
| `templates/index.html` | The single-page UI. |
| `start.bat` | Installs missing packages, starts the server, opens the browser. |
| `requirements.txt` | `flask`, `pandas`, `numpy` |
| `data/mortgage.db` | Generated SQLite database (git-ignored; rebuilt automatically if missing). `scale_test.py` adds `data/mortgage_100k.db` and a results file. |

---

## 3. Database design (11 tables)

```
loan_officers ─┐                         ┌─ industry_risk
               │                         │
customers ─┬── mortgage_applications ──┬─┘  employment (1..n per customer) ── industry_risk
           │        │       │          │
           │        │       │          ├─ credit_profiles (1 per customer)
           │        │       │          └─ assets (1 per customer)
           │        │       └─ loan_products
           │        └─ properties ── market_conditions
           │
           └── mortgage_notes (1..n per application, written by a loan officer)
```

| Table | Rows | What it holds |
|---|---|---|
| `loan_officers` | 6 | Name, branch, NMLS id, years of experience |
| `market_conditions` | 14 | One row per city: median price, 12-month price change, volatility (1–10), months of inventory, local unemployment |
| `industry_risk` | 13 | Annual layoff rate and cyclicality per industry (feeds job-loss risk) |
| `loan_products` | 5 | 30Y/15Y fixed and 7/6 ARM conventional, FHA, Jumbo. Each has its rate, minimum credit score, maximum LTV and maximum DTI |
| `customers` | 100 | Applicant demographics and first-time-buyer flag |
| `employment` | ~120 | Every income source: employer, title, industry, type (W-2, 1099, self-employed, retired), tenure, income, verified flag, primary flag |
| `credit_profiles` | 100 | Score, bureau, delinquencies, bankruptcies, utilization, existing monthly debt |
| `assets` | 100 | Checking, savings, retirement and gift funds |
| `properties` | 100 | Address, market, type, year built, purchase price, appraised value, flood zone, HOA |
| `mortgage_applications` | 100 | Loan amount, down payment, rate, occupancy, **status** (`Open`, `Closed-Accepted`, `Closed-Rejected`), decision date and **reject reason** |
| `mortgage_notes` | ~220 | Loan officer notes (see below) |

Constraints enforce data integrity:
- A reject reason is present **if and only if** the status is `Closed-Rejected`.
- A decision date is present **if and only if** the application is closed.
- Foreign keys are switched on.

### `mortgage_notes` — the loan officer's analysis

Each application has one **Risk Assessment** note. Many also have **Follow-up** notes (documents requested, appraisal ordered and so on), and every closed application has a **Decision** note. The Risk Assessment note stores structured fields as well as narrative text:

| Field | Example |
|---|---|
| `credit_worthiness` | Strong / Adequate / Weak / Poor |
| `income_source`, `income_stability` | "Self-Employed, NOT verified" / Unstable |
| `property_risk` | Low / Moderate / High / Very High |
| `prob_price_decline_pct` | Officer's estimate of the chance of a 10%+ local price fall within a year |
| `prob_job_loss_pct` | Officer's estimate of the chance the borrower loses their income within a year |
| `est_foreclosure_loss_pct` | Officer's estimate of the % of principal lost if the bank forecloses |
| `overall_risk` | Low / Moderate / Elevated / High / Severe |
| `note_text` | Narrative with CREDIT / INCOME / PROPERTY / FORECLOSURE EXPOSURE / AFFORDABILITY / OVERALL sections |

Officers' estimates deliberately differ from the model. Each officer has a personal bias (some are optimistic, some cautious) plus random noise, so the **Notes Review** analysis has real disagreements to find.

---

## 4. Synthetic data (100 applicants)

`python seed_data.py` rebuilds the database. A fixed random seed (42) gives identical data on every rebuild.

- **Markets:** 14 cities, ranging from stable ones (Hartford, Pittsburgh: rising prices, volatility 2/10) to risky ones (Cape Coral −8.5%, Austin −6.1%, Miami and San Francisco: volatility 8–9/10).
- **Applicants:** age, family and first-time-buyer status. Primary jobs come from 12 industries plus retirees, and about 20% also have a side income (rideshare, freelance, rental, tutoring).
- **Credit:** scores are roughly normal around 712 (range 545–835). Delinquencies and bankruptcies are more common at lower scores.
- **Properties:** prices are based on each city's median. About 6% appraise 6–12% below the price. Florida properties are often in flood zones AE or VE.
- **Loans:**
  - Down payments run from 3% to 30%.
  - The product is chosen as a real lender would: Jumbo above the conforming limit, FHA for lower scores or 3.5% down, otherwise 30Y, 15Y or ARM.
  - The rate is priced up for lower scores, LTV above 80% and investment properties.
- **Statuses:** the 30 most recent applications stay **Open**. The other 70 are decided by the **same rules engine** the app uses, so every reject reason truly matches the data. Three are **officer judgement rejections** that the rules can't see (undocumented down-payment funds, missing tax transcripts, foundation damage). Current result: **39 Closed-Accepted, 31 Closed-Rejected, 30 Open.**
- **Loan officers** are assigned by territory: for example, Linda Chen covers Texas and Tom Becker covers Florida.

---

## 5. Business rules and risk model

All thresholds live in `config.py`.

### Hard rules (any failure → reject)

| Rule | Fails when |
|---|---|
| Credit score below program minimum | score < product minimum (620 conventional, 640 ARM, 580 FHA, 700 Jumbo) |
| Debt-to-income too high | back-end DTI > product maximum (45% conventional, 50% FHA, 43% Jumbo) |
| Loan-to-value too high | LTV > product maximum (97 / 95 / 90 / 96.5 / 90%) |
| Income could not be verified | less than 50% of stated income is verified |
| Insufficient cash reserves | cash covers less than 1 month of payments |
| Recent bankruptcy | bankruptcy less than 4 years ago |
| Recent delinquencies | more than 2 late payments in 24 months |
| Appraisal shortfall | appraisal more than 5% below the purchase price |
| *(decision policy)* Risk grade E | probability of default ≥ 12% |

**Warnings** (reported but not disqualifying):
- DTI above 43%
- mortgage insurance required
- thin reserves
- flood zone
- volatile market
- tenure under 2 years
- 1099 or self-employed income
- utilization above 50%
- appraisal 0–5% below price

### Risk model (all vectorized in `compute_metrics`)

| Measure | Formula (simplified) |
|---|---|
| Monthly payment (PITI) | amortized P&I + property tax 1.2% + insurance 0.35% (doubled in flood zones or Florida) + mortgage insurance (LTV > 80% or FHA) + HOA |
| DTI | front-end = PITI ÷ monthly income; back-end = (PITI + existing debts) ÷ monthly income |
| LTV | loan ÷ the lower of purchase price and appraisal |
| **Chance of job loss (12 mo)** | industry layoff rate × employment-type factor (1099 ×1.8, self-employed ×1.5, retired ×0) × tenure factor (< 1 yr ×1.8 … > 10 yrs ×0.7) × local ÷ national unemployment × scenario multiplier |
| **Chance of a 10%+ price fall (12 mo)** | 4% + 2.5% × volatility + 2% × each point of recent price decline + 1% × each month of inventory above 4 |
| **Loss if foreclosed (LGD)** | sale value after a stress price fall (each market's own severity, or the user's scenario) minus 12% foreclosure costs, compared with the loan |
| **Probability of default (PD)** | credit-band base rate (0.4% … 8%) × DTI, LTV, reserves, job-loss, negative-equity, delinquency, bankruptcy, unverified-income and investment-property multipliers |
| Double trigger | P(job loss) × P(price fall) × 1.5 correlation uplift: defaults happen mostly when both strike together |
| Expected loss | PD × LGD × loan amount |
| Risk grade | A (< 1.5%) · B (< 3%) · C (< 6%) · D (< 12%) · E (≥ 12%) |

---

## 6. The six analyses

Every analysis respects these filters: status, loan officer, state, property type, loan type and credit band.

| Analysis | What it answers | Main Pandas techniques |
|---|---|---|
| **Portfolio Overview** | Status mix and loan volume; risk profile by status; risk grade × status; credit-band mix; exposure by market; largest expected losses | `groupby().agg()`, `reindex`, `pd.crosstab(margins=True)`, `nlargest` |
| **Applicant Risk Report** | Complete write-up for one applicant: credit-worthiness, income sources, property and market, affordability, risk model, rule results, system vs. actual decision, officer estimates vs. model, every officer note | row access, notes join, side-by-side comparison frame |
| **Rejection Analysis** | Why applications were rejected (reasons split and counted); accepted vs. rejected profile; approval rate by credit band; whether the rules engine agrees with the actual decisions, listing the officer judgement calls | `str.split().explode()`, `value_counts`, transposed `groupby().mean()`, `pd.Categorical` ordering |
| **Stress Test** | Open and accepted loans under a chosen price fall and job-loss environment: baseline vs. stressed PD, loans underwater, expected loss; loss distribution; worst markets; ten most vulnerable loans | two runs of `compute_metrics`, `pd.cut` buckets, `groupby(observed=False)` |
| **Loan Officer Notes Review** | How often officers' risk ratings match the model; each officer's bias on job-loss, price-fall and foreclosure-loss estimates; what the notes say; the biggest disagreements | `drop_duplicates`, `merge`, `crosstab` of categoricals, per-officer `agg` with a lambda |
| **Loan Officer Performance** | Volume, approval rate and days to decision by officer; quality and expected loss of each officer's approved book; open pipeline by risk grade | date arithmetic, `groupby`, `pivot_table` |

---

## 7. User interface

The page started from the layout of `PDF-EXTRACT-APP\Web-App` and was then restyled:

- **Top bar:** the sticky navy bar with the RAG Champ logo and an italic yellow tagline, as in the project's documents.

- **Form panel:** light blue with a dark-blue border, holding three groups.
- **Analysis:** an analysis picker (with a one-line description of each), plus an applicant picker that is enabled only for the Applicant Risk Report.
- **Filters:** application status, loan officer, state, property type, loan type and credit band. Each dropdown is filled from the database.
- **Scenario:**
  - home price decline if foreclosed: market-based, or 5, 10, 20 or 30% everywhere
  - job-loss environment: today's economy ×1, slowdown ×1.5, recession ×2.5
  - a **Show SQL & Pandas steps** checkbox
- **Buttons:** **Analyze Data** and **Reset**.
- **Results:** a status line ("Rejection Analysis: 100 applications analyzed in 0.19s") and **Copy** / **Download .txt** buttons, then the report title and one **light-green box per section**:
  - tables are real HTML tables: numbers right-aligned, Total rows in bold, readable column headings
  - long values such as reject reasons wrap in full instead of being cut short
  - in the Applicant report, PASS / WARN / FAIL lines are coloured and the risk model is shown as label/value rows
  - nothing scrolls sideways (checked at 1280 px and 820 px wide)

  How it works: each report returns a list of pieces; `header()`, `section()`, `table()` and `frame()` return text that also carries a structured block. `run_analysis()` returns both the joined plain text and the blocks (`to_blocks()`), and the page's `render()` draws the blocks. Values are inserted with `textContent`, never as HTML.

---

## 8. How to run

```
cd C:\Daya\RAGchamp\FAST\Python\sample-apps\mortgage-analysis-app
start.bat                 (or:  python app.py)
→ http://127.0.0.1:5050
```

- The database is built automatically on the first run.
- To regenerate the data, run `python seed_data.py`. This works even while the server is running.
- Port 5050 avoids a clash with the PDF Extract app on port 5000.

---

## 9. Build phases

| Phase | Work | Status |
|---|---|---|
| 1 | Schema: 11 tables, constraints, indexes (`db.py`) | Done |
| 2 | Synthetic data generator with fixed seed, territory-based officer assignment, judgement rejections and officer notes (`seed_data.py`) | Done |
| 3 | Metrics and risk model, vectorized (`compute_metrics`) | Done |
| 4 | Business rules engine with reasons (`apply_rules`); seeding reuses it so statuses match the data | Done |
| 5 | Six text reports, with filters and scenario levers | Done |
| 6 | SQL/Pandas step tracing (`Trace`) | Done |
| 7 | Flask API and UI matching the PDF Extract app; `start.bat` | Done |
| 8 | Testing (see below) and tuning the synthetic data until the results were realistic | Done |
| 9 | Scale test with 100,000 applicants (section 10) | Done |

### Testing done
- Every analysis, with no filters, with combined filters and with filters that match nothing, through Flask's test client with **all warnings treated as errors**.
- The Applicant Risk Report (with SQL steps) for **all 100 applicants**.
- Input validation:
  - an Applicant Risk Report requested without an applicant → HTTP 400 with a message
  - a price decline above 60% → HTTP 400
- A live server on port 5050, checked over HTTP; rebuilding the database while the server is running.
- Sanity checks on the results:
  - the rules engine agrees with 67 of 70 closed decisions; the 3 exceptions are the deliberate judgement calls
  - approval rate falls with credit band
  - the recession + 30%-price-fall scenario more than doubles expected loss

### Tuning made along the way
The first data generation rejected 80% of closed applications, so several values were tuned until the mix looked like a real lender's:
- income relative to price, and debt levels
- product choice by down payment
- appraisals that mostly come in at or above the price
- reserves counting only cash (retirement balances had made every applicant look rich)
- FHA loans always carrying mortgage insurance
- partly verified income penalized less than unverified income
- PD made more sensitive to job loss and negative equity, so the stress test responds properly

---

## 10. Scale test (100,000 applicants)

`python scale_test.py` builds `data/mortgage_100k.db` with the same generator (186 MB, 221,410 notes, about 2.5 minutes, once). It then runs the identical risk model and rules three ways:
- **Python loop:** plain Python, one row at a time
- **Pandas:** the app's own `compute_metrics()` and rule masks
- **DuckDB:** the same model as one SQL query over the Pandas DataFrames

All three must agree row by row (to 12 decimal places) before any timing is printed.

Measured on Windows 11, 4 cores, 32 GB, pandas 2.2.3, DuckDB 1.2.1 (best of 3; timings vary about 20% between runs):

| 100,000 applications | Python loop | Pandas | DuckDB |
|---|---|---|---|
| Score, baseline | 5.93 s | 1.31 s | 0.58 s |
| Score, recession (30% price fall, job loss ×2.5) | 5.58 s | 1.26 s | 0.50 s |
| Aggregate (by market, grade × status) | — | 0.16 s | 0.06 s |
| Extract (8-table SQL join → Pandas) | 5.2 s | (shared) | (shared) |

**What profiling found and fixed:** the first 100K run took **30.3 s** per app request. Two causes:
- Writing a rule message for each of 248,000 failing checks cost 10.7 s. Messages are now built only for the Applicant report; decisions stay vectorized.
- A defensive deep `df.copy()` cost 0.5 s. It is now `copy(deep=False)`, which is safe because the function only adds columns.

After both fixes a request takes **12.3 s** (most of it reading from SQLite), and the Pandas model takes **1.31 s**, down from 2.54 s. The 100-applicant database and every decision were verified unchanged.

**Floating-point finding:** exactly one of 100,000 applications has a default probability of exactly 1.5%, the boundary between grades A and B. Pandas and DuckDB multiply the same factors in a different order, so they round differently in the 17th decimal place and disagree on the grade. The check reports such boundary cases by name.

To run the app itself on 100K rows: `set MORTGAGE_DB=data\mortgage_100k.db`, then `python app.py`. The applicant dropdown is capped at 2,000 entries to keep the page light.

---

## 11. Possible next steps

- **Charts:** add a chart panel (for example, expected loss by market) next to the text report.
- **Write path:** let a loan officer add a note or change a status from the UI (INSERT/UPDATE with validation).
- **What-if for one applicant:** adjust income, down payment or rate and see the decision change.
- **Polars:** add Polars as a fourth engine to the scale test (`pip install polars`).
- **LLM summary:** ask an LLM to turn an Applicant Risk Report into a short credit memo, grounded only in the report text.
- **Unit tests:** pytest cases for each hard rule and for the PD/LGD formulas using hand-calculated examples.
