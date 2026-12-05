"""Builds data/mortgage.db with synthetic data for a mortgage company: 6 loan officers, 14 housing
markets, 100 applicants with their jobs, credit, assets, properties and applications, and the loan
officers' notes.

Decisions are made by the same rules engine the app uses (analysis.py), so every Closed-Rejected
application carries a reject reason that really matches its data. A few rejections are officer
judgement calls the rules can't see (e.g. undocumented down-payment funds).

Run:  python seed_data.py          (rebuilds the database from scratch; same seed -> same data)
"""
import random
from datetime import date, timedelta

import config
import db

R = random.Random(config.RANDOM_SEED)
R_OFFICER = random.Random(config.RANDOM_SEED + 1)   # separate stream so territory changes don't reshuffle the data

OFFICERS = [
    ("Maria", "Alvarez", "Hartford, CT", "NMLS-402117", 14),
    ("James", "Okafor", "Stamford, CT", "NMLS-388205", 9),
    ("Priya", "Raman", "Boston, MA", "NMLS-451932", 6),
    ("Tom", "Becker", "Tampa, FL", "NMLS-367741", 21),
    ("Linda", "Chen", "Dallas, TX", "NMLS-419066", 11),
    ("Kevin", "Walsh", "Phoenix, AZ", "NMLS-478310", 3),
]

# city, state, median price, 12m price change %, volatility 1-10, months of inventory, unemployment %
MARKETS = [
    ("Hartford", "CT", 285_000, 4.2, 2, 2.1, 4.1),
    ("Stamford", "CT", 640_000, 2.8, 4, 2.6, 3.8),
    ("Boston", "MA", 820_000, 1.9, 4, 3.2, 3.6),
    ("Brooklyn", "NY", 950_000, -1.2, 6, 4.8, 5.1),
    ("Newark", "NJ", 410_000, 3.1, 4, 3.0, 6.2),
    ("Pittsburgh", "PA", 230_000, 4.8, 2, 2.0, 4.2),
    ("Charlotte", "NC", 405_000, 3.9, 3, 3.1, 3.7),
    ("Miami", "FL", 610_000, -3.8, 8, 6.9, 3.3),
    ("Cape Coral", "FL", 390_000, -8.5, 9, 9.4, 3.6),
    ("Tampa", "FL", 420_000, -2.1, 7, 5.8, 3.4),
    ("Austin", "TX", 520_000, -6.1, 8, 7.2, 3.5),
    ("Dallas", "TX", 410_000, 0.8, 5, 4.4, 4.0),
    ("Phoenix", "AZ", 440_000, -2.4, 7, 5.6, 3.8),
    ("San Francisco", "CA", 1_250_000, -4.5, 8, 3.4, 4.6),
]
# Which loan officers cover which states (officer_id as in OFFICERS, 1-based)
OFFICER_TERRITORY = {"CT": [1, 2], "NY": [2, 3], "NJ": [2, 3], "PA": [1, 3], "MA": [3], "NC": [3, 4],
                     "FL": [4, 6], "TX": [5], "AZ": [6], "CA": [6]}
MARKET_WEIGHTS = [10, 6, 6, 5, 6, 6, 7, 7, 7, 7, 7, 8, 8, 4]

INDUSTRIES = [
    ("Healthcare", 1.2, "Defensive"), ("Government", 0.8, "Defensive"), ("Education", 1.5, "Defensive"),
    ("Finance & Insurance", 2.5, "Moderate"), ("Professional Services", 2.8, "Moderate"),
    ("Technology", 4.5, "Cyclical"), ("Manufacturing", 4.0, "Cyclical"), ("Transportation", 3.8, "Cyclical"),
    ("Retail", 5.0, "Cyclical"), ("Real Estate", 5.5, "Highly cyclical"),
    ("Construction", 6.0, "Highly cyclical"), ("Hospitality", 7.5, "Highly cyclical"),
    ("Retired", 0.0, "Not applicable"),
]
WORKING_INDUSTRIES = [i[0] for i in INDUSTRIES if i[0] != "Retired"]
INDUSTRY_WEIGHTS = [12, 8, 6, 10, 8, 10, 7, 5, 6, 5, 6, 5]

