"""Builds HOW-MORT-ANALYSIS-APP-WORKS-STEP-BY-STEP.html, the step-by-step code walkthrough of
mortgage-analysis-app/.

Every code excerpt is pulled from the live modules (inspect.getsourcelines / text markers), so the
code and line numbers in the document are exactly what runs. Worked-example values come from the
real database (built automatically if it is missing).

Rerun it whenever the app's code changes:

    cd Python/sample-apps
    python build_walkthrough.py

If you rename or remove a function the document quotes, the script stops with an error naming it,
so the walkthrough can never silently fall out of date."""
import html
import inspect
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE / "mortgage-analysis-app"
OUT = HERE / "HOW-MORT-ANALYSIS-APP-WORKS-STEP-BY-STEP.html"
sys.path.insert(0, str(APP))
os.chdir(APP)

import analysis  # noqa: E402
import app as appmod  # noqa: E402
import config  # noqa: E402
import db  # noqa: E402
import scale_test  # noqa: E402
import seed_data  # noqa: E402

# The page <head>: Bootstrap, highlight.js and the project's document styles (same as the other
# step-by-step documents).
HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>How the Mortgage Analysis App Works — Step by Step</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/highlight.js@11.9.0/styles/vs2015.min.css">
<style>
  :root{
    --biz-blue:#0d6efd;
    --biz-blue-light:#6ea8fe;
    --biz-blue-dark:#084298;
    --biz-yellow:#ffc107;
    --biz-red:#dc3545;
    --biz-green:#198754;
    --biz-purple:#6f42c1;
    --nav-blue:#04264d;
    --nav-yellow:#ffd60a;
  }
  body{ background:#f7f8fa; margin:0; }

  /* Sticky top nav */
  .topnav{
    position:sticky; top:0; z-index:1030;
    background:var(--nav-blue);
    color:var(--nav-yellow);
    padding:.9rem 1.5rem;
    display:flex;
    justify-content:space-between;
    align-items:center;
    box-shadow:0 .15rem .5rem rgba(0,0,0,.25);
  }
  .topnav .brand{ display:inline-flex; align-items:center; text-decoration:none; }
  .topnav .brand-logo{ height:44px; width:auto; display:block; }
  .topnav .tagline{
    font-weight:600; font-size:1.05rem; color:var(--nav-yellow);
    letter-spacing:.15em; word-spacing:.6em; font-style:italic;
  }
  @media (max-width:576px){
    .topnav{ flex-direction:column; text-align:center; gap:.4rem; padding:.75rem 1rem; }
  }

  section[id]{ scroll-margin-top:84px; }
  html{ scroll-behavior:smooth; }

  .hero{
    background:linear-gradient(120deg, var(--biz-blue-dark) 0%, var(--biz-blue) 55%, #3d8bfd 100%);
    color:#fff;
  }
  .hero code{ color:#fff; background:rgba(255,255,255,.15); }
  .accent-blue{ border-left:5px solid var(--biz-blue); }
  .accent-green{ border-left:5px solid var(--biz-green); }
  .accent-red{ border-left:5px solid var(--biz-red); }
  .accent-yellow{ border-left:5px solid var(--biz-yellow); }
  .accent-purple{ border-left:5px solid var(--biz-purple); }

  .section-title{
    display:inline-flex; align-items:center; gap:.6rem;
    padding-bottom:.4rem; border-bottom:3px solid var(--biz-blue);
    margin-bottom:1.25rem;
  }
  .toc-num{
    display:inline-flex; align-items:center; justify-content:center;
    width:1.8rem; height:1.8rem; border-radius:50%;
    background:var(--biz-yellow); color:#2b2b2b; font-weight:700; font-size:.85rem;
    margin-right:.5rem; flex:none;
  }
  .toc-list a{ text-decoration:none; color:#212529; }
  .toc-list a:hover{ color:var(--biz-blue); text-decoration:underline; }
  .toc-item{ display:flex; align-items:center; padding:.4rem 0; }
  .back-to-top{ font-size:.85rem; }
  .color-key-dot{ width:.9rem; height:.9rem; border-radius:50%; display:inline-block; margin-right:.4rem; }
  table thead th{ background:#eef3fb; }

  /* VS Code style dark code windows */
  .code-window{ background:#084298; border-radius:.5rem; overflow:hidden; margin:1rem 0 1.5rem; box-shadow:0 .25rem .75rem rgba(0,0,0,.3); }
  .code-window .code-titlebar{
    background:#323233; color:#cccccc; padding:.45rem .9rem; font-size:.8rem;
    display:flex; align-items:center; gap:.4rem; font-family:'Segoe UI',Roboto,sans-serif;
  }
  .code-window .dot{ width:.7rem; height:.7rem; border-radius:50%; display:inline-block; }
  .dot-red{ background:#ff5f56; } .dot-yellow{ background:#ffbd2e; } .dot-green{ background:#27c93f; }
  .code-window .code-filename{ margin-left:.5rem; opacity:.85; }
  .code-window pre{ margin:0 !important; padding:1rem 1.25rem !important; background:#084298 !important; overflow-x:auto; }
  .code-window code, .code-window code *{ font-family:'Fira Code',Consolas,Monaco,monospace; font-size:.85rem; background:transparent !important; color:#ffffff !important; font-weight:700 !important; text-shadow:none; }

  .badge-tool{ background:#04264d; color:var(--nav-yellow); }

  /* Step-by-step walkthrough boxes */
  .step-box{
    background:#e9ecef;
    border-radius:.5rem;
    overflow:hidden;
    margin:0 0 1.25rem;
    box-shadow:0 .15rem .5rem rgba(0,0,0,.12);
  }
  .step-box .step-bar{
    background:var(--nav-blue);
    color:#5BF527;
    font-weight:700;
    padding:.5rem 1.1rem;
    font-size:.95rem;
    letter-spacing:.02em;
  }
  .step-box .step-bar .step-title{
    font-weight:700;
  }
  .step-box .step-body{ padding:1rem 1.25rem; }
  .step-box .step-body p:last-child{ margin-bottom:0; }
  .step-box .step-file{
    font-family:'Fira Code',Consolas,Monaco,monospace;
    font-size:.8rem;
    margin-bottom:.7rem;
  }
  .step-box .step-file mark{
    background:var(--biz-yellow);
    color:#2b2b2b;
    padding:.15rem .5rem;
    border-radius:.25rem;
    font-weight:600;
  }
  .step-box .step-file .arrow{ color:#6c757d; margin:0 .3rem; font-family:'Segoe UI',Roboto,sans-serif; }

  footer{ background:var(--nav-blue); }
  footer a{ color:#fff; }
</style>
</head>
"""

EXAMPLE_ID = 78
esc = html.escape


# ------------------------------------------------------------------ source helpers

def file_lines(name):
    return (APP / name).read_text(encoding="utf-8").splitlines()


def src(obj):
    lines, start = inspect.getsourcelines(obj)
    fname = Path(inspect.getsourcefile(obj)).name
    return "".join(lines).rstrip("\n"), fname, start, start + len(lines) - 1


def block(name, start_pat, end_pat=None, include_end=False, start_after=0):
    """Lines of file `name` from the first line containing start_pat (searching from line
    start_after) up to the line before end_pat (or including it)."""
    lines = file_lines(name)
    s = next(i for i, l in enumerate(lines) if i >= start_after and start_pat in l)
    if end_pat is None:
        e = len(lines) - 1
    else:
        e = next(i for i, l in enumerate(lines) if i > s and end_pat in l)
        if not include_end:
            e -= 1
    while e > s and not lines[e].strip():
        e -= 1
    return "\n".join(lines[s:e + 1]), name, s + 1, e + 1


def code(title, text, lang="python"):
    return (f'<div class="code-window"><div class="code-titlebar"><span class="dot dot-red"></span>'
            f'<span class="dot dot-yellow"></span><span class="dot dot-green"></span>'
            f'<span class="code-filename">{esc(title)}</span></div>'
            f'<pre><code class="language-{lang}">{esc(text)}</code></pre></div>')


def code_src(item, lang="python", label=None):
    text, fname, a, b = item
    return code(f"{fname} · lines {a}–{b}" + (f" · {label}" if label else ""), text, lang)


def ref(item):
    _, fname, a, b = item
    return f"<mark>{fname}</mark><span class=\"arrow\">lines {a}–{b}</span>"


def step(num, title, marks, body):
    files = f'<div class="step-file">{marks}</div>' if marks else ""
    return (f'<div class="step-box"><div class="step-bar">{num} <span class="step-title">— {title}</span></div>'
            f'<div class="step-body">{files}{body}</div></div>')


def card(accent, body, h=None):
    head = f"<h5>{h}</h5>" if h else ""
    return f'<div class="card shadow-sm accent-{accent} mb-4"><div class="card-body">{head}{body}</div></div>'


def table(headers, rows, widths=None, small=False):
    ths = "".join(f'<th{f" style=\"width:{widths[i]}\"" if widths and widths[i] else ""}>{h}</th>'
                  for i, h in enumerate(headers))
    trs = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    cls = "table table-bordered align-middle mb-0" + (" table-sm" if small else "")
    return (f'<div class="card shadow-sm mb-4"><div class="card-body p-0"><div class="table-responsive">'
            f'<table class="{cls}"><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table></div></div></div>')


def section(sid, num, title, body):
    return (f'<section id="{sid}" class="mb-5"><h2 class="section-title">{num}. {title}</h2>{body}'
            f'<p class="back-to-top mt-2"><a href="#toc">↑ Back to Table of Contents</a></p></section>')


def c(x):
    return f"<code>{esc(str(x))}</code>"


# ------------------------------------------------------------------ live example data

db.ensure_database()
with db.session() as conn:
    full = analysis.load_dataset(conn)
    counts = db.table_counts(conn)
ex = full[full["application_id"] == EXAMPLE_ID].iloc[0]
where_demo = analysis.build_where({"status": "Closed-Rejected", "state": "FL", "loan_type": "", "officer_id": "4"})
resp = analysis.run_analysis({"analysis": "rejections", "state": "FL", "show_steps": True})
resp_short = {"text": resp["text"][:120] + "...", "blocks": "[ ... see Step 12.4 ... ]",
              "rows": resp["rows"], "seconds": resp["seconds"],
              "title": resp["title"]}
trace_part = resp["text"][resp["text"].index("HOW THIS WAS COMPUTED"):]
trace_lines = [l for l in trace_part.splitlines()]
# keep the trace readable: first SQL statement abbreviated, the rest in full
trace_text = "\n".join(trace_lines)
trace_text = re.sub(r"(\[SQL\] -> \d+ rows\nSELECT a\.application_id.*?\n)(.*?)(\nFROM mortgage_applications a)",
                    lambda m: m.group(1) + "       ... 40 more columns ..." + m.group(3), trace_text, flags=re.S)
app_report = analysis.run_analysis({"analysis": "applicant", "application_id": EXAMPLE_ID})["text"]
risk_block = app_report[app_report.index("Risk model"):app_report.index("Loan officer's estimates")].rstrip()

loc = lambda obj: "{}:{}".format(Path(inspect.getsourcefile(obj)).name, inspect.getsourcelines(obj)[1])


def money(v):
    return f"${v:,.0f}"


# ------------------------------------------------------------------ document parts

S = []

# 0. OVERVIEW ---------------------------------------------------------------------------------
files = [
    ("app.py", "Flask web server: three routes; builds the database on first start", "Always (it is the program you run)"),
    ("config.py", "Paths, port, seed values and every underwriting threshold", "Imported first, by everything"),
    ("db.py", "The SQLite schema (11 tables) and connection helpers", "At start-up, and on every request"),
    ("seed_data.py", "Generates the 100 synthetic applicants and the loan officers' notes", "Only when the database is missing, or when you run it"),
    ("analysis.py", "The engine: SQL extraction, Pandas risk model, rules, six reports", "On every Analyze Data click"),
    ("templates/index.html", "The page: the form, plus JavaScript that calls the API and draws the report as boxes", "In the browser"),
    ("scale_test.py", "The 100,000-applicant benchmark (Python loop vs. Pandas vs. DuckDB)", "Only when you run it"),
]
nlines = {f: len(file_lines(f)) for f, _, _ in files}
overview = card("blue", (
    "<p>The Mortgage Analysis app is seven files. This document follows the code in the order it actually "
    "runs: start-up, building the database, loading the page, and then — the main event — what happens "
    "between clicking <strong>Analyze Data</strong> and the report appearing on the page. Every code "
    "excerpt below is copied from the real files, with their real line numbers.</p>"
    + code("the four flows through the code", """A. START-UP            start.bat ─► python app.py
                          ├─ import config, db, analysis        (module-level code runs)
                          ├─ db.ensure_database()               (database missing? ─► flow B)
                          └─ app.run(127.0.0.1:5050)

B. BUILD THE DATABASE  seed_data.build_database()
                          ├─ db.create_schema()                 11 tables
                          ├─ insert_reference()                 officers, markets, industries, products
                          ├─ generate_applicants()              100 x customer, job(s), credit, assets,
                          │                                     property, application (status 'Open')
                          └─ decide_and_annotate()              analysis.load_dataset() ─► decisions,
                                                                reject reasons, loan officer notes

C. LOAD THE PAGE       GET /  ─► app.index() ─► analysis.form_options()  ─► render templates/index.html

D. ANALYZE DATA        browser params() ─► fetch POST /api/analyze ─► app.api_analyze()
                          └─ analysis.run_analysis()
                               ├─ load_dataset()      SQL ─► income_summary ─► merge
                               │                      ─► compute_metrics ─► apply_rules
                               ├─ load_notes()        (Notes Review / Applicant report only)
                               └─ REPORTS[kind]()     Pandas ─► report text
                          ◄─ JSON {text, blocks, ...} ─► render() ─► green boxes""", "plaintext")
    + "<p class=\"mb-0\">Throughout, one real applicant is followed as a worked example: "
    f"<strong>{esc(ex.applicant_name)}</strong> ({c(ex.application_number)}), buying a "
    f"{esc(ex.property_type.lower())} in {esc(ex.city)}, {esc(ex.state)} with an {esc(ex.loan_type)} loan.</p>"))
overview += table(["File", "Lines", "What it does", "When its code runs"],
                  [(c(f), str(nlines[f]), d, w) for f, d, w in files], ["18%", "7%", "45%", "30%"])
S.append(section("overview", 0, "Overview — Seven Files, Four Flows", overview))

# 1. START-UP ---------------------------------------------------------------------------------
app_src = (APP / "app.py").read_text(encoding="utf-8").rstrip("\n")
startup = card("blue", "<p class=\"mb-0\"><code>start.bat</code> checks that Python, Flask, Pandas and NumPy are "
               "installed, opens the browser after a few seconds, and runs <code>python app.py</code>. "
               "Everything after that is Python.</p>")
startup += step("1.1", "app.py — the whole file", "<mark>app.py</mark>",
                code(f"app.py · lines 1–{nlines['app.py']}", app_src)
                + "<p>Python executes this file top to bottom:</p><ol>"
                  "<li><code>import analysis</code> runs first — and <code>analysis</code> itself imports "
                  "<code>config</code> and <code>db</code>, so their module-level code (constants, the "
                  "schema string) runs before anything else.</li>"
                  "<li><code>app = Flask(__name__)</code> creates the web app; the three "
                  "<code>@app.route</code> decorators register URL → function mappings. Nothing is served yet.</li>"
                  "<li><code>db.ensure_database()</code> runs at import time — if "
                  "<code>data/mortgage.db</code> does not exist, the whole of flow B (Section 4) happens now.</li>"
                  "<li><code>app.run(...)</code> starts the server and blocks, waiting for requests.</li></ol>")
startup += card("yellow", "<p class=\"mb-0\"><code>app.py</code> deliberately contains no business logic. "
                "Its routes only translate HTTP to a Python call and back — <code>api_analyze()</code> turns "
                "a <code>ValueError</code> from the engine into an HTTP 400 with the message, so bad input "
                "(no applicant chosen, a 99% price decline) gets a readable error instead of a crash.</p>")
S.append(section("startup", 1, "Step 1 — Starting the App: <code>app.py</code>", startup))

# 2. CONFIG -----------------------------------------------------------------------------------
cfg = card("yellow", "<p class=\"mb-0\">Every number a business user might want to change — a threshold, a "
           "rate, a model weight — lives here, not inside the logic. <code>analysis.py</code> reads them as "
           "<code>config.MIN_RESERVE_MONTHS</code>, <code>config.CREDIT_BANDS</code> and so on, so changing "
           "a rule is a one-line edit.</p>")
cfg += step("2.1", "Paths and the database switch", ref(block("config.py", "import os", "HOST =")),
            code_src(block("config.py", "import os", "HOST ="))
            + "<p class=\"mb-0\"><code>DB_PATH</code> reads the <code>MORTGAGE_DB</code> environment variable, so "
              "the same code can run against the 100K-applicant database from the scale test without edits.</p>")
cfg += step("2.2", "Underwriting thresholds and model parameters", ref(block("config.py", "# ---", None)),
            code_src(block("config.py", "# ---", None)))
S.append(section("config", 2, "Step 2 — Settings: <code>config.py</code>", cfg))

# 3. DB ---------------------------------------------------------------------------------------
dbs = card("blue", f"<p class=\"mb-0\"><code>db.py</code> holds the schema as one SQL string ({c('SCHEMA')}) "
           "and four small functions. The two central tables are below; the other nine (customers, employment, "
           "credit_profiles, assets, properties, market_conditions, industry_risk, loan_products, loan_officers) "
           "follow the same pattern.</p>")
dbs += step("3.1", "The applications table — constraints carry business meaning",
            ref(block("db.py", "CREATE TABLE mortgage_applications", ");", True)),
            code_src(block("db.py", "CREATE TABLE mortgage_applications", ");", True), "sql")
            + "<p class=\"mb-0\">The two <code>CHECK</code> lines make SQLite itself refuse a rejected application "
              "without a reason, or an open one with a decision date.</p>")
dbs += step("3.2", "The loan officers' notes table", ref(block("db.py", "CREATE TABLE mortgage_notes", ");", True)),
            code_src(block("db.py", "CREATE TABLE mortgage_notes", ");", True), "sql"))
dbs += step("3.3", "Connection helpers", ref(block("db.py", "def connect", None)),
            code_src(block("db.py", "def connect", None))
            + "<ul class=\"mb-0\"><li><code>connect()</code> opens SQLite and switches foreign keys on (they are "
              "off by default in SQLite).</li><li><code>session()</code> is what the app uses: a context "
              "manager that commits and <strong>always closes</strong>.</li><li><code>ensure_database()</code> "
              "imports <code>seed_data</code> lazily — only when the database is actually missing.</li></ul>")
dbs += card("red", "<p class=\"mb-0\">Why <code>session()</code> exists: Python's own <code>with sqlite3.connect(...) "
            "as conn:</code> only commits — it does <em>not</em> close the connection. Open connections lock the "
            "database file on Windows, which broke rebuilding the data while the server was running.</p>",
            "Pitfall guarded against")
S.append(section("db", 3, "Step 3 — The Database: <code>db.py</code>", dbs))

# 4. SEED -------------------------------------------------------------------------------------
seed = card("blue", "<p class=\"mb-0\">Runs on first start (via <code>ensure_database()</code>) or when you run "
            "<code>python seed_data.py</code>. It creates every row in the database from a fixed random seed, "
            "so the same 100 applicants come back on every rebuild.</p>")
seed += step("4.1", "build_database() — the four phases", ref(src(seed_data.build_database)),
             code_src(src(seed_data.build_database))
             + "<p class=\"mb-0\">The random generators are reset at the start, so building a 2,000- or "
               "100,000-applicant database for the scale test does not disturb the 100-applicant one. "
               "Officer assignment has its own generator (<code>R_OFFICER</code>) for the same reason.</p>")
seed += step("4.2", "insert_reference() — the lookup tables", ref(src(seed_data.insert_reference)),
             code_src(src(seed_data.insert_reference))
             + "<p class=\"mb-0\"><code>executemany</code> inserts each Python list (<code>OFFICERS</code>, "
               "<code>MARKETS</code>, <code>INDUSTRIES</code>, <code>PRODUCTS</code>, defined at the top of the "
               "file) in one call.</p>")
gen_parts = [("customer", "# --- customer", "# --- market and property",
              "Draws a unique name, age, family details and first-time-buyer flag, then inserts the customer."),
             ("market and property", "# --- market and property", "# --- employment",
              "Picks one of 14 cities (weighted), prices the home from that city's median, and gives about 6% "
              "of homes a low appraisal. Florida homes are often in flood zones."),
             ("employment", "# --- employment", "# --- credit",
              "A primary job — or retirement for older applicants — and, for about 18%, a side income. "
              "Income is tied partly to the job's typical salary and partly to the home price, so "
              "debt-to-income comes out realistic."),
             ("credit", "# --- credit", "# --- loan terms",
              "Credit score around 712; late payments and bankruptcies are likelier at lower scores."),
             ("loan terms", "# --- loan terms", "# --- assets",
              "Down payment, occupancy, then the product (via <code>pick_product</code>) and the interest rate "
              "(via <code>rate_for</code>)."),
             ("assets and the application row", "# --- assets", "# ====",
              "Cash reserves and retirement savings, then the application itself — inserted with status "
              "<code>'Open'</code> for now; the real status is decided in 4.4.")]
gen_start = inspect.getsourcelines(seed_data.generate_applicants)[1]
body = "<p>One loop iteration per applicant, in six parts:</p>"
for title, a, b, note in gen_parts:
    blk = block("seed_data.py", a, b, start_after=gen_start)
    body += f"<p class=\"mt-3 mb-1\"><strong>{title}</strong> — {note}</p>" + code_src(blk)
seed += step("4.3", "generate_applicants() — 100 applicants, one at a time",
             f"<mark>seed_data.py</mark><span class=\"arrow\">from line {gen_start}</span>", body)
seed += step("4.4", "decide_and_annotate() — statuses come from the app's own rules engine",
             ref(src(seed_data.decide_and_annotate)), code_src(src(seed_data.decide_and_annotate)))
seed += card("yellow", "<p class=\"mb-0\">The key design choice is the first line of <code>decide_and_annotate()</code>: "
             "<code>analysis.load_dataset(conn)</code>. The generator does not invent reject reasons — it runs "
             "the exact SQL + Pandas pipeline the app uses (Sections 8–11), so every <code>Closed-Rejected</code> "
             "application carries a reason that really matches its data. Only the three "
             "<code>JUDGEMENT_REJECTIONS</code> are officer calls the rules can't see.</p>")
seed += step("4.5", "assessment_note() — the loan officer's written analysis", ref(src(seed_data.assessment_note)),
             code_src(src(seed_data.assessment_note))
             + "<p class=\"mb-0\">The officer's own estimates are the model's numbers plus a personal bias "
               "(each officer leans optimistic or cautious) plus noise, so the Notes Review report has real "
               "disagreements to find.</p>")
seed += card("green", table(["Table", "Rows built"], [(c(k), f"{v:,}") for k, v in counts.items()], ["40%", "60%"])
             .replace('class="card shadow-sm mb-4"', 'class="mb-0"'), "Result in data/mortgage.db")
S.append(section("seed", 4, "Step 4 — Building the Data: <code>seed_data.py</code>", seed))

# 5. PAGE LOAD --------------------------------------------------------------------------------
page = step("5.1", "GET / → index() → form_options()", ref(src(analysis.form_options)),
            code_src(src(appmod.index), label="the route")
            + code_src(src(analysis.form_options))
            + "<p class=\"mb-0\">Every dropdown on the page is filled from the database, not hard-coded: "
              "officers, states, property types and loan types are <code>SELECT DISTINCT</code> queries. "
              "The applicant list is capped at 2,000 so the page stays light on the 100K database.</p>")
page += step("5.2", "The template turns the options into HTML", ref(block("templates/index.html", '<label>Loan officer', "</label>", True)),
             code_src(block("templates/index.html", '<label>Loan officer', "</label>", True), "html")
             + "<p class=\"mb-0\">Jinja's <code>{% for %}</code> loop runs on the server; the browser receives "
               "plain <code>&lt;option&gt;</code> tags.</p>")
S.append(section("page", 5, "Step 5 — Loading the Page", page))

# 6. BROWSER ----------------------------------------------------------------------------------
js1 = block("templates/index.html", "function syncForm()", "function params()")
js2 = block("templates/index.html", "function params()", "// ----")
js3 = block("templates/index.html", 'btn.addEventListener("click"', '$("reset")')
brw = step("6.1", "syncForm() — keep the form consistent", ref(js1), code_src(js1, "javascript")
           + "<p class=\"mb-0\">Choosing <em>Applicant Risk Report</em> enables the applicant picker and "
             "disables the filters (they don't apply to one applicant); the button stays disabled until an "
             "applicant is chosen.</p>")
brw += step("6.2", "params() and the Analyze Data click", ref(js3), code_src(js2, "javascript")
            + code_src(js3, "javascript")
            + "<p class=\"mb-0\"><code>params()</code> collects every field into one JSON object; the click "
              "handler POSTs it to <code>/api/analyze</code>, then either draws the report (Section 13) and "
              "a status line, or shows the server's error message in red.</p>")
brw += card("green", "<p>For example, choosing <em>Rejection Analysis</em>, state <em>FL</em> and ticking "
            "<em>Show SQL &amp; Pandas steps</em> sends:</p>"
            + code("request body", json.dumps({"analysis": "rejections", "show_steps": True, "application_id": "",
                                                "status": "", "officer_id": "", "state": "FL", "property_type": "",
                                                "loan_type": "", "credit_band": "", "price_decline_pct": "",
                                                "job_loss_mult": "1"}, indent=2), "json"), "Worked example")
S.append(section("browser", 6, "Step 6 — Clicking Analyze Data (the browser side)", brw))

# 7. RUN_ANALYSIS -----------------------------------------------------------------------------
ra = step("7.1", "api_analyze() — the route", ref(src(appmod.api_analyze)), code_src(src(appmod.api_analyze)))
ra += step("7.2", "run_analysis() — the conductor", ref(src(analysis.run_analysis)),
           code_src(src(analysis.run_analysis))
           + "<p>In order, it:</p><ol>"
             "<li><strong>Validates</strong> — unknown analysis, missing applicant, or a price decline outside "
             "0–60% raise <code>ValueError</code> (→ HTTP 400).</li>"
             "<li><strong>Builds the filters</strong> — for the Applicant report they are replaced by just the "
             "application id.</li>"
             "<li><strong>Opens a <code>Trace</code></strong> that will record every SQL and Pandas step.</li>"
             "<li><strong>Loads the data</strong> with <code>load_dataset()</code> (Section 8). The Stress Test "
             "calls it twice — once without the scenario as a baseline, once with it.</li>"
             "<li><strong>Fetches notes</strong> only for the reports that show them.</li>"
             "<li><strong>Dispatches</strong> to the report function through the <code>REPORTS</code> dict "
             "(Section 12) and returns the report as plain text <em>and</em> as structured blocks, with the row "
             "count and elapsed time.</li></ol>")
ra += card("yellow", "<p class=\"mb-0\"><code>messages=(kind == \"applicant\")</code> is a performance decision found "
           "by profiling the 100K scale test: writing a text message for every failing rule check cost 10.7 s at "
           "100,000 rows, and only the Applicant report shows them. The decisions themselves are always computed.</p>")
S.append(section("run", 7, "Step 7 — The Server Side: <code>run_analysis()</code>", ra))

# 8. LOAD_DATASET -----------------------------------------------------------------------------
ld = step("8.1", "load_dataset() — the extraction pipeline", ref(src(analysis.load_dataset)),
          code_src(src(analysis.load_dataset)))
ld += step("8.2", "build_where() — filters become a parameterized WHERE clause", ref(src(analysis.build_where)),
           code_src(src(analysis.build_where))
           + "<p>Live output for status = Closed-Rejected, state = FL, officer = 4 (the empty loan type is skipped):</p>"
           + code("analysis.build_where(...) returns", f"{where_demo[0]}\n\nparams = {where_demo[1]}", "plaintext"))
ld += card("red", "<p class=\"mb-0\">Values are never pasted into the SQL text — they travel separately as "
           "<code>params</code> and SQLite binds them to the <code>?</code> placeholders. A value like "
           "<code>FL' OR '1'='1</code> is just a state that matches nothing, not an SQL injection.</p>",
           "Pitfall guarded against")
ld += step("8.3", "The main query — eight tables joined into one row per application",
           ref(block("analysis.py", 'APPLICATIONS_SQL = """', '"""', True, start_after=30)),
           code_src(block("analysis.py", 'APPLICATIONS_SQL = """', '"""', True, start_after=30), "sql"))
ld += step("8.4", "Trace — how the report can explain itself", ref(src(analysis.Trace)),
           code_src(src(analysis.Trace))
           + "<p class=\"mb-0\">Every query goes through <code>Trace.sql()</code>, which runs "
             "<code>pd.read_sql_query</code> and records the query, its parameters and the row count. Pandas "
             "functions call <code>trace.pandas(...)</code> to describe what they did.</p>")
ld += card("red", "<p class=\"mb-0\">The <code>pd.to_numeric(...)</code> line in <code>load_dataset()</code>: when "
           "every returned row has a NULL <code>years_since_bankruptcy</code> (for example a single applicant "
           "with no bankruptcy), Pandas types the column <code>object</code> and the bankruptcy rule's "
           "<code>&lt;</code> comparison fails. Converting right after the query fixes it for every caller.</p>",
           "Pitfall guarded against")
S.append(section("load", 8, "Step 8 — Extracting with SQL: <code>load_dataset()</code>", ld))

# 9. INCOME_SUMMARY ---------------------------------------------------------------------------
inc = step("9.1", "income_summary() — many income rows → one row per applicant", ref(src(analysis.income_summary)),
           code_src(src(analysis.income_summary))
           + "<ol class=\"mb-0\"><li><code>.where(...)</code> keeps income only where it is verified (0 otherwise).</li>"
             "<li><code>groupby(\"customer_id\").agg(...)</code> sums total and verified income and counts sources.</li>"
             "<li>The primary job's details are picked out with a boolean filter and <code>set_index</code>.</li>"
             "<li>Secondary income is summed separately; <code>.join()</code> lines all three up by customer id.</li>"
             "<li><code>fillna(0.0)</code> gives applicants without a side income a secondary income of 0.</li></ol>")
emp_rows = [e for e in analysis.pd.read_sql_query(analysis.EMPLOYMENT_SQL + " WHERE e.customer_id = ?",
                                                  db.connect(), params=[int(ex.customer_id)]).itertuples()]
inc += card("green", "<p>" + esc(ex.applicant_name) + " has " + str(len(emp_rows)) + " income rows in "
            "<code>employment</code>:</p>"
            + table(["Job", "Type", "Income", "Verified", "Primary"],
                    [(esc(f"{e.job_title} at {e.employer}"), esc(e.employment_type), money(e.annual_income),
                      "yes" if e.income_verified else "no", "yes" if e.is_primary else "no") for e in emp_rows])
            .replace('class="card shadow-sm mb-4"', 'class="mb-3"')
            + f"<p class=\"mb-0\">After <code>income_summary()</code> they become one row: total "
              f"{money(ex.total_income)}, verified {money(ex.verified_income)} "
              f"({ex.verified_income_share:.0%}), secondary {money(ex.secondary_income)}, primary industry "
              f"{esc(ex.industry)} with a {ex.annual_layoff_rate_pct:.1f}% layoff rate.</p>", "Worked example")
S.append(section("income", 9, "Step 9 — Rolling Up Income with Pandas: <code>income_summary()</code>", inc))

# 10. COMPUTE_METRICS -------------------------------------------------------------------------
cm = card("purple", "<p class=\"mb-0\">This is the heart of the app and it contains <strong>no loop over rows</strong>. "
          "Each line operates on a whole column at once — NumPy runs the arithmetic in compiled code for all "
          "applications in one go. <code>np.select</code> replaces if/elif chains, <code>pd.cut</code> turns "
          "numbers into labelled buckets, <code>.map</code> looks values up in a dict, and <code>.clip</code> "
          "caps probabilities.</p>", "Pandas technique: vectorization")
cm += step("10.1", "compute_metrics() — the whole risk model", ref(src(analysis.compute_metrics)),
           code_src(src(analysis.compute_metrics))
           + "<p class=\"mb-0\"><code>monthly_payment()</code> (just above it) is the standard amortization "
             "formula, also written so it works on whole columns.</p>")
rows = [
    ("Monthly income", "total_income / 12", money(ex.monthly_income)),
    ("Principal &amp; interest", f"{money(ex.loan_amount)} at {ex.interest_rate_pct:.3f}% over {ex.term_years} yrs",
     money(ex.monthly_pi)),
    ("Tax + insurance", "1.2% + 0.35% of price, per month", money(ex.monthly_tax_ins)),
    ("Mortgage insurance", "LTV &gt; 80% or FHA", money(ex.monthly_pmi)),
    ("HOA", "from the property", money(ex.hoa_monthly)),
    ("<strong>PITI</strong>", "sum of the four", f"<strong>{money(ex.piti)}</strong>"),
    ("Front-end / back-end DTI", "PITI ÷ income; (PITI + debts) ÷ income",
     f"{ex.front_dti_pct:.1f}% / {ex.back_dti_pct:.1f}% (max {ex.max_dti_pct:.0f}%)"),
    ("LTV", "loan ÷ lower of price and appraisal", f"{ex.ltv_pct:.1f}% (max {ex.max_ltv_pct:g}%)"),
    ("Reserves", "cash ÷ PITI", f"{ex.reserve_months:.1f} months"),
    ("Credit band", f"pd.cut on score {ex.credit_score}", esc(ex.credit_band)),
    ("Chance of job loss", f"{ex.annual_layoff_rate_pct:.1f}% layoff × {esc(ex.employment_type)} × "
     f"{ex.years_in_role:.1f} yrs tenure × local {ex.local_unemployment_pct:.1f}% ÷ 4%", f"{ex.prob_job_loss:.1%}"),
    ("Chance of 10%+ price fall", f"volatility {ex.volatility_index}/10, trend {ex.price_change_12m_pct:+.1f}%, "
     f"{ex.months_of_inventory:.1f} months inventory", f"{ex.prob_price_decline:.1%}"),
    ("Loss if foreclosed (LGD)", f"after a {ex.stress_price_decline_pct:.0f}% price fall and 12% costs",
     f"{ex.lgd_pct:.1f}% ({money(ex.foreclosure_loss_usd)})"),
    ("Probability of default", "band base rate × all multipliers", f"{ex.prob_default:.2%}"),
    ("Expected loss", "PD × LGD × loan", money(ex.expected_loss_usd)),
    ("<strong>Risk grade</strong>", "pd.cut on PD", f"<strong>{ex.risk_grade} ({ex.risk_level})</strong>"),
]
cm += card("green", f"<p>The new columns <code>compute_metrics()</code> adds for {esc(ex.applicant_name)}:</p>"
           + table(["Column", "From", "Value"], rows, ["26%", "50%", "24%"], small=True)
           .replace('class="card shadow-sm mb-4"', 'class="mb-0"'), "Worked example")
cm += card("yellow", "<p class=\"mb-0\">The first line is <code>df.copy(deep=False)</code>, not <code>df.copy()</code>. "
           "The function only <em>adds</em> columns and never changes the caller's, so copying all the data "
           "first bought nothing — and cost 0.5 s at 100,000 rows.</p>")
S.append(section("metrics", 10, "Step 10 — The Risk Model in Pandas: <code>compute_metrics()</code>", cm))

# 11. RULES -----------------------------------------------------------------------------------
hr = block("analysis.py", "HARD_RULES = [", "WARNING_RULES = [")
rules = step("11.1", "HARD_RULES — each rule is (category, test, message)", ref(hr), code_src(hr)
             + "<p class=\"mb-0\">The <strong>test</strong> takes the whole DataFrame and returns a True/False "
               "Series (vectorized). The <strong>message</strong> takes one row and writes the human reason. "
               "<code>WARNING_RULES</code> follows the same shape without a category.</p>")
rules += step("11.2", "apply_rules() — decide for everyone, explain only when asked", ref(src(analysis.apply_rules)),
              code_src(src(analysis.apply_rules))
              + "<ol class=\"mb-0\"><li>Every hard-rule test runs over all rows; "
                "<code>np.logical_or.reduce</code> combines them into one \"failed anything\" array.</li>"
                "<li><code>system_decision</code> is <em>Reject</em> if any rule failed or the risk grade is E.</li>"
                "<li>Only if <code>messages=True</code>: visit the failing rows (<code>itertuples</code>, much "
                "faster than <code>.loc</code> per row) and write each reason.</li></ol>")
fails = list(ex.hard_fails) or ["(none — every hard rule passes)"]
rules += card("green", f"<p>{esc(ex.applicant_name)}'s result:</p>"
              + code("apply_rules() output for " + ex.application_number,
                     "hard_fails      = " + json.dumps(fails, indent=2) + "\nwarnings        = "
                     + json.dumps(list(ex.warnings), indent=2) + f"\nrisk_grade      = '{ex.risk_grade}'"
                     + f"\nsystem_decision = '{ex.system_decision}'", "plaintext")
              + f"<p class=\"mb-0\">Every hard rule passes and the grade is D — a default probability of "
                f"{ex.prob_default:.2%} sits just under the 12% line for grade E — so the system would approve, "
                "with warnings the loan officer must weigh. A DTI above 43% (multiplier 1.2 → 1.6) or one more "
                "late payment (×1.25) would push it past 12% into grade E — an automatic reject.</p>", "Worked example")
S.append(section("rules", 11, "Step 11 — Business Rules: <code>apply_rules()</code>", rules))

# 12. REPORTS ---------------------------------------------------------------------------------
helpers = block("analysis.py", "def money(x):", "def describe_filters")
rep = step("12.1", "Dispatch and formatting helpers", ref(helpers),
           code_src(block("analysis.py", "REPORTS = {", "# ====", start_after=700))
           + code_src(helpers)
           + "<p>Every report builds and returns a list of pieces. Most are plain strings, but "
             "<code>header()</code>, <code>section()</code>, <code>table()</code> and <code>frame()</code> "
             "return a <code>Marked</code> string: ordinary text (so joining the list still gives the plain "
             "report for Copy / Download) that also carries a <code>block</code> dict describing what it is.</p>"
             "<ul class=\"mb-0\"><li><code>table()</code> keeps the <code>DataFrame.to_string()</code> text "
             "and also records the column names and formatted cells, so the page can draw a real HTML table.</li>"
             "<li><code>frame()</code> does the same for tables whose index is data (crosstabs, pivot tables).</li>"
             "<li><code>full_text=</code> names a column the plain text shortens (long reject reasons) but the "
             "page shows in full, because HTML table cells wrap.</li></ul>")
rep_rows = []
for key, fn in analysis.REPORTS.items():
    _, fname, a, b = src(fn)
    ops = {"portfolio": "groupby().agg, reindex, pd.crosstab(margins=True), nlargest",
           "applicant": "single-row access, notes filter, comparison DataFrame",
           "rejections": "str.split().explode(), value_counts, groupby().mean().T, pd.Categorical, crosstab",
           "stress": "two load_dataset() runs, pd.cut buckets, groupby(observed=False), nlargest",
           "notes": "drop_duplicates, merge, map, crosstab of Categoricals, groupby().agg with lambda",
           "officers": "datetime subtraction, groupby().agg, pivot_table"}[key]
    rep_rows.append((esc(analysis.ANALYSES[key]), f"<code>{fn.__name__}()</code><br><small>lines {a}–{b}</small>",
                     ops))
rep += table(["Analysis", "Function", "Main Pandas operations"], rep_rows, ["24%", "26%", "50%"])
rep += step("12.2", "One report in full: report_rejections()", ref(src(analysis.report_rejections)),
            code_src(src(analysis.categorize_reason)) + code_src(src(analysis.report_rejections))
            + "<p class=\"mb-0\">Reject reasons are stored as text joined with <code>\"; \"</code>. "
              "<code>str.split(\"; \").explode()</code> turns one row with three reasons into three rows, and "
              "<code>categorize_reason()</code> maps each back to its rule category before "
              "<code>value_counts()</code> counts them.</p>")
rep += step("12.3", "load_notes() — only for the reports that show notes", ref(src(analysis.load_notes)),
            code_src(src(analysis.load_notes)))
blocks_demo = analysis.run_analysis({"analysis": "rejections"})["blocks"][:4]
for b in blocks_demo:
    if b.get("rows"):
        b["rows"] = b["rows"][:2] + [["..."]]
rep += step("12.4", "to_blocks() — the pieces become structured blocks", ref(src(analysis.to_blocks)),
            code_src(src(analysis.to_blocks))
            + "<p>Called at the end of <code>run_analysis()</code>. The first four blocks of the Rejection "
              "Analysis (table rows shortened here):</p>"
            + code("run_analysis(...)[\"blocks\"][:4]", json.dumps(blocks_demo, indent=2), "json"))
rep += card("green", "<p>The risk-model block of the Applicant report for " + esc(ex.applicant_name) + ":</p>"
            + code("report_applicant() output (excerpt)", risk_block, "plaintext"), "Worked example")
S.append(section("reports", 12, "Step 12 — Building the Report", rep))

# 13. BACK TO BROWSER -------------------------------------------------------------------------
back = step("13.1", "The response", "<mark>app.py</mark><span class=\"arrow\">jsonify(...)</span>",
            "<p>Flask's <code>jsonify</code> turns the dict from <code>run_analysis()</code> into JSON:</p>"
            + code("response (shortened)", json.dumps(resp_short, indent=2), "json")
            + "<p class=\"mb-0\">The click handler (Section 6.2) keeps <code>text</code> for <strong>Copy</strong> "
              "and <strong>Download .txt</strong> (no further server call), passes <code>blocks</code> to "
              "<code>render()</code>, and writes the status line from <code>title</code>, <code>rows</code> and "
              "<code>seconds</code>.</p>")
rnd = block("templates/index.html", "function el(", 'btn.addEventListener("click"')
back += step("13.2", "render() — blocks become green boxes and HTML tables", ref(rnd), code_src(rnd, "javascript")
             + "<ul class=\"mb-0\"><li>A <code>header</code> block becomes the report title; each "
               "<code>section</code> block opens a new light-green box; tables, text and code go into the "
               "current box.</li>"
               "<li><code>renderTable()</code> builds a real table: number columns are right-aligned, crosstab "
               "<em>Total</em> rows are bold, and DataFrame column names become readable headings through "
               "<code>pretty()</code> (<code>back_dti_pct</code> → <em>Back-end DTI %</em>).</li>"
               "<li><code>renderLines()</code> colours PASS / WARN / FAIL lines, bolds note headings and the "
               "decision lines, and turns dot-leader lines (<em>Probability of default ...... 11.95%</em>) into "
               "aligned label/value rows.</li>"
               "<li>Every value is inserted with <code>textContent</code>, never as HTML, so data from the "
               "database can't inject markup.</li>"
               "<li>CSS wraps all text and table cells, so nothing scrolls sideways.</li></ul>")
back += step("13.3", "What “Show SQL &amp; Pandas steps” adds", "<mark>analysis.Trace.render()</mark>",
             "<p>The same request's trace. In the plain text it is appended to the end of the report; on "
             "the page it is the last box. The first query's 40 middle "
             "columns abbreviated here):</p>" + code("report text — trace section", trace_text, "plaintext"))
S.append(section("response", 13, "Step 13 — Back to the Browser", back))

# 14. SCALE TEST ------------------------------------------------------------------------------
sc = card("blue", "<p class=\"mb-0\"><code>python scale_test.py</code> is separate from the web app. It builds "
          "a 100,000-applicant database with <code>seed_data.build_database(path, n)</code>, then scores it "
          "three ways and insists they agree before timing anything.</p>")
sc += step("14.1", "main() — the benchmark flow", ref(src(scale_test.main)), code_src(src(scale_test.main)))
pl = block("scale_test.py", "    bands = sorted(config.CREDIT_BANDS)", "    return pd.DataFrame(out")
sc += step("14.2", "Engine 1 — python_loop(): the model one row at a time", ref(src(scale_test.python_loop)),
           "<p>The same formulas as <code>compute_metrics()</code>, as ordinary Python inside a "
           "<code>for</code> loop (excerpt):</p>" + code_src(pl))
sc += step("14.3", "Engine 2 — pandas_engine(): the app's own code", ref(src(scale_test.pandas_engine)),
           code_src(src(scale_test.pandas_engine)))
duck = block("scale_test.py", "m5 AS (", "FROM m5", True)
sc += step("14.4", "Engine 3 — duckdb_engine(): the same model as one SQL query", ref(src(scale_test.duckdb_sql)),
           code_src(src(scale_test.duckdb_engine))
           + "<p>The SQL is built by <code>duckdb_sql()</code> as a chain of CTEs (<code>inc</code>, "
             "<code>prim</code>, <code>m1</code> … <code>m5</code>) — the last steps:</p>" + code_src(duck, "sql")
           + "<p class=\"mb-0\"><code>con.register(\"apps\", apps)</code> in <code>main()</code> lets DuckDB read "
             "the Pandas DataFrame in place, as if it were a table.</p>")
sc += step("14.5", "check_same() — correctness before speed", ref(src(scale_test.check_same)),
           code_src(src(scale_test.check_same)))
sc += card("green", "<p class=\"mb-0\">Measured on 100,000 applicants: Python loop ~5.9 s, Pandas ~1.3 s, DuckDB "
           "~0.55 s — identical results row by row (one application sits exactly on the 1.5% grade boundary "
           "and is reported by name). Full results and analysis are in the <a href=\"../MORTGAGE-ANALYSIS-APP.html#scale\" "
           "target=\"_blank\" rel=\"noopener\">mortgage app article</a>.</p>", "Result")
S.append(section("scale", 14, "Step 14 — The Scale Test: <code>scale_test.py</code>", sc))

# 15. CALL MAP --------------------------------------------------------------------------------
calls = [
    (appmod.index, "browser GET /", "analysis.form_options()"),
    (appmod.api_analyze, "browser POST /api/analyze", "analysis.run_analysis()"),
    (db.ensure_database, "app.py at import", "seed_data.build_database() if the DB is missing"),
    (seed_data.build_database, "db.ensure_database(), seed_data.py __main__, scale_test.main()",
     "db.create_schema(), insert_reference(), generate_applicants(), decide_and_annotate()"),
    (seed_data.decide_and_annotate, "build_database()", "analysis.load_dataset(), assessment_note()"),
    (analysis.run_analysis, "app.api_analyze()", "load_dataset(), load_notes(), REPORTS[kind]()"),
    (analysis.load_dataset, "run_analysis(), seed_data.decide_and_annotate()",
     "build_where(), Trace.sql(), income_summary(), compute_metrics(), apply_rules()"),
    (analysis.income_summary, "load_dataset(), scale_test.pandas_engine()", "pandas groupby / join"),
    (analysis.compute_metrics, "load_dataset(), scale_test.pandas_engine()", "monthly_payment()"),
    (analysis.apply_rules, "load_dataset()", "HARD_RULES, WARNING_RULES"),
    (analysis.form_options, "app.index()", "db.session()"),
    (scale_test.main, "python scale_test.py", "seed_data.build_database(), python_loop(), pandas_engine(), "
     "duckdb_engine(), check_same(), run_analysis()"),
]
cm_rows = [(f"<code>{fn.__qualname__}()</code>", c(loc(fn)), esc(by), esc(to)) for fn, by, to in calls]
S.append(section("callmap", 15, "Call Map — Who Calls What",
                 card("blue", "<p class=\"mb-0\">Use this as a quick index into the code: where each important "
                      "function lives, what calls it, and what it calls.</p>")
                 + table(["Function", "Defined at", "Called by", "Calls"], cm_rows, ["20%", "18%", "28%", "34%"])))

# ------------------------------------------------------------------ assemble
toc_items = [("overview", "Overview — Seven Files, Four Flows"), ("startup", "Step 1 — Starting the App: <code>app.py</code>"),
             ("config", "Step 2 — Settings: <code>config.py</code>"), ("db", "Step 3 — The Database: <code>db.py</code>"),
             ("seed", "Step 4 — Building the Data: <code>seed_data.py</code>"), ("page", "Step 5 — Loading the Page"),
             ("browser", "Step 6 — Clicking Analyze Data"), ("run", "Step 7 — <code>run_analysis()</code>"),
             ("load", "Step 8 — Extracting with SQL"), ("income", "Step 9 — Rolling Up Income"),
             ("metrics", "Step 10 — The Risk Model in Pandas"), ("rules", "Step 11 — Business Rules"),
             ("reports", "Step 12 — Building the Report"), ("response", "Step 13 — Back to the Browser"),
             ("scale", "Step 14 — The Scale Test"), ("callmap", "Call Map — Who Calls What")]
half = (len(toc_items) + 1) // 2
col = lambda items, off: "".join(f'<div class="toc-item"><span class="toc-num">{i + off}</span>'
                                 f'<a href="#{sid}">{t}</a></div>' for i, (sid, t) in enumerate(items))
toc = (f'<section id="toc" class="mb-5"><h2 class="section-title">Table of Contents</h2><div class="card shadow-sm">'
       f'<div class="card-body"><div class="row toc-list"><div class="col-md-6">{col(toc_items[:half], 0)}</div>'
       f'<div class="col-md-6">{col(toc_items[half:], half)}</div></div></div></div></section>')

head = HEAD
hero = f"""<body>

<div class="topnav">
  <a class="brand" href="../../index.html" title="Back to home"><img class="brand-logo" src="logo.svg" alt="RAG Champ"></a>
  <div class="tagline">MORTGAGE ANALYSIS APP</div>
</div>

<header class="hero py-5">
  <div class="container">
    <div class="row align-items-center">
      <div class="col-lg-9">
        <span class="badge rounded-pill bg-warning text-dark mb-3">Sample App · Code Walkthrough · Python · Flask · SQLite · Pandas</span>
        <h1 class="display-6 fw-bold">How the Mortgage Analysis App Works — Step by Step</h1>
        <p class="lead mb-0">A walkthrough of the code in <code>mortgage-analysis-app\\</code>, in the order it actually runs: <code>app.py</code> starting up, <code>seed_data.py</code> building {counts['mortgage_applications']} synthetic applications into SQLite, the page loading, and then everything that happens between clicking <strong>Analyze Data</strong> and the report appearing — SQL extraction in <code>analysis.py</code>, the Pandas risk model, the business rules and the report text. One real applicant, {esc(ex.applicant_name)}, is followed through every step with the actual values the code computes. For the <em>why</em> and the results, see the companion article <a class="text-white" href="../MORTGAGE-ANALYSIS-APP.html" target="_blank" rel="noopener"><u>Building a Mortgage Risk Analysis App with SQL and Pandas</u></a>.</p>
      </div>
    </div>
  </div>
</header>

<main class="container my-5">
  <div class="mb-5">
    <div class="card border-0 shadow-sm">
      <div class="card-body py-3">
        <div class="row g-2 small text-center text-md-start">
          <div class="col-6 col-md-2"><span class="color-key-dot" style="background:var(--biz-blue);"></span>Blue — a step in the flow / the code</div>
          <div class="col-6 col-md-2"><span class="color-key-dot" style="background:var(--biz-green);"></span>Green — worked example with real values</div>
          <div class="col-6 col-md-3"><span class="color-key-dot" style="background:var(--biz-yellow);"></span>Yellow — design note / why it's built this way</div>
          <div class="col-6 col-md-2"><span class="color-key-dot" style="background:var(--biz-red);"></span>Red — a pitfall the code guards against</div>
          <div class="col-6 col-md-3"><span class="color-key-dot" style="background:var(--biz-purple);"></span>Purple — Pandas technique spotlight</div>
        </div>
      </div>
    </div>
  </div>
"""
foot = """
</main>

<footer class="text-white py-4 mt-5">
  <div class="container text-center small">
    <a href="../../index.html" class="text-white text-decoration-underline">Home</a> &middot; <a href="../MORTGAGE-ANALYSIS-APP.html" class="text-white text-decoration-underline">The Mortgage App Article</a> &middot; <a href="../../contactus.html" class="text-white text-decoration-underline">Contact Us</a>
  </div>
</footer>

<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/highlight.js@11.9.0/build/highlight.min.js"></script>
<script>hljs.highlightAll();</script>
</body>
</html>
"""
OUT.write_text(head + hero + toc + "\n".join(S) + foot, encoding="utf-8")
print(f"wrote {OUT} ({OUT.stat().st_size:,} bytes)")

