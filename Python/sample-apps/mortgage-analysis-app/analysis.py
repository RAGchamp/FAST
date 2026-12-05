"""The analysis engine: SQL pulls the data out of SQLite, Pandas applies the business rules and
builds each text report.

Flow for every request:
  1. SQL   - one joined query fetches the applications that match the filters (WHERE clause).
  2. SQL   - a second query fetches every income source with its industry layoff rate.
  3. Pandas- groupby/merge rolls income up to one row per applicant and joins it on.
  4. Pandas- compute_metrics() adds payment, DTI, LTV, reserves, job-loss and price-decline odds,
             default probability, foreclosure loss and a risk grade - all vectorized, no row loops.
  5. Pandas- apply_rules() runs the underwriting rules and records pass/fail with reasons.
  6. Pandas- the chosen report groups, pivots and formats the result as plain text.
"""
import inspect
import linecache
import os
import time
from textwrap import dedent

import numpy as np
import pandas as pd

import config
from db import connect, session

STATUSES = ["Open", "Closed-Accepted", "Closed-Rejected"]

ANALYSES = {
    "portfolio": "Portfolio Overview",
    "applicant": "Applicant Risk Report",
    "rejections": "Rejection Analysis",
    "stress": "Stress Test (price fall + job loss)",
    "notes": "Loan Officer Notes Review",
    "officers": "Loan Officer Performance",
}

APPLICATIONS_SQL = """
SELECT a.application_id, a.application_number, a.application_date, a.status,
       a.decision_date, a.reject_reason, a.occupancy_type,
       a.loan_amount, a.down_payment, a.interest_rate_pct,
       c.customer_id, c.first_name || ' ' || c.last_name AS applicant_name,
       c.date_of_birth, c.marital_status, c.dependents, c.first_time_buyer,
       cp.credit_score, cp.bureau, cp.delinquencies_24m, cp.bankruptcies_7y,
       cp.years_since_bankruptcy, cp.credit_utilization_pct, cp.monthly_debt_payments,
       s.checking_balance + s.savings_balance AS liquid_assets,
       s.retirement_balance, s.gift_funds,
       p.street_address, p.property_type, p.year_built, p.purchase_price,
       p.appraised_value, p.flood_zone, p.hoa_monthly,
       m.city, m.state, m.price_change_12m_pct, m.volatility_index,
       m.months_of_inventory, m.local_unemployment_pct,
       lp.product_name, lp.loan_type, lp.term_years, lp.min_credit_score,
       lp.max_ltv_pct, lp.max_dti_pct,
       o.officer_id, o.first_name || ' ' || o.last_name AS officer_name, o.branch
FROM mortgage_applications a
JOIN customers         c  ON c.customer_id  = a.customer_id
JOIN credit_profiles   cp ON cp.customer_id = a.customer_id
JOIN assets            s  ON s.customer_id  = a.customer_id
JOIN properties        p  ON p.property_id  = a.property_id
JOIN market_conditions m  ON m.market_id    = p.market_id
JOIN loan_products     lp ON lp.product_id  = a.product_id
JOIN loan_officers     o  ON o.officer_id   = a.officer_id
{where}
ORDER BY a.application_date
"""

EMPLOYMENT_SQL = """
SELECT e.employment_id, e.customer_id, e.employer, e.job_title, e.industry,
       e.employment_type, e.years_in_role, e.annual_income, e.income_verified,
       e.is_primary, ir.annual_layoff_rate_pct, ir.cyclicality
FROM employment e
JOIN industry_risk ir ON ir.industry = e.industry
"""

NOTES_SQL = """
SELECT n.note_id, n.application_id, n.note_date, n.note_type,
       n.credit_worthiness, n.income_source, n.income_stability, n.property_risk,
       n.prob_price_decline_pct, n.prob_job_loss_pct, n.est_foreclosure_loss_pct,
       n.overall_risk, n.note_text,
       o.first_name || ' ' || o.last_name AS note_officer
FROM mortgage_notes n
JOIN loan_officers o ON o.officer_id = n.officer_id
{where}
ORDER BY n.application_id, n.note_date, n.note_id
"""

RISK_ORDER = ["Low", "Moderate", "Elevated", "High", "Severe"]


# =============================================================================== tracing

class Trace:
    """Runs SQL through pandas.read_sql_query and records each SQL and Pandas step, so the
    report can show exactly how it was produced - and where in the source code each step lives."""

    def __init__(self):
        self.steps = []     # (kind, text, location, what)

    def sql(self, conn, query, params=()):
        df = pd.read_sql_query(query, conn, params=list(params))
        text = f"[SQL] Step {len(self.steps) + 1} -> {len(df)} rows\n" + dedent(query).strip()
        if params:
            text += f"\n  params = {list(params)}"
        loc, what = _sql_source(query)
        call_loc, call_name = _caller()
        self.steps.append(("SQL", text, loc, f"{what}, run by {call_name} at line {call_loc.split(':')[1]}"))
        return df

    def pandas(self, text, prev=0):
        """Record a Pandas step and the real code behind it. prev=N: the code is the N source lines
        just above this call; prev=0: the code is the whole calling function (minus its tracing)."""
        loc, what, code = _pandas_source(prev)
        note = "\n".join("# " + line.strip() for line in text.split("\n"))
        self.steps.append(("PANDAS", f"[PANDAS] Step {len(self.steps) + 1} -> {what}\n{note}\n{code}",
                           loc, what))

    def render(self):
        """A comment header listing where each step's code lives, then the steps themselves."""
        rows = [(f"Step {i}", kind, loc, what) for i, (kind, _, loc, what) in enumerate(self.steps, 1)]
        widths = [max((len(r[c]) for r in rows), default=0) for c in range(3)]
        header = ["-- Where to find this code in the mortgage-analysis-app folder (file:lines)", "--"]
        header += [f"--   {s:<{widths[0]}}  {k:<{widths[1]}}  {l:<{widths[2]}}  {w}" for s, k, l, w in rows]
        return "\n".join(header) + "\n\n" + "\n\n".join(text for _, text, _, _ in self.steps)


_THIS_FILE = os.path.basename(__file__)


def _caller():
    """The analysis.py function that called Trace.sql -> ('file:line', 'name()')."""
    frame = inspect.stack()[2]
    return f"{_THIS_FILE}:{frame.lineno}", f"{frame.function}()"


def _pandas_source(prev):
    """The code behind a Trace.pandas call -> ('file:lines', 'description', code text)."""
    frame = inspect.stack()[2]
    name, call_line = frame.function, frame.lineno
    if prev:
        first = call_line - prev
        lines = [linecache.getline(__file__, n) for n in range(first, call_line)]
        return (f"{_THIS_FILE}:{first}" + (f"-{call_line - 1}" if prev > 1 else ""),
                f"{name}() line {first}" if prev == 1 else f"{name}() lines {first}-{call_line - 1}",
                dedent("".join(lines)).rstrip())
    lines, start = inspect.getsourcelines(frame.frame.f_code)
    return (f"{_THIS_FILE}:{start}-{start + len(lines) - 1}", f"{name}()",
            dedent("".join(_without_tracing(lines))).rstrip())


