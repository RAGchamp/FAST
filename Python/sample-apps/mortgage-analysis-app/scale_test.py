"""Scale test: run the mortgage risk model on a large synthetic book three ways and compare.

  1. Python loop - plain Python, one row at a time (what Pandas saves you from)
  2. Pandas      - the app's own vectorized compute_metrics() + rule masks
  3. DuckDB      - the same model written as one SQL query, run by DuckDB directly over the
                   Pandas DataFrames (no copy into a database)

All three must produce identical results (same risk grades, same rule failures, same expected
loss) before any timing is reported - a fast wrong answer is not a result.

Run:  python scale_test.py                 (100,000 applicants; builds data/mortgage_100k.db once)
      python scale_test.py --rows 20000    (any size)
      python scale_test.py --rebuild       (regenerate the database)
"""
import argparse
import os
import platform
import sqlite3
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

import analysis
import config
import seed_data

GRADES = list("ABCDE")


# =============================================================================== helpers

def best_of(fn, repeat):
    """Run fn `repeat` times; return (best seconds, last result)."""
    best, result = float("inf"), None
    for _ in range(repeat):
        t0 = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - t0)
    return best, result


def mb(df):
    return df.memory_usage(deep=True).sum() / 1024 ** 2


# =============================================================================== engine 1: Python loop

EMP_MULT = config.EMPLOYMENT_TYPE_MULT


def python_loop(apps, emp, decline=None, job_mult=1.0):
    """The whole model in plain Python: dicts and a for-loop over every application."""
    income = {}
    for e in emp.itertuples(index=False):
        tot, ver, prim = income.get(e.customer_id, (0.0, 0.0, None))
        tot += e.annual_income
        ver += e.annual_income if e.income_verified == 1 else 0.0
        if e.is_primary == 1:
            prim = (e.employment_type, e.years_in_role, e.annual_layoff_rate_pct)
        income[e.customer_id] = (tot, ver, prim)

    bands = sorted(config.CREDIT_BANDS)
    out = []
    for r in apps.itertuples(index=False):
        tot, ver, (etype, years, layoff) = income[r.customer_id]
        monthly_income = tot / 12
        rate, n = r.interest_rate_pct / 1200, r.term_years * 12
        pi = r.loan_amount * rate / (1 - (1 + rate) ** -n)
        high_ins = r.flood_zone in ("AE", "VE") or r.state == "FL"
        tax_ins = r.purchase_price * (config.PROPERTY_TAX_RATE_PCT
                                      + config.INSURANCE_RATE_PCT * (2.0 if high_ins else 1.0)) / 100 / 12
        collateral = min(r.purchase_price, r.appraised_value)
        ltv = r.loan_amount / collateral * 100
        pmi = r.loan_amount * config.PMI_RATE_PCT / 100 / 12 if (ltv > 80 or r.loan_type == "FHA") else 0.0
        piti = pi + tax_ins + pmi + r.hoa_monthly
        dti = (piti + r.monthly_debt_payments) / monthly_income * 100
        reserves = r.liquid_assets / piti
        gap = max(0.0, (r.purchase_price - r.appraised_value) / r.purchase_price * 100)
        vshare = ver / tot

        base_pd = next(p for lo, _, p in reversed(bands) if r.credit_score >= lo)
        tenure = 1.8 if years < 1 else 1.3 if years < 3 else 1.0 if years < 10 else 0.7
        p_job = min(0.60, layoff / 100 * EMP_MULT.get(etype, 1.0) * tenure
                    * r.local_unemployment_pct / config.NATIONAL_UNEMPLOYMENT_PCT * job_mult)
        falling = max(0.0, -r.price_change_12m_pct)
        severity = (min(0.6, 0.05 + 0.02 * r.volatility_index + falling / 100) if decline is None
                    else decline / 100)
        stressed = collateral * (1 - severity)
        loss = max(0.0, r.loan_amount - stressed * (1 - config.FORECLOSURE_COST_PCT / 100))
        lgd = loss / r.loan_amount * 100
        mult = ((2.2 if dti > 50 else 1.6 if dti > 43 else 1.2 if dti > 36 else 1.0)
                * (1.8 if ltv > 95 else 1.5 if ltv > 90 else 1.2 if ltv > 80 else 1.0)
                * (1.5 if reserves < 2 else 1.15 if reserves < 6 else 1.0)
                * (1 + 5 * p_job)
                * (1.4 if stressed < r.loan_amount else 1.0)
                * (1 + 0.25 * r.delinquencies_24m)
                * (1.5 if r.bankruptcies_7y > 0 else 1.0)
                * (1.6 if vshare < 0.5 else 1.25 if vshare < 0.9 else 1.0)
                * (1.3 if r.occupancy_type == "Investment" else 1.0))
        pd_ = min(0.60, base_pd * mult)
        grade = next(g for bound, g in config.RISK_GRADES if pd_ < bound)
        ysb = r.years_since_bankruptcy if r.years_since_bankruptcy == r.years_since_bankruptcy else 99
        hard_fail = (r.credit_score < r.min_credit_score or dti > r.max_dti_pct
                     or ltv > r.max_ltv_pct + 0.05 or vshare < config.MIN_VERIFIED_INCOME_SHARE
                     or reserves < config.MIN_RESERVE_MONTHS
                     or (r.bankruptcies_7y > 0 and ysb < config.BANKRUPTCY_WAIT_YEARS)
                     or r.delinquencies_24m > config.MAX_DELINQUENCIES_24M
                     or gap > config.MAX_APPRAISAL_GAP_PCT)
        out.append((r.application_id, r.status, r.state, r.city, pd_, lgd,
                    pd_ * lgd / 100 * r.loan_amount, grade, hard_fail))
    return pd.DataFrame(out, columns=["application_id", "status", "state", "city", "prob_default",
                                      "lgd_pct", "expected_loss_usd", "risk_grade", "hard_fail"])


