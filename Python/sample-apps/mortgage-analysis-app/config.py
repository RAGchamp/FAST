"""Settings for the Mortgage Analysis app: paths, seed values and the underwriting thresholds
that the business rules in analysis.py use. Change a threshold here and every analysis picks it up."""
import os
from datetime import date
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
# Set MORTGAGE_DB to point the app at another database, e.g. the 100K one built by scale_test.py
DB_PATH = BASE_DIR / os.environ.get("MORTGAGE_DB", "data/mortgage.db")

HOST = "127.0.0.1"
PORT = 5050

# Synthetic data
RANDOM_SEED = 42            # same seed -> same 100 applicants every time the database is rebuilt
NUM_APPLICANTS = 100
NUM_OPEN = 30               # the most recent applications stay Open; the rest get a decision
OPEN_SHARE = 0.30           # same 30% share when a larger database is generated
AS_OF_DATE = date(2026, 12, 1)

# ----------------------------------------------------------------------------- underwriting rules
FORECLOSURE_COST_PCT = 12.0     # legal, holding, repairs and sales commission, as % of sale value
MIN_RESERVE_MONTHS = 1.0        # hard rule: liquid assets must cover at least 1 month of PITI
BANKRUPTCY_WAIT_YEARS = 4       # hard rule: bankruptcy must be at least this many years old
MAX_DELINQUENCIES_24M = 2       # hard rule: more than this many 30+ day lates in 24 months fails
MAX_APPRAISAL_GAP_PCT = 5.0     # hard rule: appraisal may not come in more than 5% under price
MIN_VERIFIED_INCOME_SHARE = 0.5 # hard rule: at least half of stated income must be verified

PROPERTY_TAX_RATE_PCT = 1.2     # annual, of purchase price
INSURANCE_RATE_PCT = 0.35       # annual, of purchase price (doubled in flood zones / FL)
PMI_RATE_PCT = 0.6              # annual, of loan amount, when LTV > 80%

# Probability of default: base annual rate by credit band, before multipliers
CREDIT_BANDS = [               # (lower bound, label, base PD)
    (760, "Excellent (760+)", 0.004),
    (720, "Very Good (720-759)", 0.008),
    (680, "Good (680-719)", 0.015),
    (620, "Fair (620-679)", 0.035),
    (0, "Poor (<620)", 0.080),
]

# Risk grade from probability of default (upper bounds)
RISK_GRADES = [(0.015, "A"), (0.03, "B"), (0.06, "C"), (0.12, "D"), (1.01, "E")]
GRADE_LABELS = {"A": "Low", "B": "Moderate", "C": "Elevated", "D": "High", "E": "Severe"}

# Job-loss model
EMPLOYMENT_TYPE_MULT = {"W-2 Salaried": 1.0, "W-2 Hourly": 1.3, "Self-Employed": 1.5,
                        "Contract/1099": 1.8, "Retired": 0.0}
NATIONAL_UNEMPLOYMENT_PCT = 4.0

# Correlation uplift for the "double trigger" (price falls AND borrower loses job): in a
# recession both happen together, so the joint chance is higher than independent odds.
DOUBLE_TRIGGER_CORRELATION = 1.5