def _without_tracing(lines):
    """Drop the 'if trace:' blocks - they only describe the work, they are not part of it."""
    out, skip_indent = [], None
    for line in lines:
        indent = len(line) - len(line.lstrip())
        if skip_indent is not None:
            if not line.strip() or indent > skip_indent:
                continue
            skip_indent = None
        if line.strip() == "if trace:":
            skip_indent = indent
            continue
        out.append(line)
    return out


def _sql_source(query):
    """Which *_SQL constant a query was built from -> ('file:first-last', 'NAME_SQL')."""
    head = dedent(query).strip()[:60]
    for name, value in globals().items():
        if name.endswith("_SQL") and isinstance(value, str) and dedent(value).strip()[:60] == head:
            return f"{_THIS_FILE}:{_SQL_LINES[name]}", name
    return _THIS_FILE, "inline query"


def _constant_lines():
    """NAME_SQL -> 'first-last' line numbers of its triple-quoted definition in this file."""
    found, src = {}, open(__file__, encoding="utf-8").read().splitlines()
    for i, line in enumerate(src):
        if line.split(" = ")[0].endswith("_SQL") and line.rstrip().endswith('"""') and " = " in line:
            end = next(j for j in range(i + 1, len(src)) if src[j].strip() == '"""')
            found[line.split(" = ")[0]] = f"{i + 1}-{end + 1}"
    return found


_SQL_LINES = _constant_lines()


# =============================================================================== loading

def build_where(filters):
    clauses, params = [], []
    for key, column in (("status", "a.status"), ("officer_id", "a.officer_id"),
                        ("state", "m.state"), ("property_type", "p.property_type"),
                        ("loan_type", "lp.loan_type"), ("application_id", "a.application_id")):
        value = filters.get(key)
        if value not in (None, ""):
            clauses.append(f"{column} = ?")
            params.append(value)
    return ("WHERE " + "\n  AND ".join(clauses)) if clauses else "", params


def income_summary(emp, trace=None):
    """Roll every income source up to one row per customer."""
    emp = emp.assign(verified_income=emp["annual_income"].where(emp["income_verified"] == 1, 0.0))
    totals = emp.groupby("customer_id").agg(
        total_income=("annual_income", "sum"),
        verified_income=("verified_income", "sum"),
        income_sources=("employment_id", "count"),
    )
    primary = (emp[emp["is_primary"] == 1]
               .set_index("customer_id")[["employer", "job_title", "industry", "employment_type",
                                          "years_in_role", "annual_layoff_rate_pct", "cyclicality"]])
    secondary = emp[emp["is_primary"] == 0].groupby("customer_id")["annual_income"].sum()
    summary = totals.join(primary).join(secondary.rename("secondary_income"))
    summary["secondary_income"] = summary["secondary_income"].fillna(0.0)
    if trace:
        trace.pandas("employment.groupby('customer_id').agg(total_income=sum, verified_income=sum, "
                     "income_sources=count), then .join() the primary job and summed secondary income "
                     "-> one income row per applicant")
    return summary.reset_index()


def load_dataset(conn, filters=None, trace=None, price_decline_pct=None, job_loss_mult=1.0, messages=True):
    """Fetch, merge, compute metrics and apply rules. Returns one row per application.
    messages=False skips writing the per-row rule messages (decisions are still computed)."""
    trace = trace or Trace()
    where, params = build_where(filters or {})
    apps = trace.sql(conn, APPLICATIONS_SQL.format(where=where), params)
    # A column that is NULL in every returned row comes back as object dtype - make it numeric.
    apps["years_since_bankruptcy"] = pd.to_numeric(apps["years_since_bankruptcy"]).astype(float)
    emp = trace.sql(conn, EMPLOYMENT_SQL)
    df = apps.merge(income_summary(emp, trace), on="customer_id", how="left")
    trace.pandas("applications.merge(income_summary, on='customer_id', how='left')", prev=1)
    df = compute_metrics(df, price_decline_pct, job_loss_mult, trace)
    df = apply_rules(df, trace, messages)
    band = (filters or {}).get("credit_band")
    if band and not df.empty:
        df = df[df["credit_band"] == band]
        trace.pandas(f"df[df.credit_band == '{band}'] -> {len(df)} rows (band is computed in Pandas, "
                     "so this filter runs after SQL)", prev=1)
    return df


def load_notes(conn, trace, application_ids=None):
    where, params = "", []
    if application_ids is not None:
        ids = [int(i) for i in application_ids]
        if not ids:
            ids = [-1]
        where = f"WHERE n.application_id IN ({','.join('?' * len(ids))})"
        params = ids
    return trace.sql(conn, NOTES_SQL.format(where=where), params)


# =============================================================================== metrics

def monthly_payment(principal, annual_rate_pct, years):
    r = annual_rate_pct / 100 / 12
    n = years * 12
    return principal * r / (1 - (1 + r) ** -n)