JOBS = {   # industry -> [(employer, title, typical salary)]
    "Healthcare": [("St. Mary's Medical Center", "Registered Nurse", 92_000),
                   ("Valley Health Partners", "Physician Assistant", 128_000),
                   ("CareFirst Clinics", "Medical Technologist", 71_000)],
    "Government": [("State Department of Revenue", "Tax Auditor", 78_000),
                   ("City Public Works", "Civil Engineer", 96_000), ("U.S. Postal Service", "Postmaster", 74_000)],
    "Education": [("Lincoln Unified School District", "High School Teacher", 68_000),
                  ("State University", "Associate Professor", 104_000)],
    "Finance & Insurance": [("Hartford Mutual Insurance", "Actuarial Analyst", 112_000),
                            ("Summit Bank", "Branch Manager", 98_000),
                            ("Keystone Capital", "Portfolio Manager", 185_000)],
    "Professional Services": [("Morrow & Lane LLP", "Associate Attorney", 155_000),
                              ("Brightline Consulting", "Management Consultant", 138_000),
                              ("Delta CPA Group", "Senior Accountant", 88_000)],
    "Technology": [("Nimbus Software", "Senior Software Engineer", 172_000),
                   ("DataForge Analytics", "Data Scientist", 149_000),
                   ("CloudPeak Systems", "IT Support Specialist", 64_000)],
    "Manufacturing": [("Atlas Components", "Plant Supervisor", 86_000),
                      ("Precision Aerospace", "Quality Engineer", 97_000)],
    "Transportation": [("Interstate Freight Lines", "Logistics Coordinator", 62_000),
                       ("Coastal Airlines", "Airline Pilot", 168_000)],
    "Retail": [("MegaMart Stores", "Store Manager", 72_000), ("Urban Outfitters Co.", "Regional Buyer", 84_000)],
    "Real Estate": [("Sunrise Realty", "Real Estate Agent", 95_000),
                    ("Harbor Property Management", "Property Manager", 70_000)],
    "Construction": [("Ironclad Builders", "Project Manager", 108_000), ("Self", "General Contractor", 120_000),
                     ("Ridge Electrical", "Master Electrician", 89_000)],
    "Hospitality": [("Grand Bay Resort", "Hotel Operations Manager", 76_000),
                    ("Self", "Restaurant Owner", 110_000)],
}
SIDE_GIGS = [("RideNow (gig platform)", "Rideshare Driver", "Transportation", "Contract/1099", 14_000),
             ("Self-employed", "Freelance Designer", "Professional Services", "Contract/1099", 22_000),
             ("Self-owned rental unit", "Rental Property Income", "Real Estate", "Self-Employed", 26_000),
             ("Weekend Tutoring Co.", "Tutor", "Education", "W-2 Hourly", 9_000)]

FIRST = ["James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda", "David", "Elizabeth",
         "William", "Barbara", "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah", "Carlos", "Karen",
         "Daniel", "Lisa", "Matthew", "Nancy", "Anthony", "Sandra", "Mark", "Ashley", "Wei", "Aisha", "Raj",
         "Sofia", "Kwame", "Mei", "Diego", "Fatima", "Ivan", "Hannah", "Omar", "Grace", "Luis", "Chloe",
         "Andre", "Olivia", "Tariq", "Emma", "Hiro", "Zoe", "Samuel", "Leah"]
LAST = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez", "Martinez",
        "Hernandez", "Lopez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee",
        "Perez", "Thompson", "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson", "Walker",
        "Young", "Allen", "King", "Wright", "Scott", "Nguyen", "Hill", "Flores", "Green", "Adams", "Nelson",
        "Baker", "Hall", "Rivera", "Campbell", "Mitchell", "Carter", "Roberts", "Patel", "Kim"]
STREETS = ["Maple", "Oak", "Cedar", "Elm", "Pine", "Willow", "Birch", "Lakeview", "Hillcrest", "Sunset",
           "Highland", "Park", "Washington", "Lincoln", "Harbor", "Meadow", "River", "Chestnut", "Spruce", "Ridge"]
SUFFIX = ["St", "Ave", "Rd", "Ln", "Dr", "Ct", "Way", "Blvd"]