# =============================================================================== engine 2: Pandas

def pandas_engine(apps, emp, decline=None, job_mult=1.0):
    """The app's own code path: groupby/merge income, vectorized metrics, rule masks."""
    df = apps.merge(analysis.income_summary(emp), on="customer_id", how="left")
    d = analysis.compute_metrics(df, decline, job_mult)
    fail = np.zeros(len(d), dtype=bool)
    for _, mask_fn, _ in analysis.HARD_RULES:
        fail |= mask_fn(d).to_numpy()
    d["hard_fail"] = fail
    return d


# =============================================================================== engine 3: DuckDB

def duckdb_sql(decline=None, job_mult=1.0):
    c = config
    emp_case = " ".join(f"WHEN '{k}' THEN {v}" for k, v in c.EMPLOYMENT_TYPE_MULT.items())
    band_case = " ".join(f"WHEN credit_score >= {lo} THEN {p}" for lo, _, p in sorted(c.CREDIT_BANDS, reverse=True))
    grade_case = " ".join(f"WHEN prob_default < {b} THEN '{g}'" for b, g in c.RISK_GRADES)
    severity = ("LEAST(0.6, 0.05 + 0.02 * volatility_index + falling / 100)" if decline is None
                else f"{decline / 100}")
    return f"""
WITH inc AS (
    SELECT customer_id,
           SUM(annual_income) AS total_income,
           SUM(CASE WHEN income_verified = 1 THEN annual_income ELSE 0 END) AS verified_income
    FROM emp GROUP BY customer_id),
prim AS (
    SELECT customer_id, employment_type, years_in_role, annual_layoff_rate_pct
    FROM emp WHERE is_primary = 1),
m1 AS (
    SELECT a.*, inc.total_income, inc.verified_income,
           prim.employment_type, prim.years_in_role, prim.annual_layoff_rate_pct,
           LEAST(a.purchase_price, a.appraised_value)                  AS collateral,
           a.interest_rate_pct / 1200.0                                AS r,
           a.term_years * 12                                           AS n,
           GREATEST(0, -a.price_change_12m_pct)                        AS falling
    FROM apps a JOIN inc USING (customer_id) JOIN prim USING (customer_id)),
m2 AS (
    SELECT *,
           loan_amount * r / (1 - POWER(1 + r, -n))                    AS monthly_pi,
           purchase_price * ({c.PROPERTY_TAX_RATE_PCT} + {c.INSURANCE_RATE_PCT}
               * CASE WHEN flood_zone IN ('AE', 'VE') OR state = 'FL' THEN 2 ELSE 1 END) / 100 / 12
                                                                       AS tax_ins,
           loan_amount / collateral * 100                              AS ltv_pct,
           verified_income / total_income                              AS vshare,
           GREATEST(0, (purchase_price - appraised_value) / purchase_price * 100) AS gap_pct,
           LEAST(0.60, annual_layoff_rate_pct / 100
               * CASE employment_type {emp_case} ELSE 1.0 END
               * CASE WHEN years_in_role < 1 THEN 1.8 WHEN years_in_role < 3 THEN 1.3
                      WHEN years_in_role < 10 THEN 1.0 ELSE 0.7 END
               * local_unemployment_pct / {c.NATIONAL_UNEMPLOYMENT_PCT} * {job_mult}) AS p_job,
           {severity}                                                  AS severity,
           CASE {band_case} END                                        AS base_pd
    FROM m1),
m3 AS (
    SELECT *,
           monthly_pi + tax_ins + hoa_monthly
             + CASE WHEN ltv_pct > 80 OR loan_type = 'FHA'
                    THEN loan_amount * {c.PMI_RATE_PCT} / 100 / 12 ELSE 0 END AS piti,
           collateral * (1 - severity)                                 AS stressed_value
    FROM m2),
m4 AS (
    SELECT *,
           (piti + monthly_debt_payments) / (total_income / 12) * 100  AS dti,
           liquid_assets / piti                                        AS reserves,
           GREATEST(0, loan_amount - stressed_value * (1 - {c.FORECLOSURE_COST_PCT} / 100))
                                                                       AS fc_loss
    FROM m3),
m5 AS (
    SELECT *,
           fc_loss / loan_amount * 100                                 AS lgd_pct,
           LEAST(0.60, base_pd
             * CASE WHEN dti > 50 THEN 2.2 WHEN dti > 43 THEN 1.6 WHEN dti > 36 THEN 1.2 ELSE 1 END
             * CASE WHEN ltv_pct > 95 THEN 1.8 WHEN ltv_pct > 90 THEN 1.5 WHEN ltv_pct > 80 THEN 1.2 ELSE 1 END
             * CASE WHEN reserves < 2 THEN 1.5 WHEN reserves < 6 THEN 1.15 ELSE 1 END
             * (1 + 5 * p_job)
             * CASE WHEN stressed_value < loan_amount THEN 1.4 ELSE 1 END
             * (1 + 0.25 * delinquencies_24m)
             * CASE WHEN bankruptcies_7y > 0 THEN 1.5 ELSE 1 END
             * CASE WHEN vshare < 0.5 THEN 1.6 WHEN vshare < 0.9 THEN 1.25 ELSE 1 END
             * CASE WHEN occupancy_type = 'Investment' THEN 1.3 ELSE 1 END) AS prob_default
    FROM m4)
SELECT application_id, status, state, city, prob_default, lgd_pct,
       prob_default * lgd_pct / 100 * loan_amount                      AS expected_loss_usd,
       CASE {grade_case} END                                           AS risk_grade,
       (credit_score < min_credit_score OR dti > max_dti_pct OR ltv_pct > max_ltv_pct + 0.05
        OR vshare < {c.MIN_VERIFIED_INCOME_SHARE} OR reserves < {c.MIN_RESERVE_MONTHS}
        OR (bankruptcies_7y > 0 AND COALESCE(years_since_bankruptcy, 99) < {c.BANKRUPTCY_WAIT_YEARS})
        OR delinquencies_24m > {c.MAX_DELINQUENCIES_24M} OR gap_pct > {c.MAX_APPRAISAL_GAP_PCT}) AS hard_fail
FROM m5
"""