def compute_metrics(df, price_decline_pct=None, job_loss_mult=1.0, trace=None):
    """Vectorized underwriting maths. price_decline_pct overrides each market's own stress
    severity; job_loss_mult scales everyone's job-loss odds (1.0 = today's economy)."""
    # Shallow copy: we only ADD columns, never change the caller's, so copying 100K x 60 cells of
    # data (0.5s at 100K rows) buys nothing. New columns go to the copy only.
    d = df.copy(deep=False)
    if d.empty:
        return d

    # --- payment and affordability
    d["monthly_income"] = d["total_income"] / 12
    d["monthly_pi"] = monthly_payment(d["loan_amount"], d["interest_rate_pct"], d["term_years"])
    high_ins = d["flood_zone"].isin(["AE", "VE"]) | (d["state"] == "FL")
    ins_rate = config.INSURANCE_RATE_PCT * np.where(high_ins, 2.0, 1.0)
    d["monthly_tax_ins"] = d["purchase_price"] * (config.PROPERTY_TAX_RATE_PCT + ins_rate) / 100 / 12
    d["collateral_value"] = d[["purchase_price", "appraised_value"]].min(axis=1)
    d["ltv_pct"] = d["loan_amount"] / d["collateral_value"] * 100
    needs_mi = (d["ltv_pct"] > 80) | (d["loan_type"] == "FHA")       # FHA always charges mortgage insurance
    d["monthly_pmi"] = np.where(needs_mi, d["loan_amount"] * config.PMI_RATE_PCT / 100 / 12, 0.0)
    d["piti"] = d["monthly_pi"] + d["monthly_tax_ins"] + d["monthly_pmi"] + d["hoa_monthly"]
    d["front_dti_pct"] = d["piti"] / d["monthly_income"] * 100
    d["back_dti_pct"] = (d["piti"] + d["monthly_debt_payments"]) / d["monthly_income"] * 100
    d["reserve_months"] = d["liquid_assets"] / d["piti"]          # cash only; retirement is not counted
    d["appraisal_gap_pct"] = ((d["purchase_price"] - d["appraised_value"]) / d["purchase_price"] * 100).clip(lower=0)
    d["verified_income_share"] = d["verified_income"] / d["total_income"]

    # --- credit band (pd.cut turns a number into a labelled bucket)
    bands = sorted(config.CREDIT_BANDS)                       # ascending by lower bound
    d["credit_band"] = pd.cut(d["credit_score"], bins=[b[0] for b in bands] + [1000],
                              labels=[b[1] for b in bands], right=False).astype(str)
    base_pd = d["credit_band"].map({label: rate for _, label, rate in config.CREDIT_BANDS})

    # --- chance the borrower loses their income in the next 12 months
    years = d["years_in_role"]
    tenure_mult = np.select([years < 1, years < 3, years < 10], [1.8, 1.3, 1.0], 0.7)
    type_mult = d["employment_type"].map(config.EMPLOYMENT_TYPE_MULT).fillna(1.0)
    local_mult = d["local_unemployment_pct"] / config.NATIONAL_UNEMPLOYMENT_PCT
    d["prob_job_loss"] = (d["annual_layoff_rate_pct"] / 100 * type_mult * tenure_mult * local_mult
                          * job_loss_mult).clip(upper=0.60)

    # --- chance local prices fall 10%+ in the next 12 months
    falling = np.maximum(0, -d["price_change_12m_pct"])
    excess_inventory = np.maximum(0, d["months_of_inventory"] - 4)
    d["prob_price_decline"] = (0.04 + 0.025 * d["volatility_index"] + 0.02 * falling
                               + 0.01 * excess_inventory).clip(upper=0.80)

    # --- if the bank forecloses: stressed sale price minus foreclosure costs vs. the loan
    if price_decline_pct is None:
        severity = (0.05 + 0.02 * d["volatility_index"] + falling / 100).clip(upper=0.6)
    else:
        severity = pd.Series(price_decline_pct / 100, index=d.index)
    d["stress_price_decline_pct"] = severity * 100
    stressed_value = d["collateral_value"] * (1 - severity)
    net_recovery = stressed_value * (1 - config.FORECLOSURE_COST_PCT / 100)
    d["foreclosure_loss_usd"] = np.maximum(0, d["loan_amount"] - net_recovery)
    d["lgd_pct"] = d["foreclosure_loss_usd"] / d["loan_amount"] * 100
    d["underwater_after_stress"] = stressed_value < d["loan_amount"]

    # --- probability of default: base rate by credit band x risk multipliers
    dti, ltv = d["back_dti_pct"], d["ltv_pct"]
    mult = (np.select([dti > 50, dti > 43, dti > 36], [2.2, 1.6, 1.2], 1.0)
            * np.select([ltv > 95, ltv > 90, ltv > 80], [1.8, 1.5, 1.2], 1.0)
            * np.select([d["reserve_months"] < 2, d["reserve_months"] < 6], [1.5, 1.15], 1.0)
            * (1 + 5 * d["prob_job_loss"])
            * np.where(d["underwater_after_stress"], 1.4, 1.0)            # negative equity: can't sell out
            * (1 + 0.25 * d["delinquencies_24m"])
            * np.where(d["bankruptcies_7y"] > 0, 1.5, 1.0)
            * np.select([d["verified_income_share"] < 0.5, d["verified_income_share"] < 0.9], [1.6, 1.25], 1.0)
            * np.where(d["occupancy_type"] == "Investment", 1.3, 1.0))
    d["prob_default"] = (base_pd * mult).clip(upper=0.60)
    d["prob_double_trigger"] = (d["prob_job_loss"] * d["prob_price_decline"]
                                * config.DOUBLE_TRIGGER_CORRELATION).clip(upper=1.0)
    d["expected_loss_usd"] = d["prob_default"] * d["lgd_pct"] / 100 * d["loan_amount"]

    grade_bounds = [0] + [b for b, _ in config.RISK_GRADES]
    d["risk_grade"] = pd.cut(d["prob_default"], bins=grade_bounds,
                             labels=[g for _, g in config.RISK_GRADES], right=False).astype(str)
    d["risk_level"] = d["risk_grade"].map(config.GRADE_LABELS)

    if trace:
        scen = ("each market's own stress severity" if price_decline_pct is None
                else f"a {price_decline_pct:.0f}% price fall everywhere")
        trace.pandas(
            "compute_metrics(): vectorized columns, no row loops -\n"
            "  monthly_pi (amortization), piti, front/back DTI, LTV on min(price, appraisal), reserves (cash / PITI);\n"
            "  credit_band = pd.cut(credit_score); prob_job_loss = layoff rate x employment type x "
            f"tenure x local unemployment x {job_loss_mult};\n"
            "  prob_price_decline from volatility, 12-month trend and inventory;\n"
            f"  foreclosure loss (LGD) using {scen} and {config.FORECLOSURE_COST_PCT:.0f}% foreclosure costs;\n"
            "  prob_default = credit-band base rate x DTI/LTV/reserves/job-loss/negative-equity/delinquency multipliers;\n"
            "  expected_loss = PD x LGD x loan; risk_grade = pd.cut(prob_default) -> A..E")
    return d


# =============================================================================== business rules

HARD_RULES = [
    ("Credit score below program minimum",
     lambda d: d["credit_score"] < d["min_credit_score"],
     lambda r: f"Credit score {r.credit_score} is below the {r.min_credit_score} minimum for the {r.product_name}"),
    ("Debt-to-income too high",
     lambda d: d["back_dti_pct"] > d["max_dti_pct"],
     lambda r: f"Back-end DTI {r.back_dti_pct:.1f}% exceeds the {r.max_dti_pct:.0f}% program maximum"),
    ("Loan-to-value too high",
     lambda d: d["ltv_pct"] > d["max_ltv_pct"] + 0.05,
     lambda r: f"LTV {r.ltv_pct:.1f}% exceeds the {r.max_ltv_pct:g}% program maximum"),
    ("Income could not be verified",
     lambda d: d["verified_income_share"] < config.MIN_VERIFIED_INCOME_SHARE,
     lambda r: f"Only {r.verified_income_share:.0%} of stated income could be verified ({r.employment_type})"),
    ("Insufficient cash reserves",
     lambda d: d["reserve_months"] < config.MIN_RESERVE_MONTHS,
     lambda r: f"Cash reserves cover only {r.reserve_months:.1f} months of payments "
               f"(minimum {config.MIN_RESERVE_MONTHS:g})"),
    ("Recent bankruptcy",
     lambda d: (d["bankruptcies_7y"] > 0) & (d["years_since_bankruptcy"].fillna(99) < config.BANKRUPTCY_WAIT_YEARS),
     lambda r: f"Bankruptcy discharged {r.years_since_bankruptcy:.1f} years ago "
               f"({config.BANKRUPTCY_WAIT_YEARS}-year waiting period)"),
    ("Recent delinquencies",
     lambda d: d["delinquencies_24m"] > config.MAX_DELINQUENCIES_24M,
     lambda r: f"{r.delinquencies_24m} delinquencies in the last 24 months "
               f"(maximum {config.MAX_DELINQUENCIES_24M})"),
    ("Appraisal shortfall",
     lambda d: d["appraisal_gap_pct"] > config.MAX_APPRAISAL_GAP_PCT,
     lambda r: f"Appraisal of ${r.appraised_value:,.0f} came in {r.appraisal_gap_pct:.1f}% "
               f"below the ${r.purchase_price:,.0f} purchase price"),
]