PRODUCTS = [  # name, type, term, rate type, base rate, min score, max LTV, max DTI
    ("30-Year Fixed Conventional", "Conventional", 30, "Fixed", 6.625, 620, 97.0, 45.0),
    ("15-Year Fixed Conventional", "Conventional", 15, "Fixed", 5.875, 620, 95.0, 45.0),
    ("7/6 ARM Conventional", "Conventional", 30, "Adjustable", 6.250, 640, 90.0, 45.0),
    ("30-Year Fixed FHA", "FHA", 30, "Fixed", 6.375, 580, 96.5, 50.0),
    ("30-Year Fixed Jumbo", "Jumbo", 30, "Fixed", 6.875, 700, 90.0, 43.0),
]
CONFORMING_LIMIT = 806_500

JUDGEMENT_REJECTIONS = [
    "Large unexplained deposits - source of down payment funds could not be documented",
    "Borrower did not provide the requested tax transcripts within 30 days",
    "Home inspection found foundation damage - collateral not acceptable in current condition",
]

FOLLOW_UPS = [
    "Requested two most recent pay stubs and 2025 W-2 to update income verification.",
    "Ordered appraisal; awaiting report from the appraisal management company.",
    "Borrower asked about a rate lock - quoted 45-day lock, awaiting signed disclosure.",
    "Requested letter of explanation for a credit inquiry in the last 90 days.",
    "Title search ordered; HOA questionnaire sent to the association.",
    "Requested 60 days of bank statements to source the down payment.",
]


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def round_to(x, step):
    return round(x / step) * step


def rand_date(start, end):
    return start + timedelta(days=R.randint(0, (end - start).days))


# =============================================================================== generation

def insert_reference(conn):
    conn.executemany("INSERT INTO loan_officers (first_name, last_name, branch, nmls_id, years_experience) "
                     "VALUES (?,?,?,?,?)", OFFICERS)
    conn.executemany("INSERT INTO market_conditions (city, state, median_home_price, price_change_12m_pct, "
                     "volatility_index, months_of_inventory, local_unemployment_pct, as_of_date) "
                     "VALUES (?,?,?,?,?,?,?,?)", [m + (config.AS_OF_DATE.isoformat(),) for m in MARKETS])
    conn.executemany("INSERT INTO industry_risk VALUES (?,?,?)", INDUSTRIES)
    conn.executemany("INSERT INTO loan_products (product_name, loan_type, term_years, rate_type, base_rate_pct, "
                     "min_credit_score, max_ltv_pct, max_dti_pct) VALUES (?,?,?,?,?,?,?,?)", PRODUCTS)


def pick_product(loan, score, down_pct):
    if loan > CONFORMING_LIMIT:
        return 5
    if score < 640 or down_pct == 3.5:
        return 4
    if down_pct < 10:
        return 1
    return R.choices([1, 2, 3], [60, 20, 20])[0]


def rate_for(product_id, score, ltv, occupancy):
    rate = PRODUCTS[product_id - 1][4]
    rate += 0.0 if score >= 760 else 0.125 if score >= 720 else 0.375 if score >= 680 else 0.75 if score >= 640 else 1.125
    rate += 0.25 if ltv > 80 else 0.0
    rate += 0.5 if occupancy == "Investment" else 0.0
    return round_to(rate + R.uniform(-0.125, 0.125), 0.125)


NAME_CAPACITY = 2000   # 50 x 50 name combinations; beyond this, names may repeat (large test databases)