def duckdb_engine(con, decline=None, job_mult=1.0):
    return con.execute(duckdb_sql(decline, job_mult)).df()


# =============================================================================== aggregation step

def pandas_aggregate(d):
    by_market = (d.groupby(["state", "city"])
                 .agg(apps=("application_id", "count"), avg_lgd=("lgd_pct", "mean"),
                      expected_loss=("expected_loss_usd", "sum"))
                 .sort_values("expected_loss", ascending=False))
    grade_by_status = pd.crosstab(d["risk_grade"], d["status"])
    return by_market, grade_by_status


AGG_MARKET_SQL = """
SELECT state, city, COUNT(*) AS apps, AVG(lgd_pct) AS avg_lgd, SUM(expected_loss_usd) AS expected_loss
FROM scored GROUP BY state, city ORDER BY expected_loss DESC"""
AGG_GRADE_SQL = """
SELECT risk_grade, status, COUNT(*) AS n FROM scored GROUP BY risk_grade, status"""


def duckdb_aggregate(con):
    return con.execute(AGG_MARKET_SQL).df(), con.execute(AGG_GRADE_SQL).df()


# =============================================================================== verification

def summarize(d):
    grades = d["risk_grade"].astype(str).value_counts().reindex(GRADES, fill_value=0)
    return {"grades": grades.tolist(), "hard_fail": int(d["hard_fail"].astype(bool).sum()),
            "expected_loss": float(d["expected_loss_usd"].sum())}