WARNING_RULES = [
    (lambda d: (d["back_dti_pct"] > 43) & (d["back_dti_pct"] <= d["max_dti_pct"]),
     lambda r: f"DTI {r.back_dti_pct:.1f}% is above the 43% QM comfort level"),
    (lambda d: (d["ltv_pct"] > 80) & (d["ltv_pct"] <= d["max_ltv_pct"] + 0.05),
     lambda r: f"LTV {r.ltv_pct:.1f}% - mortgage insurance required (${r.monthly_pmi:,.0f}/mo)"),
    (lambda d: (d["reserve_months"] >= config.MIN_RESERVE_MONTHS) & (d["reserve_months"] < 3),
     lambda r: f"Thin reserves: {r.reserve_months:.1f} months of payments"),
    (lambda d: d["flood_zone"].isin(["AE", "VE"]),
     lambda r: f"Property in FEMA flood zone {r.flood_zone} - flood insurance required"),
    (lambda d: d["volatility_index"] >= 7,
     lambda r: f"Volatile market: {r.city}, {r.state} volatility {r.volatility_index}/10, "
               f"prices {r.price_change_12m_pct:+.1f}% over 12 months"),
    (lambda d: d["years_in_role"] < 2,
     lambda r: f"Short job tenure: {r.years_in_role:.1f} years in current role"),
    (lambda d: d["employment_type"].isin(["Self-Employed", "Contract/1099"]),
     lambda r: f"{r.employment_type} income - more variable than W-2 wages"),
    (lambda d: d["credit_utilization_pct"] > 50,
     lambda r: f"High revolving credit utilization: {r.credit_utilization_pct:.0f}%"),
    (lambda d: (d["appraisal_gap_pct"] > 0) & (d["appraisal_gap_pct"] <= config.MAX_APPRAISAL_GAP_PCT),
     lambda r: f"Appraisal {r.appraisal_gap_pct:.1f}% below price - LTV based on appraisal"),
]


def apply_rules(df, trace=None, messages=True):
    """Hard rules decide; warnings inform. The pass/fail masks are vectorized. Writing the
    human-readable messages is a Python loop over failing rows, so it is optional: at 100K rows
    it costs ~10s, and only the Applicant report shows them."""
    d = df.copy(deep=False)
    if d.empty:
        for col in ("hard_fails", "fail_categories", "warnings"):
            d[col] = pd.Series(dtype=object)
        d["system_decision"] = pd.Series(dtype=object)
        return d
    masks = [(category, mask_fn(d), msg_fn) for category, mask_fn, msg_fn in HARD_RULES]
    has_fail = np.logical_or.reduce([m.to_numpy() for _, m, _ in masks])
    d["system_decision"] = np.where(has_fail | (d["risk_grade"] == "E").to_numpy(), "Reject", "Approve")
    if messages:
        fails = {i: [] for i in d.index}
        cats = {i: [] for i in d.index}
        warns = {i: [] for i in d.index}
        # Only the failing rows are visited (itertuples is far faster than d.loc[idx]).
        for category, mask, msg_fn in masks:
            for r in d[mask].itertuples():
                fails[r.Index].append(msg_fn(r))
                cats[r.Index].append(category)
        for mask_fn, msg_fn in WARNING_RULES:
            for r in d[mask_fn(d)].itertuples():
                warns[r.Index].append(msg_fn(r))
        d["hard_fails"] = pd.Series(fails)
        d["fail_categories"] = pd.Series(cats)
        d["warnings"] = pd.Series(warns)
    if trace:
        trace.pandas(f"apply_rules(): {len(HARD_RULES)} hard rules and {len(WARNING_RULES)} warnings, "
                     "each a boolean mask over the whole DataFrame; system_decision = Reject if any hard "
                     "rule fails or risk grade is E"
                     + ("; messages written for failing rows" if messages else "; messages skipped (not shown)"))
    return d


def grade_e_reason(r):
    return (f"Overall risk grade E: estimated default probability {r.prob_default:.1%} "
            f"exceeds the bank's 12% tolerance")


# =============================================================================== formatting

def money(x):
    return f"${x:,.0f}"


class Marked(str):
    """A piece of report text that also remembers what it is (a header, a section heading or a
    table), so the web page can draw it as a box or an HTML table while Copy/Download still get
    the plain text."""

    def __new__(cls, text, block):
        obj = super().__new__(cls, text)
        obj.block = block
        return obj


def header(title, subtitle=""):
    line = "=" * 92
    text = f"{line}\n{title}\n{subtitle + chr(10) if subtitle else ''}{line}"
    return Marked(text, {"type": "header", "title": title, "subtitle": subtitle})


def section(title):
    return Marked(f"\n{title}\n{'-' * len(title)}", {"type": "section", "title": title})


def _cell(v, fn=None):
    if fn is not None:
        return str(fn(v))
    if isinstance(v, float):
        return "-" if pd.isna(v) else f"{v:,.2f}"
    return str(v)


def table(df, full_text=(), center=(), **fmt):
    """A table without its index (the usual case). Columns named in full_text are shortened by
    their formatter in the plain text only - the web page wraps them, so it shows them in full.
    Columns named in center are centred on the web page."""
    if df.empty:
        return "  (no rows)"
    cols = list(df.columns)
    rows = [[_cell(v, None if c in full_text else fmt.get(c)) for c, v in zip(cols, r)]
            for r in df.itertuples(index=False)]
    return Marked(df.to_string(index=False, formatters=fmt or None),
                  {"type": "table", "columns": [str(c) for c in cols], "rows": rows,
                   "center": [i for i, c in enumerate(cols) if c in center]})


def frame(df):
    """A table whose index is part of the data (crosstab, pivot_table, transposed profiles)."""
    names = [str(n) for n in df.index.names if n is not None]
    corner = " / ".join(names)
    if df.columns.name:
        corner = f"{corner} \u2193 / {df.columns.name} \u2192" if corner else f"{df.columns.name} \u2192"
    rows = [[str(i)] + [_cell(v) for v in r] for i, r in zip(df.index, df.itertuples(index=False))]
    return Marked(df.to_string(), {"type": "table", "columns": [corner] + [str(c) for c in df.columns],
                                   "rows": rows, "index": True})


def describe_filters(filters, officers):
    parts = []
    labels = {"status": "Status", "state": "State", "property_type": "Property", "loan_type": "Loan type",
              "credit_band": "Credit band"}
    for key, label in labels.items():
        if filters.get(key):
            parts.append(f"{label} = {filters[key]}")
    if filters.get("officer_id"):
        parts.append(f"Officer = {officers.get(int(filters['officer_id']), filters['officer_id'])}")
    return ", ".join(parts) if parts else "none (all applications)"


# =============================================================================== reports