def generate_applicants(conn, n):
    used_names = set()
    start, end = config.AS_OF_DATE - timedelta(days=270), config.AS_OF_DATE - timedelta(days=2)
    for i in range(1, n + 1):
        # --- customer
        while True:
            first, last = R.choice(FIRST), R.choice(LAST)
            if (first, last) not in used_names or len(used_names) >= NAME_CAPACITY:
                used_names.add((first, last))
                break
        age = clamp(int(R.gauss(41, 11)), 24, 72)
        dob = date(config.AS_OF_DATE.year - age, R.randint(1, 12), R.randint(1, 28))
        marital = R.choices(["Married", "Single", "Divorced", "Widowed"], [55, 32, 11, 2])[0]
        dependents = R.choices([0, 1, 2, 3, 4], [35, 22, 27, 12, 4])[0] if marital != "Single" else R.choice([0, 0, 0, 1])
        first_time = 1 if age < 35 and R.random() < 0.7 else int(R.random() < 0.15)
        conn.execute("INSERT INTO customers VALUES (?,?,?,?,?,?,?,?,?)",
                     (i, first, last, dob.isoformat(), f"{first.lower()}.{last.lower()}{i}@example.com",
                      f"555-{R.randint(200, 989):03d}-{R.randint(0, 9999):04d}", marital, dependents, first_time))

        # --- market and property
        market_id = R.choices(range(1, len(MARKETS) + 1), MARKET_WEIGHTS)[0]
        city, state, median, *_ = MARKETS[market_id - 1]
        ptype = R.choices(["Single Family", "Condo", "Townhouse", "Multi-Family (2-4)"], [62, 18, 13, 7])[0]
        price = round_to(median * R.lognormvariate(0, 0.28) * (0.8 if ptype == "Condo" else 1.0), 500)
        appraisal_draw = R.random()
        if appraisal_draw < 0.06:
            appraised = round_to(price * R.uniform(0.88, 0.94), 500)       # low appraisal
        else:
            appraised = round_to(price * R.uniform(1.0, 1.06), 500)        # most appraise at or above price
        flood = "X"
        if state == "FL":
            flood = R.choices(["X", "AE", "VE"], [55, 38, 7])[0]
        elif city in ("Brooklyn", "Boston", "Newark"):
            flood = R.choices(["X", "AE"], [85, 15])[0]
        hoa = (R.randint(250, 650) if ptype == "Condo" else R.randint(90, 300) if ptype == "Townhouse"
               else R.choice([0, 0, 0, 45, 75]))
        conn.execute("INSERT INTO properties VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (i, f"{R.randint(10, 9899)} {R.choice(STREETS)} {R.choice(SUFFIX)}", market_id,
                      f"{R.randint(10000, 99999)}", ptype, R.randint(1925, 2025),
                      int(R.gauss(1900, 550)) if ptype != "Condo" else int(R.gauss(1150, 250)),
                      price, appraised, flood, hoa))

        # --- employment (primary job + optional side income)
        retired = age >= 62 and R.random() < 0.7
        if retired:
            industry, employer, title, salary = "Retired", "Pension & Social Security", "Retiree", 68_000
            emp_type, years = "Retired", age - 62 + R.uniform(0, 3)
        else:
            industry = R.choices(WORKING_INDUSTRIES, INDUSTRY_WEIGHTS)[0]
            employer, title, salary = R.choice(JOBS[industry])
            if employer == "Self":
                emp_type = "Self-Employed"
                employer = f"{last} {R.choice(['Contracting LLC', 'Enterprises', 'Holdings LLC'])}"
            else:
                emp_type = R.choices(["W-2 Salaried", "W-2 Hourly", "Contract/1099", "Self-Employed"],
                                     [70, 12, 10, 8])[0]
                if emp_type == "Self-Employed":
                    employer = f"{last} {title.split()[-1]} Services"
            years = clamp(R.expovariate(1 / 5.5), 0.2, age - 21)
        # income loosely tied to the home price (price-to-income 1.7x-3.7x) and the job's typical pay
        income = round_to(0.4 * salary * R.lognormvariate(0, 0.2) + 0.6 * price / R.uniform(1.7, 3.7), 500)
        verified = 1 if emp_type in ("W-2 Salaried", "W-2 Hourly", "Retired") else int(R.random() < 0.55)
        conn.execute("INSERT INTO employment (customer_id, employer, job_title, industry, employment_type, "
                     "years_in_role, annual_income, income_verified, is_primary) VALUES (?,?,?,?,?,?,?,?,1)",
                     (i, employer, title, industry, emp_type, round(years, 1), income, verified))
        if R.random() < 0.18:
            g_emp, g_title, g_ind, g_type, g_income = R.choice(SIDE_GIGS)
            conn.execute("INSERT INTO employment (customer_id, employer, job_title, industry, employment_type, "
                         "years_in_role, annual_income, income_verified, is_primary) VALUES (?,?,?,?,?,?,?,?,0)",
                         (i, g_emp, g_title, g_ind, g_type, round(R.uniform(0.5, 6), 1),
                          round_to(g_income * R.uniform(0.6, 1.4), 500), int(R.random() < 0.6)))

        # --- credit (pulled a few days after the application)
        app_date = rand_date(start, end)
        score = int(clamp(R.gauss(712, 62), 545, 835))
        delinq = 0 if score > 740 else R.choices([0, 1, 2, 3, 4], [72, 16, 7, 3, 2] if score > 650 else [30, 28, 22, 12, 8])[0]
        bk = int(score < 660 and R.random() < 0.22)
        bk_years = round(R.uniform(1.5, 6.8), 1) if bk else None
        util = clamp(R.gauss(28 if score > 700 else 55, 15), 2, 98)
        debts = round_to(income / 12 * clamp(R.gauss(0.07, 0.05), 0, 0.25), 25)
        conn.execute("INSERT INTO credit_profiles VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (i, score, R.choice(["Experian", "Equifax", "TransUnion"]),
                      (app_date + timedelta(days=R.randint(0, 3))).isoformat(), delinq, bk, bk_years,
                      round(util, 1), R.randint(2, 18), debts))

        # --- loan terms
        down_pct = R.choices([3, 3.5, 5, 10, 15, 20, 25, 30], [10, 9, 13, 16, 12, 24, 9, 7])[0]
        occupancy = R.choices(["Primary Residence", "Second Home", "Investment"], [84, 6, 10])[0]
        if occupancy != "Primary Residence":
            down_pct = max(down_pct, R.choice([10, 15, 20, 25]))
        product_id = pick_product(price * (1 - down_pct / 100), score, down_pct)
        if product_id == 4:                        # FHA needs at least 3.5% down
            down_pct = max(down_pct, 3.5)
        elif product_id == 5:                      # most jumbo borrowers put 10%+ down
            down_pct = max(down_pct, R.choice([5, 10, 15, 20, 25]))
        down = round_to(price * down_pct / 100, 100)
        loan = price - down
        ltv = loan / min(price, appraised) * 100
        rate = rate_for(product_id, score, ltv, occupancy)

        # --- assets after closing (reserves)
        liquid_months = R.lognormvariate(1.3, 0.9)                  # median ~3.7 months of income
        liquid = round_to(income / 12 * liquid_months, 100)
        retirement = round_to(income * clamp(R.gauss((age - 25) * 0.12, 0.6), 0, 8), 500)
        gift = round_to(down * R.uniform(0.2, 0.6), 500) if first_time and R.random() < 0.3 else 0
        conn.execute("INSERT INTO assets VALUES (?,?,?,?,?)",
                     (i, round_to(liquid * 0.35, 100), round_to(liquid * 0.65, 100), retirement, gift))

        R.random()                                 # placeholder draw keeps the main random stream stable
        conn.execute("INSERT INTO mortgage_applications (application_id, application_number, customer_id, "
                     "property_id, officer_id, product_id, occupancy_type, application_date, loan_amount, "
                     "down_payment, interest_rate_pct, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,'Open')",
                     (i, f"MA-{2026}-{1000 + i}", i, i, R_OFFICER.choice(OFFICER_TERRITORY[state]), product_id, occupancy,
                      app_date.isoformat(), loan, down, rate))