def check_same(results):
    """Row-by-row comparison against the first engine. Numbers must match to 1e-12; a risk grade
    may differ only when the default probability sits within 1e-12 of a grade boundary, where the
    order of floating-point multiplication decides which side it lands on. Returns the summary and
    the list of such boundary cases so they are reported, not hidden."""
    names = list(results)
    ref_name, ref = names[0], results[names[0]].set_index("application_id")
    bounds = np.array([b for b, _ in config.RISK_GRADES])
    boundary_cases = []
    for name in names[1:]:
        other = results[name].set_index("application_id").reindex(ref.index)
        for col in ("prob_default", "lgd_pct", "expected_loss_usd"):
            diff = (ref[col] - other[col]).abs().max()
            assert diff < 1e-6 if col == "expected_loss_usd" else diff < 1e-12, f"{name} {col} differs by {diff}"
        assert (ref["hard_fail"].astype(bool) == other["hard_fail"].astype(bool)).all(), f"{name} hard_fail differs"
        mismatch = ref.index[ref["risk_grade"].astype(str) != other["risk_grade"].astype(str)]
        for app_id in mismatch:
            pd_ = ref.at[app_id, "prob_default"]
            assert np.abs(bounds - pd_).min() < 1e-12, f"{name} grade differs for {app_id} (PD {pd_})"
            boundary_cases.append((name, app_id, pd_, ref.at[app_id, "risk_grade"], other.at[app_id, "risk_grade"]))
    return summarize(results[ref_name]), boundary_cases