def report_portfolio(df, ctx):
    out = [header("PORTFOLIO OVERVIEW", f"Filters: {ctx['filters_text']}  |  {len(df)} applications")]
    if df.empty:
        return out + ["No applications match these filters."]

    out.append(section("1. Applications by status"))
    by_status = (df.groupby("status")
                 .agg(applications=("application_id", "count"), loan_volume=("loan_amount", "sum"),
                      avg_loan=("loan_amount", "mean"))
                 .reindex(STATUSES).dropna(how="all").reset_index())
    by_status["share"] = by_status["applications"] / by_status["applications"].sum() * 100
    out.append(table(by_status[["status", "applications", "share", "loan_volume", "avg_loan"]],
                     share=lambda v: f"{v:.0f}%", loan_volume=money, avg_loan=money,
                     applications=lambda v: f"{v:.0f}"))

    out.append(section("2. Average risk profile by status"))
    prof = (df.groupby("status")
            .agg(credit_score=("credit_score", "mean"), back_dti=("back_dti_pct", "mean"),
                 ltv=("ltv_pct", "mean"), reserves_mo=("reserve_months", "median"),
                 prob_default=("prob_default", "mean"), foreclosure_loss=("lgd_pct", "mean"))
            .reindex(STATUSES).dropna(how="all").reset_index())
    out.append(table(prof, credit_score=lambda v: f"{v:.0f}", back_dti=lambda v: f"{v:.1f}%",
                     ltv=lambda v: f"{v:.1f}%", reserves_mo=lambda v: f"{v:.1f}",
                     prob_default=lambda v: f"{v:.2%}", foreclosure_loss=lambda v: f"{v:.1f}%"))

    out.append(section("3. Risk grade x status (pd.crosstab)"))
    xt = pd.crosstab(df["risk_grade"], df["status"], margins=True, margins_name="Total")
    out.append(frame(xt))

    out.append(section("4. Credit band mix"))
    cb = df.groupby("credit_band").agg(applications=("application_id", "count"),
                                       avg_score=("credit_score", "mean"),
                                       avg_pd=("prob_default", "mean")).reset_index()
    order = [b[1] for b in config.CREDIT_BANDS]
    cb["credit_band"] = pd.Categorical(cb["credit_band"], order, ordered=True)
    out.append(table(cb.sort_values("credit_band"), avg_score=lambda v: f"{v:.0f}",
                     avg_pd=lambda v: f"{v:.2%}"))

    out.append(section("5. Geographic exposure (market risk)"))
    geo = (df.groupby(["state", "city"])
           .agg(apps=("application_id", "count"), price_trend=("price_change_12m_pct", "first"),
                volatility=("volatility_index", "first"), p_price_fall=("prob_price_decline", "mean"),
                avg_lgd=("lgd_pct", "mean"), expected_loss=("expected_loss_usd", "sum"))
           .sort_values("expected_loss", ascending=False).reset_index())
    out.append(table(geo, price_trend=lambda v: f"{v:+.1f}%", p_price_fall=lambda v: f"{v:.0%}",
                     avg_lgd=lambda v: f"{v:.1f}%", expected_loss=money))

    book = df[df["status"] != "Closed-Rejected"]
    out.append(section("6. Largest expected losses in the book + pipeline (Open and Accepted)"))
    top = book.nlargest(8, "expected_loss_usd")[
        ["application_number", "applicant_name", "status", "loan_amount", "risk_grade",
         "prob_default", "lgd_pct", "expected_loss_usd"]]
    out.append(table(top, loan_amount=money, prob_default=lambda v: f"{v:.2%}",
                     lgd_pct=lambda v: f"{v:.1f}%", expected_loss_usd=money))
    out.append(f"\nTotal expected loss, Open + Accepted: {money(book['expected_loss_usd'].sum())} "
               f"on {money(book['loan_amount'].sum())} of loans "
               f"({book['expected_loss_usd'].sum() / max(book['loan_amount'].sum(), 1):.2%}).")
    return out


def report_applicant(df, ctx):
    if df.empty:
        return ["Select an applicant to analyze."]
    r = df.iloc[0]
    notes = ctx["notes"]
    age = (pd.Timestamp(config.AS_OF_DATE) - pd.Timestamp(r.date_of_birth)).days // 365
    out = [header(f"APPLICANT RISK REPORT - {r.application_number}",
                  f"{r.applicant_name}  |  Status: {r.status}  |  Loan officer: {r.officer_name} ({r.branch})")]

    out.append(section("Applicant"))
    out.append(f"  Age {age}, {r.marital_status}, {r.dependents} dependent(s), "
               f"{'first-time buyer' if r.first_time_buyer else 'repeat buyer'}")
    out.append(f"  Applied {r.application_date}" + (f", decided {r.decision_date}" if r.decision_date else ""))

    out.append(section("Credit-worthiness"))
    out.append(f"  Credit score {r.credit_score} ({r.credit_band}) from {r.bureau}")
    out.append(f"  Delinquencies (24 mo): {r.delinquencies_24m}   Bankruptcies (7 yr): {r.bankruptcies_7y}"
               + (f" - {r.years_since_bankruptcy:.1f} yrs ago" if r.bankruptcies_7y else ""))
    out.append(f"  Revolving utilization {r.credit_utilization_pct:.0f}%   "
               f"Existing monthly debt {money(r.monthly_debt_payments)}")

    out.append(section("Source of income"))
    emp = ctx["employment"]
    for e in emp.itertuples():
        out.append(f"  {'PRIMARY  ' if e.is_primary else 'SECONDARY'} {e.job_title} at {e.employer} "
                   f"({e.industry}, {e.employment_type}) - {money(e.annual_income)}/yr, "
                   f"{e.years_in_role:.1f} yrs, {'verified' if e.income_verified else 'NOT verified'}")
    out.append(f"  Total stated income {money(r.total_income)}/yr; verified {r.verified_income_share:.0%}")
    out.append(f"  Industry layoff rate {r.annual_layoff_rate_pct:.1f}%/yr ({r.cyclicality}); "
               f"local unemployment {r.local_unemployment_pct:.1f}%")

    out.append(section("Property and market"))
    out.append(f"  {r.property_type}, {r.street_address}, {r.city}, {r.state} - built {r.year_built}, "
               f"flood zone {r.flood_zone}, {r.occupancy_type}")
    out.append(f"  Purchase price {money(r.purchase_price)}, appraised {money(r.appraised_value)}")
    out.append(f"  Market: prices {r.price_change_12m_pct:+.1f}% over 12 months, volatility "
               f"{r.volatility_index}/10, {r.months_of_inventory:.1f} months of inventory")

    out.append(section("Loan and affordability"))
    out.append(f"  {r.product_name}: {money(r.loan_amount)} at {r.interest_rate_pct:.3f}% "
               f"({money(r.down_payment)} down)")
    out.append(f"  Monthly payment (PITI) {money(r.piti)} = P&I {money(r.monthly_pi)} + tax/insurance "
               f"{money(r.monthly_tax_ins)} + mortgage insurance {money(r.monthly_pmi)} + HOA {money(r.hoa_monthly)}")
    out.append(f"  Front-end DTI {r.front_dti_pct:.1f}%   Back-end DTI {r.back_dti_pct:.1f}% "
               f"(max {r.max_dti_pct:.0f}%)   LTV {r.ltv_pct:.1f}% (max {r.max_ltv_pct:g}%)")
    out.append(f"  Reserves after closing: {r.reserve_months:.1f} months of payments")

    out.append(section("Risk model"))
    risk = pd.DataFrame({
        "measure": ["Chance of losing income in 12 months",
                    "Chance local prices fall 10%+ in 12 months",
                    "Both at once (double trigger, correlated)",
                    "Probability of default (12 months)",
                    f"Bank's loss if foreclosed after a {r.stress_price_decline_pct:.0f}% price fall",
                    "Expected loss (PD x LGD x loan)",
                    "Risk grade"],
        "model": [f"{r.prob_job_loss:.1%}", f"{r.prob_price_decline:.1%}", f"{r.prob_double_trigger:.1%}",
                  f"{r.prob_default:.2%}",
                  f"{r.lgd_pct:.1f}% of principal ({money(r.foreclosure_loss_usd)})",
                  money(r.expected_loss_usd), f"{r.risk_grade} ({r.risk_level})"],
    })
    out.append(table(risk, center=("model",)))

    out.append(section("Business rules"))
    if r.hard_fails:
        out += [f"  FAIL  {m}" for m in r.hard_fails]
    else:
        out.append("  PASS  All hard underwriting rules passed")
    out += [f"  WARN  {w}" for w in r.warnings]
    reason = "; ".join(r.hard_fails) if r.hard_fails else (grade_e_reason(r) if r.risk_grade == "E" else "")
    out.append(f"\n  System recommendation: {r.system_decision.upper()}" + (f" - {reason}" if reason else ""))
    if r.status == "Closed-Rejected":
        out.append(f"  Actual decision: REJECTED - {r.reject_reason}")
    elif r.status == "Closed-Accepted":
        out.append("  Actual decision: ACCEPTED")
    else:
        out.append("  Actual decision: pending (Open)")

    assess = notes[notes["note_type"] == "Risk Assessment"]
    if not assess.empty:
        n = assess.iloc[-1]
        out.append(section("Loan officer's estimates vs. the model"))
        comp = pd.DataFrame({
            "measure": ["Chance of job loss", "Chance of 10%+ price fall", "Loss if foreclosed", "Overall risk"],
            "officer": [f"{n.prob_job_loss_pct:.0f}%", f"{n.prob_price_decline_pct:.0f}%",
                        f"{n.est_foreclosure_loss_pct:.0f}%", n.overall_risk],
            "model": [f"{r.prob_job_loss:.0%}", f"{r.prob_price_decline:.0%}", f"{r.lgd_pct:.0f}%", r.risk_level],
        })
        out.append(table(comp, center=("officer", "model")))

    out.append(section(f"Loan officer notes ({len(notes)})"))
    for n in notes.itertuples():
        out.append(f"\n  [{n.note_date}] {n.note_type} - {n.note_officer}")
        for line in n.note_text.split("\n"):
            out.append(f"    {line}")
    return out