# =============================================================================== decisions and notes

def credit_word(r):
    if r.credit_score >= 740 and r.delinquencies_24m == 0:
        return "Strong"
    if r.credit_score >= 680 and r.delinquencies_24m <= 1:
        return "Adequate"
    if r.credit_score >= 620:
        return "Weak"
    return "Poor"


def stability_word(r):
    if r.verified_income_share < 0.5 or r.prob_job_loss >= 0.08:
        return "Unstable"
    return "Stable" if r.prob_job_loss < 0.03 else "Moderate"


def property_word(r):
    p = r.prob_price_decline
    return "Low" if p < 0.15 else "Moderate" if p < 0.30 else "High" if p < 0.45 else "Very High"


def shift_level(level, steps):
    from analysis import RISK_ORDER
    i = clamp(RISK_ORDER.index(level) + steps, 0, len(RISK_ORDER) - 1)
    return RISK_ORDER[i]


def assessment_note(r, officer_bias):
    """The officer's narrative. Their own estimates are the model's plus personal bias and noise -
    real officers are never perfectly calibrated."""
    p_job = clamp(round(r.prob_job_loss * 100 + officer_bias + R.gauss(0, 1.5)), 0, 60)
    p_price = clamp(round(r.prob_price_decline * 100 + officer_bias * 2 + R.gauss(0, 5)), 1, 85)
    p_loss = clamp(round(r.lgd_pct + officer_bias * 1.5 + R.gauss(0, 4)), 0, 70)
    overall = r.risk_level
    if R.random() < 0.22:
        overall = shift_level(overall, -1 if officer_bias < 0 else 1)
    credit, stability, prop = credit_word(r), stability_word(r), property_word(r)
    verified = "verified" if r.verified_income_share >= 0.999 else (
        "partly verified" if r.verified_income_share >= 0.5 else "NOT verified")
    income_source = f"{r.employment_type}, {verified}"

    credit_line = {
        "Strong": "Clean, well-seasoned credit file; pays as agreed across all tradelines.",
        "Adequate": "Acceptable credit history with only minor blemishes.",
        "Weak": "Thin margin on credit - recent late payments and/or high balances need watching.",
        "Poor": "Significant credit concerns; history suggests elevated repayment risk.",
    }[credit]
    side = (f" Also reports ${r.secondary_income:,.0f}/yr of secondary income." if r.secondary_income else "")
    text = (
        f"CREDIT: Score {r.credit_score} ({r.bureau}), {r.delinquencies_24m} delinquencies in 24 months, "
        f"utilization {r.credit_utilization_pct:.0f}%"
        + (f", bankruptcy {r.years_since_bankruptcy:.1f} yrs ago" if r.bankruptcies_7y else "")
        + f". {credit_line} Credit-worthiness: {credit.upper()}.\n"
        f"INCOME: {r.job_title} at {r.employer} ({r.industry}), {r.employment_type}, {r.years_in_role:.1f} yrs "
        f"in role, ${r.total_income:,.0f}/yr total, {verified}.{side} Industry layoff rate "
        f"{r.annual_layoff_rate_pct:.1f}%/yr, local unemployment {r.local_unemployment_pct:.1f}%. "
        f"I estimate a {p_job}% chance the borrower loses this income in the next 12 months. "
        f"Stability: {stability.upper()}.\n"
        f"PROPERTY: {r.property_type} in {r.city}, {r.state}, price ${r.purchase_price:,.0f}, appraised "
        f"${r.appraised_value:,.0f}, flood zone {r.flood_zone}. Local prices {r.price_change_12m_pct:+.1f}% "
        f"YoY with volatility {r.volatility_index}/10 - I put the chance of a 10%+ price fall within a year "
        f"at {p_price}%. Property risk: {prop.upper()}.\n"
        f"FORECLOSURE EXPOSURE: LTV {r.ltv_pct:.1f}%. If we had to foreclose after a "
        f"{r.stress_price_decline_pct:.0f}% decline, net of ~{config.FORECLOSURE_COST_PCT:.0f}% foreclosure "
        f"costs, I estimate we would lose about {p_loss}% of principal.\n"
        f"AFFORDABILITY: PITI ${r.piti:,.0f}/mo, back-end DTI {r.back_dti_pct:.1f}%, reserves "
        f"{r.reserve_months:.1f} months.\n"
        f"OVERALL: {overall.upper()} risk."
    )
    return dict(credit_worthiness=credit, income_source=income_source, income_stability=stability,
                property_risk=prop, prob_price_decline_pct=p_price, prob_job_loss_pct=p_job,
                est_foreclosure_loss_pct=p_loss, overall_risk=overall, note_text=text)