# =============================================================================== main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", type=int, default=100_000)
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--repeat", type=int, default=3, help="timing runs per engine (best is kept)")
    args = ap.parse_args()

    db_path = config.DATA_DIR / f"mortgage_{args.rows // 1000}k.db"
    lines = []

    def say(text=""):
        print(text, flush=True)
        lines.append(text)

    say(f"Scale test - {args.rows:,} synthetic mortgage applications")
    say(f"Python {platform.python_version()}, pandas {pd.__version__}, numpy {np.__version__}, "
        f"duckdb {duckdb.__version__}, {os.cpu_count()} CPU cores, {platform.system()} {platform.release()}")

    if args.rebuild or not db_path.exists():
        say(f"\nGenerating {db_path.name} ...")
        t0 = time.perf_counter()
        counts = seed_data.build_database(db_path, args.rows)
        say(f"  built in {time.perf_counter() - t0:.0f}s: " +
            ", ".join(f"{k} {v:,}" for k, v in counts.items()))
    say(f"  database file: {db_path.stat().st_size / 1024 ** 2:.0f} MB")

    # --- 1. Extract with SQL (shared by every engine)
    conn = sqlite3.connect(db_path)
    t_extract, apps = best_of(lambda: pd.read_sql_query(analysis.APPLICATIONS_SQL.format(where=""), conn),
                              args.repeat)
    apps["years_since_bankruptcy"] = pd.to_numeric(apps["years_since_bankruptcy"]).astype(float)
    emp = pd.read_sql_query(analysis.EMPLOYMENT_SQL, conn)
    conn.close()
    say(f"\n1. EXTRACT  8-table SQL join -> Pandas (pd.read_sql_query): {t_extract:.2f}s, "
        f"{len(apps):,} rows x {apps.shape[1]} columns, {mb(apps):.0f} MB in memory")

    con = duckdb.connect()                          # in-memory DuckDB; it reads the DataFrames in place
    con.register("apps", apps)
    con.register("emp", emp)

    scenarios = [("Baseline (market-based price fall, today's job market)", None, 1.0),
                 ("Recession (30% price fall, job-loss odds x2.5)", 30, 2.5)]
    timing_rows = []
    for title, decline, mult in scenarios:
        say(f"\n2. SCORE  {title}")
        t_loop, r_loop = best_of(lambda: python_loop(apps, emp, decline, mult), 1)
        t_pd, r_pd = best_of(lambda: pandas_engine(apps, emp, decline, mult), args.repeat)
        t_duck, r_duck = best_of(lambda: duckdb_engine(con, decline, mult), args.repeat)
        ref, edge = check_same({"Pandas": r_pd, "Python loop": r_loop, "DuckDB": r_duck})
        say(f"   all three engines agree row by row: grades A-E {ref['grades']}, {ref['hard_fail']:,} "
            f"hard-rule failures, total expected loss ${ref['expected_loss']:,.0f}")
        for name, app_id, pd_, g_ref, g_other in edge:
            say(f"   note: application {app_id} has PD {pd_:.17f}, exactly on a grade boundary - "
                f"Pandas says {g_ref}, {name} says {g_other} (floating-point rounding order)")
        for name, t in (("Python loop (itertuples)", t_loop), ("Pandas (vectorized)", t_pd),
                        ("DuckDB (SQL over the DataFrame)", t_duck)):
            say(f"   {name:<33}{t:8.3f}s   {t_loop / t:7.1f}x vs. loop   {args.rows / t:12,.0f} rows/s")
        timing_rows.append((title.split(" (")[0], t_loop, t_pd, t_duck))

        if decline is None:
            # --- 3. Aggregate the scored book
            con.register("scored", r_duck)
            t_pagg, (pm, pg) = best_of(lambda: pandas_aggregate(r_pd), args.repeat)
            t_dagg, (dm, dg) = best_of(lambda: duckdb_aggregate(con), args.repeat)
            assert np.allclose(pm["expected_loss"].to_numpy(), dm["expected_loss"].to_numpy())
            assert int(pg.to_numpy().sum()) == int(dg["n"].sum())

    say(f"\n3. AGGREGATE  expected loss by market + risk grade x status")
    say(f"   Pandas groupby + crosstab   {t_pagg:.3f}s")
    say(f"   DuckDB GROUP BY             {t_dagg:.3f}s   (results match)")

    # --- 4. The full app request on this database (SQL + Pandas + rule messages + report text)
    os.environ["MORTGAGE_DB"] = str(db_path.relative_to(config.BASE_DIR))
    config.DB_PATH = db_path
    t_app, res = best_of(lambda: analysis.run_analysis({"analysis": "portfolio"}), 1)
    say(f"\n4. APP  'Portfolio Overview' request end-to-end on {res['rows']:,} applications: {t_app:.2f}s "
        f"(SQL extract + Pandas model + rules + report)")

    say("\nSummary (seconds; lower is better)")
    say(f"   {'scenario':<12}{'Python loop':>13}{'Pandas':>10}{'DuckDB':>10}")
    for name, a, b, c in timing_rows:
        say(f"   {name:<12}{a:13.3f}{b:10.3f}{c:10.3f}")

    out = config.DATA_DIR / f"scale_test_{args.rows // 1000}k_results.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nResults saved to {out}")


if __name__ == "__main__":
    main()