def categorize_reason(reason):
    """Map a stored reject reason back to the rule category it came from."""
    text = reason.lower()
    keys = [("credit score", "Credit score below minimum"), ("dti", "Debt-to-income too high"),
            ("ltv", "Loan-to-value too high"), ("verified", "Income could not be verified"),
            ("reserves", "Insufficient cash reserves"), ("bankruptcy", "Recent bankruptcy"),
            ("delinquencies", "Recent delinquencies"), ("appraisal", "Appraisal shortfall"),
            ("risk grade e", "Overall risk grade E")]
    for key, label in keys:
        if key in text:
            return label
    return "Other (officer judgement)"


def report_rejections(df, ctx):
    closed = df[df["status"] != "Open"]
    rej = closed[closed["status"] == "Closed-Rejected"]
    out = [header("REJECTION ANALYSIS", f"Filters: {ctx['filters_text']}  |  {len(closed)} closed applications, "
                                        f"{len(rej)} rejected")]
    if closed.empty:
        return out + ["No closed applications match these filters."]
    out.append(f"\nRejection rate: {len(rej) / len(closed):.0%} of closed applications.")

    out.append(section("1. Rejection reasons (one application can have several)"))
    reasons = (rej["reject_reason"].str.split("; ").explode().map(categorize_reason)
               .value_counts().rename_axis("reason").reset_index(name="applications"))
    out.append(table(reasons))

    out.append(section("2. Accepted vs. rejected - average profile"))
    cols = {"credit_score": "Credit score", "back_dti_pct": "Back-end DTI %", "ltv_pct": "LTV %",
            "reserve_months": "Reserves (months)", "total_income": "Income", "prob_job_loss": "P(job loss)",
            "prob_price_decline": "P(price fall)", "prob_default": "P(default)", "lgd_pct": "Loss if foreclosed %"}
    prof = closed.groupby("status")[list(cols)].mean().T.rename(index=cols)
    fmt = {"Credit score": "{:.0f}", "Income": "${:,.0f}", "P(job loss)": "{:.1%}",
           "P(price fall)": "{:.1%}", "P(default)": "{:.2%}"}
    prof = prof.apply(lambda row: row.map(lambda v: fmt.get(row.name, "{:.1f}").format(v)), axis=1)
    out.append(frame(prof))

    out.append(section("3. Approval rate by credit band"))
    cb = (closed.assign(accepted=closed["status"] == "Closed-Accepted")
          .groupby("credit_band").agg(closed=("application_id", "count"), accepted=("accepted", "sum"))
          .reset_index())
    cb["approval_rate"] = cb["accepted"] / cb["closed"]
    cb["credit_band"] = pd.Categorical(cb["credit_band"], [b[1] for b in config.CREDIT_BANDS], ordered=True)
    out.append(table(cb.sort_values("credit_band"), approval_rate=lambda v: f"{v:.0%}"))

    out.append(section("4. Did the rules engine agree with the actual decision?"))
    agree = pd.crosstab(closed["status"], closed["system_decision"], margins=True, margins_name="Total")
    out.append(frame(agree))
    overrides = closed[(closed["status"] == "Closed-Rejected") & (closed["system_decision"] == "Approve")]
    if not overrides.empty:
        out.append("\n  Rejected by the officer although every rule passed (judgement calls):")
        for r in overrides.itertuples():
            out.append(f"    {r.application_number} {r.applicant_name}: {r.reject_reason}")

    out.append(section("5. Rejected applications"))
    lst = rej[["application_number", "applicant_name", "credit_score", "back_dti_pct", "ltv_pct", "reject_reason"]]
    out.append(table(lst, back_dti_pct=lambda v: f"{v:.1f}%", ltv_pct=lambda v: f"{v:.1f}%",
                     reject_reason=lambda s: (s[:70] + "...") if len(s) > 73 else s,
                     full_text=("reject_reason",)))
    return out