def decide_and_annotate(conn, n_open):
    import analysis
    df = analysis.load_dataset(conn)
    df = df.sort_values("application_date")
    open_ids = set(df["application_id"].tail(n_open))
    closed = df[~df["application_id"].isin(open_ids)]
    approvable = closed[closed["system_decision"] == "Approve"]
    judgement_ids = set(R.sample(list(approvable["application_id"]), k=len(JUDGEMENT_REJECTIONS)))
    judgement_reasons = iter(JUDGEMENT_REJECTIONS)
    # Each officer's personal lean: negative = more optimistic than the model, positive = more cautious
    officer_bias = {oid: b for oid, b in zip(range(1, len(OFFICERS) + 1), [-2.0, 0.5, 1.5, -3.0, 0.0, -1.0])}

    notes = []
    for r in df.itertuples():
        app_date = date.fromisoformat(r.application_date)
        status, decided, reason = "Open", None, None
        if r.application_id not in open_ids:
            decided = app_date + timedelta(days=R.randint(18, 46))
            if r.application_id in judgement_ids:
                status, reason = "Closed-Rejected", next(judgement_reasons)
            elif r.system_decision == "Reject":
                status = "Closed-Rejected"
                reason = "; ".join(r.hard_fails) if r.hard_fails else analysis.grade_e_reason(r)
            else:
                status = "Closed-Accepted"
        conn.execute("UPDATE mortgage_applications SET status = ?, decision_date = ?, reject_reason = ? "
                     "WHERE application_id = ?",
                     (status, decided.isoformat() if decided else None, reason, r.application_id))

        a = assessment_note(r, officer_bias[r.officer_id])
        notes.append((r.application_id, r.officer_id, (app_date + timedelta(days=R.randint(2, 6))).isoformat(),
                      "Risk Assessment", a))
        if status == "Open" or R.random() < 0.35:
            fu_date = app_date + timedelta(days=R.randint(7, 15))
            if fu_date <= config.AS_OF_DATE:
                notes.append((r.application_id, r.officer_id, fu_date.isoformat(), "Follow-up",
                              {"note_text": R.choice(FOLLOW_UPS)}))
        if decided:
            if status == "Closed-Accepted":
                conds = []
                if r.ltv_pct > 80:
                    conds.append("private mortgage insurance")
                if r.flood_zone in ("AE", "VE"):
                    conds.append("flood insurance policy")
                if r.verified_income_share < 1:
                    conds.append("two years of tax returns for non-W-2 income")
                text = ("APPROVED. " + (f"Conditions: {', '.join(conds)}. " if conds else "No special conditions. ")
                        + f"Risk grade {r.risk_grade}; cleared to close.")
            else:
                text = f"DECLINED. {reason}. Adverse action notice mailed to the applicant."
            notes.append((r.application_id, r.officer_id, decided.isoformat(), "Decision", {"note_text": text}))

    rows = []
    for app_id, officer_id, note_date, note_type, fields in notes:
        rows.append((app_id, officer_id, note_date, note_type, fields.get("credit_worthiness"),
                     fields.get("income_source"), fields.get("income_stability"), fields.get("property_risk"),
                     fields.get("prob_price_decline_pct"), fields.get("prob_job_loss_pct"),
                     fields.get("est_foreclosure_loss_pct"), fields.get("overall_risk"), fields["note_text"]))
    rows.sort(key=lambda x: (x[2], x[0]))
    conn.executemany("INSERT INTO mortgage_notes (application_id, officer_id, note_date, note_type, "
                     "credit_worthiness, income_source, income_stability, property_risk, prob_price_decline_pct, "
                     "prob_job_loss_pct, est_foreclosure_loss_pct, overall_risk, note_text) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)


def build_database(path=None, n=None):
    """Build a database with n applicants (default: the app's 100) at path (default: config.DB_PATH)."""
    global R, R_OFFICER
    R, R_OFFICER = random.Random(config.RANDOM_SEED), random.Random(config.RANDOM_SEED + 1)
    path = path or config.DB_PATH
    n = n or config.NUM_APPLICANTS
    n_open = config.NUM_OPEN if n == config.NUM_APPLICANTS else round(n * config.OPEN_SHARE)
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        path.unlink()
    conn = db.connect(path)
    try:
        db.create_schema(conn)
        insert_reference(conn)
        generate_applicants(conn, n)
        conn.commit()
        decide_and_annotate(conn, n_open)
        conn.commit()
        return db.table_counts(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    counts = build_database()
    print(f"Built {config.DB_PATH}")
    for table, n in counts.items():
        print(f"  {table:<24}{n:>5}")
    with db.session() as c:
        for status, n in c.execute("SELECT status, COUNT(*) FROM mortgage_applications GROUP BY status"):
            print(f"  {status:<24}{n:>5}")
