"""SQLite schema and connection helpers for the Mortgage Analysis app."""
import sqlite3
from contextlib import contextmanager

import config

SCHEMA = """
DROP TABLE IF EXISTS mortgage_notes;
DROP TABLE IF EXISTS mortgage_applications;
DROP TABLE IF EXISTS properties;
DROP TABLE IF EXISTS assets;
DROP TABLE IF EXISTS credit_profiles;
DROP TABLE IF EXISTS employment;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS loan_products;
DROP TABLE IF EXISTS industry_risk;
DROP TABLE IF EXISTS market_conditions;
DROP TABLE IF EXISTS loan_officers;

-- Reference tables --------------------------------------------------------------------------

CREATE TABLE loan_officers (
    officer_id          INTEGER PRIMARY KEY,
    first_name          TEXT    NOT NULL,
    last_name           TEXT    NOT NULL,
    branch              TEXT    NOT NULL,
    nmls_id             TEXT    NOT NULL UNIQUE,
    years_experience    INTEGER NOT NULL
);

CREATE TABLE market_conditions (                 -- local housing market, used for price-decline risk
    market_id               INTEGER PRIMARY KEY,
    city                    TEXT    NOT NULL,
    state                   TEXT    NOT NULL,
    median_home_price       REAL    NOT NULL,
    price_change_12m_pct    REAL    NOT NULL,    -- year-over-year change in median price
    volatility_index        INTEGER NOT NULL CHECK (volatility_index BETWEEN 1 AND 10),
    months_of_inventory     REAL    NOT NULL,    -- > 6 = buyer's market, prices under pressure
    local_unemployment_pct  REAL    NOT NULL,
    as_of_date              TEXT    NOT NULL,
    UNIQUE (city, state)
);

CREATE TABLE industry_risk (                     -- used for job-loss risk
    industry                TEXT PRIMARY KEY,
    annual_layoff_rate_pct  REAL NOT NULL,
    cyclicality             TEXT NOT NULL
);

CREATE TABLE loan_products (
    product_id          INTEGER PRIMARY KEY,
    product_name        TEXT    NOT NULL,
    loan_type           TEXT    NOT NULL CHECK (loan_type IN ('Conventional', 'FHA', 'Jumbo')),
    term_years          INTEGER NOT NULL,
    rate_type           TEXT    NOT NULL,
    base_rate_pct       REAL    NOT NULL,
    min_credit_score    INTEGER NOT NULL,
    max_ltv_pct         REAL    NOT NULL,
    max_dti_pct         REAL    NOT NULL
);

-- Applicant tables --------------------------------------------------------------------------

CREATE TABLE customers (
    customer_id         INTEGER PRIMARY KEY,
    first_name          TEXT    NOT NULL,
    last_name           TEXT    NOT NULL,
    date_of_birth       TEXT    NOT NULL,
    email               TEXT    NOT NULL,
    phone               TEXT    NOT NULL,
    marital_status      TEXT    NOT NULL,
    dependents          INTEGER NOT NULL,
    first_time_buyer    INTEGER NOT NULL CHECK (first_time_buyer IN (0, 1))
);

CREATE TABLE employment (                        -- one row per income source; is_primary marks the main job
    employment_id       INTEGER PRIMARY KEY,
    customer_id         INTEGER NOT NULL REFERENCES customers (customer_id),
    employer            TEXT    NOT NULL,
    job_title           TEXT    NOT NULL,
    industry            TEXT    NOT NULL REFERENCES industry_risk (industry),
    employment_type     TEXT    NOT NULL,
    years_in_role       REAL    NOT NULL,
    annual_income       REAL    NOT NULL,
    income_verified     INTEGER NOT NULL CHECK (income_verified IN (0, 1)),
    is_primary          INTEGER NOT NULL CHECK (is_primary IN (0, 1))
);

CREATE TABLE credit_profiles (
    customer_id             INTEGER PRIMARY KEY REFERENCES customers (customer_id),
    credit_score            INTEGER NOT NULL,
    bureau                  TEXT    NOT NULL,
    report_date             TEXT    NOT NULL,
    delinquencies_24m       INTEGER NOT NULL,
    bankruptcies_7y         INTEGER NOT NULL,
    years_since_bankruptcy  REAL,
    credit_utilization_pct  REAL    NOT NULL,
    open_tradelines         INTEGER NOT NULL,
    monthly_debt_payments   REAL    NOT NULL     -- car, student loan, card minimums (not the new mortgage)
);

CREATE TABLE assets (
    customer_id         INTEGER PRIMARY KEY REFERENCES customers (customer_id),
    checking_balance    REAL NOT NULL,
    savings_balance     REAL NOT NULL,
    retirement_balance  REAL NOT NULL,
    gift_funds          REAL NOT NULL
);

CREATE TABLE properties (
    property_id         INTEGER PRIMARY KEY,
    street_address      TEXT    NOT NULL,
    market_id           INTEGER NOT NULL REFERENCES market_conditions (market_id),
    zip_code            TEXT    NOT NULL,
    property_type       TEXT    NOT NULL,
    year_built          INTEGER NOT NULL,
    square_feet         INTEGER NOT NULL,
    purchase_price      REAL    NOT NULL,
    appraised_value     REAL    NOT NULL,
    flood_zone          TEXT    NOT NULL,        -- 'X' = minimal risk; 'AE'/'VE' = high-risk zones
    hoa_monthly         REAL    NOT NULL
);

-- Applications and loan officer notes -------------------------------------------------------

CREATE TABLE mortgage_applications (
    application_id      INTEGER PRIMARY KEY,
    application_number  TEXT    NOT NULL UNIQUE,
    customer_id         INTEGER NOT NULL REFERENCES customers (customer_id),
    property_id         INTEGER NOT NULL REFERENCES properties (property_id),
    officer_id          INTEGER NOT NULL REFERENCES loan_officers (officer_id),
    product_id          INTEGER NOT NULL REFERENCES loan_products (product_id),
    occupancy_type      TEXT    NOT NULL CHECK (occupancy_type IN ('Primary Residence', 'Second Home', 'Investment')),
    application_date    TEXT    NOT NULL,
    loan_amount         REAL    NOT NULL,
    down_payment        REAL    NOT NULL,
    interest_rate_pct   REAL    NOT NULL,
    status              TEXT    NOT NULL CHECK (status IN ('Open', 'Closed-Accepted', 'Closed-Rejected')),
    decision_date       TEXT,
    reject_reason       TEXT,
    CHECK ((status = 'Closed-Rejected') = (reject_reason IS NOT NULL)),
    CHECK ((status = 'Open') = (decision_date IS NULL))
);

CREATE TABLE mortgage_notes (                    -- the loan officer's analysis of the applicant
    note_id                     INTEGER PRIMARY KEY,
    application_id              INTEGER NOT NULL REFERENCES mortgage_applications (application_id),
    officer_id                  INTEGER NOT NULL REFERENCES loan_officers (officer_id),
    note_date                   TEXT    NOT NULL,
    note_type                   TEXT    NOT NULL CHECK (note_type IN ('Risk Assessment', 'Follow-up', 'Decision')),
    credit_worthiness           TEXT,   -- Strong / Adequate / Weak / Poor
    income_source               TEXT,   -- e.g. 'W-2 Salaried, verified'
    income_stability            TEXT,   -- Stable / Moderate / Unstable
    property_risk               TEXT,   -- Low / Moderate / High / Very High
    prob_price_decline_pct      REAL,   -- officer's estimate: chance of a 10%+ local price fall in 12 months
    prob_job_loss_pct           REAL,   -- officer's estimate: chance the borrower loses their income in 12 months
    est_foreclosure_loss_pct    REAL,   -- officer's estimate: % of principal lost if the bank forecloses
    overall_risk                TEXT,   -- Low / Moderate / Elevated / High / Severe
    note_text                   TEXT    NOT NULL
);

CREATE INDEX ix_app_status   ON mortgage_applications (status);
CREATE INDEX ix_app_officer  ON mortgage_applications (officer_id);
CREATE INDEX ix_emp_customer ON employment (customer_id);
CREATE INDEX ix_note_app     ON mortgage_notes (application_id);
"""

TABLES = ["loan_officers", "market_conditions", "industry_risk", "loan_products", "customers",
          "employment", "credit_profiles", "assets", "properties", "mortgage_applications",
          "mortgage_notes"]


def connect(path=None):
    conn = sqlite3.connect(path or config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def session():
    """Open a connection and always close it (sqlite3's own `with conn:` only commits)."""
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def create_schema(conn):
    conn.executescript(SCHEMA)


def ensure_database():
    """Build and seed the database the first time the app runs."""
    if not config.DB_PATH.exists():
        import seed_data
        seed_data.build_database()


def table_counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