def report_stress(df, ctx):
    base = ctx["baseline"]
    book_mask = df["status"] != "Closed-Rejected" if not ctx["filters"].get("status") else slice(None)
    s = df[book_mask] if not isinstance(book_mask, slice) else df
    b = base.loc[s.index]
    decline = ctx["price_decline_pct"]
    mult = ctx["job_loss_mult"]
    scen = (f"home prices fall {decline:.0f}% everywhere" if decline is not None
            else "home prices fall by each market's own stress severity")
    out = [header("STRESS TEST - WHAT IF PRICES FALL AND BORROWERS LOSE THEIR JOBS?",
                  f"Scenario: {scen}; job-loss odds x{mult:g}  |  {len(s)} loans "
                  f"({'Open + Accepted' if not ctx['filters'].get('status') else ctx['filters']['status']})")]
    if s.empty:
        return out + ["No applications match these filters."]

    out.append(section("1. Baseline vs. stressed"))
    summary = pd.DataFrame({
        "measure": ["Loans", "Total principal", "Avg P(job loss)", "Avg P(default)",
                    "Loans underwater after price fall", "Avg loss if foreclosed", "Total expected loss",
                    "Expected loss rate"],
        "baseline": [len(b), money(b["loan_amount"].sum()), f"{b['prob_job_loss'].mean():.1%}",
                     f"{b['prob_default'].mean():.2%}", f"{int(b['underwater_after_stress'].sum())}",
                     f"{b['lgd_pct'].mean():.1f}%", money(b["expected_loss_usd"].sum()),
                     f"{b['expected_loss_usd'].sum() / b['loan_amount'].sum():.2%}"],
        "stressed": [len(s), money(s["loan_amount"].sum()), f"{s['prob_job_loss'].mean():.1%}",
                     f"{s['prob_default'].mean():.2%}", f"{int(s['underwater_after_stress'].sum())}",
                     f"{s['lgd_pct'].mean():.1f}%", money(s["expected_loss_usd"].sum()),
                     f"{s['expected_loss_usd'].sum() / s['loan_amount'].sum():.2%}"],
    })
    out.append(table(summary))

    out.append(section("2. Loss if foreclosed - distribution (pd.cut)"))
    buckets = pd.cut(s["lgd_pct"], bins=[-0.1, 0, 10, 20, 30, 100],
                     labels=["No loss", "0-10%", "10-20%", "20-30%", "30%+"])
    dist = (s.groupby(buckets, observed=False)
            .agg(loans=("application_id", "count"), principal=("loan_amount", "sum"),
                 expected_loss=("expected_loss_usd", "sum"))
            .rename_axis("loss_bucket").reset_index())
    out.append(table(dist, principal=money, expected_loss=money))

    out.append(section("3. Stressed expected loss by market"))
    geo = (s.groupby(["state", "city"])
           .agg(loans=("application_id", "count"), avg_ltv=("ltv_pct", "mean"),
                price_fall=("stress_price_decline_pct", "mean"), avg_lgd=("lgd_pct", "mean"),
                expected_loss=("expected_loss_usd", "sum"))
           .sort_values("expected_loss", ascending=False).reset_index())
    out.append(table(geo, avg_ltv=lambda v: f"{v:.1f}%", price_fall=lambda v: f"{v:.0f}%",
                     avg_lgd=lambda v: f"{v:.1f}%", expected_loss=money))

    out.append(section("4. Ten most vulnerable loans under this scenario"))
    top = s.assign(baseline_el=b["expected_loss_usd"]).nlargest(10, "expected_loss_usd")[
        ["application_number", "applicant_name", "city", "ltv_pct", "prob_job_loss", "prob_default",
         "lgd_pct", "baseline_el", "expected_loss_usd"]]
    out.append(table(top, ltv_pct=lambda v: f"{v:.1f}%", prob_job_loss=lambda v: f"{v:.1%}",
                     prob_default=lambda v: f"{v:.2%}", lgd_pct=lambda v: f"{v:.1f}%",
                     baseline_el=money, expected_loss_usd=money))
    out.append("\nHow to read this: a borrower usually defaults only when two things happen together - "
               "they lose income AND\nthe home is worth less than the loan, so selling cannot clear it. "
               "Raising either lever pushes both PD and loss up.")
    return out


def report_notes(df, ctx):
    notes = ctx["notes"]
    assess = (notes[notes["note_type"] == "Risk Assessment"]
              .drop_duplicates("application_id", keep="last"))
    m = df.merge(assess, on="application_id", how="inner")
    out = [header("LOAN OFFICER NOTES REVIEW - officer judgement vs. the risk model",
                  f"Filters: {ctx['filters_text']}  |  {len(m)} applications with a risk assessment note")]
    if m.empty:
        return out + ["No risk assessment notes match these filters."]

    rank = {lvl: i for i, lvl in enumerate(RISK_ORDER)}
    m["officer_rank"] = m["overall_risk"].map(rank)
    m["model_rank"] = m["risk_level"].map(rank)
    m["gap"] = m["officer_rank"] - m["model_rank"]
    m["job_diff"] = m["prob_job_loss_pct"] - m["prob_job_loss"] * 100
    m["price_diff"] = m["prob_price_decline_pct"] - m["prob_price_decline"] * 100
    m["loss_diff"] = m["est_foreclosure_loss_pct"] - m["lgd_pct"]

    out.append(f"\nOverall risk ratings that match the model: {(m['gap'] == 0).mean():.0%}; "
               f"officer rated LOWER risk: {(m['gap'] < 0).mean():.0%}; HIGHER: {(m['gap'] > 0).mean():.0%}")

    out.append(section("1. Officer overall-risk rating (rows) vs. model rating (columns)"))
    xt = pd.crosstab(pd.Categorical(m["overall_risk"], RISK_ORDER), pd.Categorical(m["risk_level"], RISK_ORDER),
                     rownames=["officer"], colnames=["model"], dropna=False)
    out.append(frame(xt))

    out.append(section("2. How each officer's estimates compare (officer minus model, percentage points)"))
    per = (m.groupby("officer_name")
           .agg(notes=("application_id", "count"), rating_match=("gap", lambda g: (g == 0).mean()),
                job_loss_bias=("job_diff", "mean"), price_fall_bias=("price_diff", "mean"),
                foreclosure_loss_bias=("loss_diff", "mean"))
           .reset_index())
    out.append(table(per, rating_match=lambda v: f"{v:.0%}", job_loss_bias=lambda v: f"{v:+.1f}",
                     price_fall_bias=lambda v: f"{v:+.1f}", foreclosure_loss_bias=lambda v: f"{v:+.1f}"))
    out.append("  Negative = the officer is more optimistic than the model.")

    out.append(section("3. What the notes say - officer ratings by category"))
    for col, title in (("credit_worthiness", "Credit-worthiness"), ("income_stability", "Income stability"),
                       ("property_risk", "Property risk")):
        vc = m[col].value_counts()
        out.append(f"  {title:<18} " + ",  ".join(f"{k}: {v}" for k, v in vc.items()))
    src = m["income_source"].value_counts()
    out.append("  Income sources     " + ",  ".join(f"{k}: {v}" for k, v in src.items()))

    out.append(section("4. Biggest disagreements (officer rating differs from the model)"))
    dis = m[m["gap"] != 0].assign(abs_gap=lambda x: x["gap"].abs()).sort_values(
        ["abs_gap", "prob_default"], ascending=False).head(12)
    out.append(table(dis[["application_number", "applicant_name", "officer_name", "status",
                          "overall_risk", "risk_level", "prob_default"]]
                     .rename(columns={"overall_risk": "officer_says", "risk_level": "model_says"}),
                     prob_default=lambda v: f"{v:.2%}"))
    return out


def report_officers(df, ctx):
    out = [header("LOAN OFFICER PERFORMANCE", f"Filters: {ctx['filters_text']}  |  {len(df)} applications")]
    if df.empty:
        return out + ["No applications match these filters."]
    d = df.assign(
        is_open=df["status"] == "Open", is_acc=df["status"] == "Closed-Accepted",
        is_rej=df["status"] == "Closed-Rejected",
        days_to_decision=(pd.to_datetime(df["decision_date"]) - pd.to_datetime(df["application_date"])).dt.days,
    )
    per = (d.groupby(["officer_name", "branch"])
           .agg(apps=("application_id", "count"), open=("is_open", "sum"), accepted=("is_acc", "sum"),
                rejected=("is_rej", "sum"), avg_days=("days_to_decision", "mean"))
           .reset_index())
    per["approval_rate"] = per["accepted"] / (per["accepted"] + per["rejected"]).replace(0, np.nan)
    out.append(section("1. Volume and decisions"))
    out.append(table(per, approval_rate=lambda v: "-" if pd.isna(v) else f"{v:.0%}",
                     avg_days=lambda v: "-" if pd.isna(v) else f"{v:.0f}"))

    acc = d[d["is_acc"]]
    out.append(section("2. Quality of each officer's approved book"))
    q = (acc.groupby("officer_name")
         .agg(loans=("application_id", "count"), principal=("loan_amount", "sum"),
              avg_score=("credit_score", "mean"), avg_dti=("back_dti_pct", "mean"),
              avg_ltv=("ltv_pct", "mean"), avg_pd=("prob_default", "mean"),
              expected_loss=("expected_loss_usd", "sum"))
         .reset_index())
    q["el_rate"] = q["expected_loss"] / q["principal"]
    out.append(table(q, principal=money, avg_score=lambda v: f"{v:.0f}", avg_dti=lambda v: f"{v:.1f}%",
                     avg_ltv=lambda v: f"{v:.1f}%", avg_pd=lambda v: f"{v:.2%}", expected_loss=money,
                     el_rate=lambda v: f"{v:.2%}"))

    out.append(section("3. Open pipeline by officer and risk grade (pivot_table)"))
    pipe = d[d["is_open"]]
    if pipe.empty:
        out.append("  (no open applications)")
    else:
        pv = pipe.pivot_table(index="officer_name", columns="risk_grade", values="loan_amount",
                              aggfunc="count", fill_value=0)
        out.append(frame(pv))
    return out


REPORTS = {"portfolio": report_portfolio, "applicant": report_applicant, "rejections": report_rejections,
           "stress": report_stress, "notes": report_notes, "officers": report_officers}


# =============================================================================== entry point

def run_analysis(params):
    t0 = time.perf_counter()
    kind = params.get("analysis", "portfolio")
    if kind not in REPORTS:
        raise ValueError(f"Unknown analysis: {kind}")
    filters = {k: params.get(k) for k in ("status", "officer_id", "state", "property_type", "loan_type",
                                          "credit_band")}
    if kind == "applicant":
        if not params.get("application_id"):
            raise ValueError("Choose an applicant for the Applicant Risk Report.")
        filters = {"application_id": int(params["application_id"])}

    decline = params.get("price_decline_pct")
    decline = None if decline in (None, "") else float(decline)
    if decline is not None and not 0 <= decline <= 60:
        raise ValueError("Home price decline must be between 0 and 60%.")
    mult = float(params.get("job_loss_mult") or 1.0)

    trace = Trace()
    with session() as conn:
        officers = dict(conn.execute("SELECT officer_id, first_name || ' ' || last_name FROM loan_officers"))
        ctx = {"filters": filters, "filters_text": describe_filters(filters, officers),
               "price_decline_pct": decline, "job_loss_mult": mult}
        if kind == "stress":
            ctx["baseline"] = load_dataset(conn, filters, messages=False)   # untraced: same data, no scenario
            df = load_dataset(conn, filters, trace, decline, mult, messages=False)
        else:
            df = load_dataset(conn, filters, trace, decline, mult, messages=(kind == "applicant"))
        if kind in ("notes", "applicant"):
            ctx["notes"] = load_notes(conn, trace, df["application_id"].tolist())
        if kind == "applicant" and not df.empty:
            ctx["employment"] = trace.sql(
                conn, EMPLOYMENT_SQL + "WHERE e.customer_id = ?\nORDER BY e.is_primary DESC",
                [int(df.iloc[0]["customer_id"])])
        parts = REPORTS[kind](df, ctx)

    elapsed = time.perf_counter() - t0
    text, blocks = "\n".join(parts), to_blocks(parts)
    if params.get("show_steps"):
        text += "\n\n" + header("HOW THIS WAS COMPUTED - SQL and Pandas steps") + "\n" + trace.render()
        blocks += [{"type": "section", "title": "How this was computed - SQL and Pandas steps"},
                   {"type": "code", "text": trace.render()}]
    return {"text": text, "blocks": blocks, "rows": int(len(df)), "seconds": round(elapsed, 3),
            "title": ANALYSES[kind]}


def to_blocks(parts):
    """Report pieces -> structured blocks for the web page. Plain lines that follow each other
    are merged into one text block."""
    blocks = []
    for p in parts:
        if isinstance(p, Marked):
            blocks.append(p.block)
            continue
        text = str(p).strip("\n")
        if not text.strip():
            continue
        if blocks and blocks[-1]["type"] == "text":
            blocks[-1]["text"] += "\n" + text
        else:
            blocks.append({"type": "text", "text": text})
    return blocks


def form_options():
    """Values for the UI's dropdowns, straight from the database."""
    with session() as conn:
        q = lambda sql: [r[0] for r in conn.execute(sql)]
        return {
            "officers": conn.execute("SELECT officer_id, first_name || ' ' || last_name, branch "
                                     "FROM loan_officers ORDER BY last_name").fetchall(),
            "states": q("SELECT DISTINCT state FROM market_conditions ORDER BY state"),
            "property_types": q("SELECT DISTINCT property_type FROM properties ORDER BY property_type"),
            "loan_types": q("SELECT DISTINCT loan_type FROM loan_products ORDER BY loan_type"),
            "credit_bands": [b[1] for b in config.CREDIT_BANDS],
            "statuses": STATUSES,
            "applicants": conn.execute(
                "SELECT a.application_id, a.application_number, c.last_name || ', ' || c.first_name, a.status "
                "FROM mortgage_applications a JOIN customers c ON c.customer_id = a.customer_id "
                "ORDER BY c.last_name, c.first_name LIMIT 2000").fetchall(),     # keeps the page light on big DBs
            "analyses": ANALYSES,
        }
