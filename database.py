import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from calculations import build_full_calculations

DEFAULT_DB = Path(__file__).parent / "aw_portal.db"
SAMPLE_REPORT_DATE = "2026-04-09"
PRD_SAMPLE_NAME = "PRD Story Sample"


def get_db_path() -> Path:
    """Resolve the SQLite path.

    Priority:
      1. ``RAILWAY_DATABASE_PATH`` if set AND its parent is writable (production).
      2. ``DEFAULT_DB`` (project root) — used locally and as a graceful fallback
         when the Railway path is set but unavailable (e.g. running on a dev
         laptop that copied the production .env verbatim).
    """
    env_path = os.environ.get("RAILWAY_DATABASE_PATH")
    if env_path:
        p = Path(env_path)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            return p
        except (OSError, PermissionError):
            # Path is intended for the Railway volume but isn't available
            # locally — fall through to the in-repo default.
            pass
    return DEFAULT_DB


@contextmanager
def get_conn():
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _migrate(conn):
    cols = [
        ("client1_inflow_share", "REAL"),
        ("client2_inflow_share", "REAL"),
        # Active clients are protected from deletion; flip to 'inactive'
        # before removing. New rows default to 'active'.
        ("status", "TEXT NOT NULL DEFAULT 'active'"),
    ]
    existing = {r[1] for r in conn.execute("PRAGMA table_info(clients)").fetchall()}
    for name, typ in cols:
        if name not in existing:
            conn.execute(f"ALTER TABLE clients ADD COLUMN {name} {typ}")


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT NOT NULL,
                client1_name TEXT NOT NULL,
                client1_dob TEXT,
                client1_ssn_last4 TEXT,
                client2_name TEXT,
                client2_dob TEXT,
                client2_ssn_last4 TEXT,
                monthly_inflow REAL NOT NULL DEFAULT 0,
                monthly_outflow REAL NOT NULL DEFAULT 0,
                insurance_deductibles REAL NOT NULL DEFAULT 0,
                private_reserve_target REAL,
                trust_address TEXT,
                client1_inflow_share REAL,
                client2_inflow_share REAL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL,
                owner TEXT NOT NULL,
                category TEXT NOT NULL,
                account_type TEXT NOT NULL,
                label TEXT,
                last_four TEXT,
                interest_rate REAL,
                sort_order INTEGER DEFAULT 0,
                FOREIGN KEY (client_id) REFERENCES clients(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL,
                report_date TEXT NOT NULL,
                balances_json TEXT NOT NULL,
                calculations_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (client_id) REFERENCES clients(id) ON DELETE CASCADE
            );

            -- Singleton row (key='default') holding the team's Canva OAuth tokens.
            CREATE TABLE IF NOT EXISTS canva_tokens (
                key TEXT PRIMARY KEY,
                access_token TEXT NOT NULL,
                refresh_token TEXT,
                token_type TEXT,
                scope TEXT,
                expires_at INTEGER NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        _migrate(conn)
        row = conn.execute(
            "SELECT id FROM clients WHERE display_name = 'Sample Client' LIMIT 1"
        ).fetchone()
        if row:
            n_accts = conn.execute(
                "SELECT COUNT(*) FROM accounts WHERE client_id = ?", (row[0],)
            ).fetchone()[0]
            if n_accts < 18 or os.environ.get("FORCE_RESEED") == "1":
                refresh_sample_client(conn, row[0])
        else:
            seed_sample_client(conn)

        # Secondary sample aligned to explicit PRD example values.
        prd_row = conn.execute(
            "SELECT id FROM clients WHERE display_name = ? LIMIT 1",
            (PRD_SAMPLE_NAME,),
        ).fetchone()
        if prd_row:
            n_accts = conn.execute(
                "SELECT COUNT(*) FROM accounts WHERE client_id = ?",
                (prd_row[0],),
            ).fetchone()[0]
            if n_accts < 5 or os.environ.get("FORCE_RESEED") == "1":
                refresh_prd_sample_client(conn, prd_row[0])
        else:
            seed_prd_sample_client(conn)

        # Extra showcase clients (only inserted if not already present).
        for spec in EXTRA_SAMPLE_CLIENTS:
            existing = conn.execute(
                "SELECT id FROM clients WHERE display_name = ? LIMIT 1",
                (spec["display_name"],),
            ).fetchone()
            if existing:
                continue
            seed_extra_sample_client(conn, spec)


def refresh_sample_client(conn, client_id: int):
    """Replace sample client with full video-accurate profile + last-quarter balances."""
    now = datetime.utcnow().isoformat()
    conn.execute("DELETE FROM reports WHERE client_id = ?", (client_id,))
    conn.execute("DELETE FROM accounts WHERE client_id = ?", (client_id,))
    conn.execute(
        """
        UPDATE clients SET
            display_name='Sample Client',
            client1_name='Pat Sample',
            client1_dob='1978-03-12',
            client1_ssn_last4='4821',
            client2_name='Sam Sample',
            client2_dob='1980-07-24',
            client2_ssn_last4='9156',
            monthly_inflow=15000,
            monthly_outflow=12000,
            insurance_deductibles=5000,
            private_reserve_target=77000,
            trust_address='1420 Peachtree Rd NE, Atlanta, GA 30309',
            client1_inflow_share=8000,
            client2_inflow_share=7000,
            updated_at=?
        WHERE id=?
        """,
        (now, client_id),
    )
    _insert_sample_accounts(conn, client_id)
    _insert_sample_report(conn, client_id)


def seed_sample_client(conn):
    now = datetime.utcnow().isoformat()
    conn.execute(
        """
        INSERT INTO clients (
            display_name, client1_name, client1_dob, client1_ssn_last4,
            client2_name, client2_dob, client2_ssn_last4,
            monthly_inflow, monthly_outflow, insurance_deductibles,
            private_reserve_target, trust_address,
            client1_inflow_share, client2_inflow_share,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Sample Client",
            "Pat Sample",
            "1978-03-12",
            "4821",
            "Sam Sample",
            "1980-07-24",
            "9156",
            15000.0,
            12000.0,
            5000.0,
            77000.0,
            "1420 Peachtree Rd NE, Atlanta, GA 30309",
            8000.0,
            7000.0,
            now,
            now,
        ),
    )
    client_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _insert_sample_accounts(conn, client_id)
    _insert_sample_report(conn, client_id)


def refresh_prd_sample_client(conn, client_id: int):
    """Replace PRD story sample with canonical values from PRD examples."""
    now = datetime.utcnow().isoformat()
    conn.execute("DELETE FROM reports WHERE client_id = ?", (client_id,))
    conn.execute("DELETE FROM accounts WHERE client_id = ?", (client_id,))
    conn.execute(
        """
        UPDATE clients SET
            display_name=?,
            client1_name='Alex Story',
            client1_dob='1985-01-10',
            client1_ssn_last4='1111',
            client2_name='Jamie Story',
            client2_dob='1987-02-20',
            client2_ssn_last4='2222',
            monthly_inflow=15000,
            monthly_outflow=11000,
            insurance_deductibles=3000,
            private_reserve_target=NULL,
            trust_address='123 Story Ln, Atlanta, GA',
            client1_inflow_share=9000,
            client2_inflow_share=6000,
            updated_at=?
        WHERE id=?
        """,
        (PRD_SAMPLE_NAME, now, client_id),
    )
    _insert_prd_sample_accounts(conn, client_id)
    _insert_prd_sample_report(conn, client_id)


def seed_prd_sample_client(conn):
    now = datetime.utcnow().isoformat()
    conn.execute(
        """
        INSERT INTO clients (
            display_name, client1_name, client1_dob, client1_ssn_last4,
            client2_name, client2_dob, client2_ssn_last4,
            monthly_inflow, monthly_outflow, insurance_deductibles,
            private_reserve_target, trust_address,
            client1_inflow_share, client2_inflow_share,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            PRD_SAMPLE_NAME,
            "Alex Story",
            "1985-01-10",
            "1111",
            "Jamie Story",
            "1987-02-20",
            "2222",
            15000.0,
            11000.0,
            3000.0,
            None,
            "123 Story Ln, Atlanta, GA",
            9000.0,
            6000.0,
            now,
            now,
        ),
    )
    client_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _insert_prd_sample_accounts(conn, client_id)
    _insert_prd_sample_report(conn, client_id)


# ---------------------------------------------------------------------------
# Extra showcase sample clients
# ---------------------------------------------------------------------------
# Each entry below is a self-contained spec (profile + accounts + balances)
# that gets seeded on first run. Adding/removing entries here is enough —
# the rest of the seeding pipeline picks them up automatically.

EXTRA_SAMPLE_CLIENTS = [
    {
        "display_name": "Nguyen Wealth Family",
        "client1_name": "Linh Nguyen",
        "client1_dob": "1973-08-15",
        "client1_ssn_last4": "3344",
        "client2_name": "David Nguyen",
        "client2_dob": "1975-04-22",
        "client2_ssn_last4": "5566",
        "monthly_inflow": 22000.0,
        "monthly_outflow": 14000.0,
        "insurance_deductibles": 4000.0,
        "private_reserve_target": None,
        "trust_address": "1234 Vista Way, Beverly Hills, CA 90210",
        "client1_inflow_share": 12000.0,
        "client2_inflow_share": 10000.0,
        "report_date": "2026-04-09",
        "balances": {
            "private_reserve_balance": 110000.0,
            "schwab_brokerage_balance": 425000.0,
            "schwab_cash_balance": 5200.0,
            "trust_value": 1875000.0,
        },
        # (owner, category, account_type, label, last4, rate, balance, cash)
        "accounts": [
            ("client1", "retirement", "Roth IRA", "Roth IRA", "8851", None, 92000.0, 1100.0),
            ("client1", "retirement", "IRA", "IRA", "1102", None, 145000.0, 0.0),
            ("client2", "retirement", "401K", "401K", "3308", None, 312000.0, None),
            ("client2", "retirement", "IRA", "IRA", "4422", None, 88000.0, None),
            ("client2", "retirement", "Roth IRA", "Roth IRA", "2295", None, 41200.0, 540.0),
            ("client1", "non_retirement", "Wells Fargo Checking", "Checking", "1010", None, 8400.0, None),
            ("joint", "non_retirement", "Pinnacle Inflow", "Inflow Acct", "8801", None, 1480.0, None),
            ("joint", "non_retirement", "Pinnacle Outflow", "Outflow Acct", "8802", None, 16400.0, None),
            ("joint", "non_retirement", "Pinnacle Private Reserve", "Reserve", "8803", None, 110000.0, None),
            ("joint", "non_retirement", "Schwab JT TEN", "Brokerage", "5544", None, 425000.0, None),
            ("joint", "trust", "Family Trust", "Trust", "", None, None, None),
            ("joint", "liability", "Primary Mortgage", "Mortgage", "", 3.5, 615000.0, None),
            ("joint", "liability", "Vacation Home Loan", "Vacation Home", "", 4.25, 285000.0, None),
            ("joint", "liability", "Boat Loan", "Boat", "", 7.5, 42000.0, None),
        ],
    },
    {
        "display_name": "Patel Solo Plan",
        "client1_name": "Ravi Patel",
        "client1_dob": "1987-11-03",
        "client1_ssn_last4": "7788",
        "client2_name": None,
        "client2_dob": None,
        "client2_ssn_last4": None,
        "monthly_inflow": 9500.0,
        "monthly_outflow": 5800.0,
        "insurance_deductibles": 2000.0,
        "private_reserve_target": None,
        "trust_address": None,
        "client1_inflow_share": 9500.0,
        "client2_inflow_share": None,
        "report_date": "2026-04-09",
        "balances": {
            "private_reserve_balance": 36500.0,
            "schwab_brokerage_balance": 78000.0,
            "schwab_cash_balance": 920.0,
            "trust_value": 0.0,
        },
        "accounts": [
            ("client1", "retirement", "Roth IRA", "Roth IRA", "1130", None, 28400.0, 220.0),
            ("client1", "retirement", "IRA", "IRA", "1131", None, 51200.0, None),
            ("client1", "retirement", "401K", "401K", "1132", None, 96500.0, None),
            ("client1", "non_retirement", "Wells Checking", "Checking", "1140", None, 5200.0, None),
            ("client1", "non_retirement", "Pinnacle Reserve", "Reserve", "1141", None, 36500.0, None),
            ("client1", "non_retirement", "Schwab Brokerage", "Brokerage", "1142", None, 78000.0, None),
            ("client1", "liability", "Student Loan", "Student", "", 5.2, 24800.0, None),
            ("client1", "liability", "Auto Loan", "Auto", "", 6.5, 18200.0, None),
        ],
    },
    {
        "display_name": "Chen-Williams Trust",
        "client1_name": "Wen Chen",
        "client1_dob": "1978-06-10",
        "client1_ssn_last4": "9911",
        "client2_name": "Marcus Williams",
        "client2_dob": "1980-09-25",
        "client2_ssn_last4": "2233",
        "monthly_inflow": 18000.0,
        "monthly_outflow": 9500.0,
        "insurance_deductibles": 3500.0,
        "private_reserve_target": None,
        "trust_address": "88 Maple Ave, Boston, MA 02116",
        "client1_inflow_share": 11000.0,
        "client2_inflow_share": 7000.0,
        "report_date": "2026-04-09",
        "balances": {
            "private_reserve_balance": 64000.0,
            "schwab_brokerage_balance": 215000.0,
            "schwab_cash_balance": 3100.0,
            "trust_value": 720000.0,
        },
        "accounts": [
            ("client1", "retirement", "401K", "401K", "5501", None, 264000.0, None),
            ("client1", "retirement", "Pension", "Pension", "5502", None, 48500.0, None),
            ("client2", "retirement", "Roth IRA", "Roth IRA", "5503", None, 36800.0, 410.0),
            ("client2", "retirement", "IRA", "IRA", "5504", None, 72500.0, None),
            ("joint", "non_retirement", "Schwab Brokerage", "Brokerage", "5510", None, 215000.0, None),
            ("joint", "non_retirement", "Pinnacle Reserve", "Reserve", "5511", None, 64000.0, None),
            ("joint", "trust", "Family Trust", "Trust", "", None, None, None),
            ("joint", "liability", "Primary Mortgage", "Mortgage", "", 4.25, 412000.0, None),
            ("joint", "liability", "Home Equity Line", "HELOC", "", 9.0, 38500.0, None),
        ],
    },
]


def seed_extra_sample_client(conn, spec: dict):
    """Insert one showcase client (profile + accounts + last-quarter report)."""
    now = datetime.utcnow().isoformat()
    conn.execute(
        """
        INSERT INTO clients (
            display_name, client1_name, client1_dob, client1_ssn_last4,
            client2_name, client2_dob, client2_ssn_last4,
            monthly_inflow, monthly_outflow, insurance_deductibles,
            private_reserve_target, trust_address,
            client1_inflow_share, client2_inflow_share,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            spec["display_name"],
            spec["client1_name"],
            spec.get("client1_dob"),
            spec.get("client1_ssn_last4"),
            spec.get("client2_name"),
            spec.get("client2_dob"),
            spec.get("client2_ssn_last4"),
            float(spec["monthly_inflow"]),
            float(spec["monthly_outflow"]),
            float(spec.get("insurance_deductibles") or 0),
            float(spec["private_reserve_target"]) if spec.get("private_reserve_target") else None,
            spec.get("trust_address"),
            spec.get("client1_inflow_share"),
            spec.get("client2_inflow_share"),
            now,
            now,
        ),
    )
    client_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    for i, acc in enumerate(spec["accounts"]):
        owner, cat, atype, label, last4, rate, _bal, _cash = acc
        conn.execute(
            """
            INSERT INTO accounts (
                client_id, owner, category, account_type, label, last_four, interest_rate, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (client_id, owner, cat, atype, label, last4, rate, i),
        )

    # Pull the just-inserted account ids so balances can be keyed to them.
    db_accounts = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM accounts WHERE client_id = ? ORDER BY sort_order, id",
            (client_id,),
        ).fetchall()
    ]
    balances = dict(spec["balances"])
    for acc, db_acc in zip(spec["accounts"], db_accounts):
        bal = acc[6]
        cash = acc[7]
        if bal is None:
            continue
        field = f"account_{db_acc['id']}"
        balances[field] = bal
        if cash is not None:
            balances[f"{field}_cash"] = cash

    client_row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
    client = row_to_dict(client_row)
    calcs = build_full_calculations(client, db_accounts, balances)
    conn.execute(
        """
        INSERT INTO reports (client_id, report_date, balances_json, calculations_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (client_id, spec["report_date"], json.dumps(balances), json.dumps(calcs), now),
    )


def _insert_sample_accounts(conn, client_id: int):
    """Accounts aligned with tcc_sample_client Green.pdf from the walkthrough video."""
    accounts = [
        ("client1", "retirement", "Roth IRA", "Roth IRA", "8842", None),
        ("client1", "retirement", "IRA", "IRA", "1103", None),
        ("client2", "retirement", "IRA", "IRA", "4521", None),
        ("client2", "retirement", "401K", "401K", "3301", None),
        ("client2", "retirement", "Roth IRA", "Roth IRA", "2290", None),
        ("client1", "non_retirement", "Wells Fargo Main Checking", "Checking", "1001", None),
        ("client1", "non_retirement", "Wells Fargo Savings", "Savings", "2002", None),
        ("joint", "non_retirement", "StoneCastle FICA", "FICA", "3308", None),
        ("joint", "non_retirement", "Schwab JT TEN", "Brokerage", "5544", None),
        ("client2", "non_retirement", "Pinnacle Inflow", "Inflow Acct", "8801", None),
        ("client2", "non_retirement", "Pinnacle Outflow", "Outflow Acct", "8802", None),
        ("client2", "non_retirement", "Pinnacle Private Reserve", "Reserve", "8803", None),
        ("joint", "trust", "Family Trust", "Trust", "", None),
        ("joint", "liability", "Primary Mortgage", "P Mortg", "", 3.25),
        ("joint", "liability", "Secondary Mortgage", "S Mortg", "", 4.1),
        ("joint", "liability", "Mercedes Auto Loan", "Mercedes", "", 5.9),
        ("joint", "liability", "GMC Sierra Loan", "GMC Sierra", "", 6.2),
        ("joint", "liability", "Escalade Loan", "Escalade", "", 5.5),
        ("joint", "liability", "PNC Line of Credit", "PNC", "", 8.0),
        ("joint", "liability", "Health Plan Balance", "Health", "", 0.0),
    ]
    for i, (owner, cat, atype, label, last4, rate) in enumerate(accounts):
        conn.execute(
            """
            INSERT INTO accounts (
                client_id, owner, category, account_type, label, last_four, interest_rate, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (client_id, owner, cat, atype, label, last4, rate, i),
        )


def _insert_prd_sample_accounts(conn, client_id: int):
    """Compact PRD story sample with explicit example totals."""
    accounts = [
        ("client1", "retirement", "IRA", "IRA", "1111", None),
        ("client2", "retirement", "Roth IRA", "Roth IRA", "2222", None),
        ("joint", "non_retirement", "Brokerage", "Brokerage", "3333", None),
        ("joint", "trust", "Family Trust", "Trust", "", None),
        ("joint", "liability", "Primary Mortgage", "Mortgage", "", 4.0),
    ]
    for i, (owner, cat, atype, label, last4, rate) in enumerate(accounts):
        conn.execute(
            """
            INSERT INTO accounts (
                client_id, owner, category, account_type, label, last_four, interest_rate, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (client_id, owner, cat, atype, label, last4, rate, i),
        )


def _insert_sample_report(conn, client_id: int):
    client_row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
    client = row_to_dict(client_row)
    accounts = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM accounts WHERE client_id = ? ORDER BY sort_order, id",
            (client_id,),
        ).fetchall()
    ]

    balances = {
        "private_reserve_balance": 86768.0,
        "schwab_brokerage_balance": 125420.0,
        "schwab_cash_balance": 1738.0,
        "trust_value": 0.0,
    }

    # (owner, category, label) -> balance, optional cash
    sample_amounts = {
        ("client1", "retirement", "Roth IRA"): (11162.47, 316.0),
        ("client1", "retirement", "IRA"): (0.0, 0.0),
        ("client2", "retirement", "IRA"): (37232.48, 914.0),
        ("client2", "retirement", "401K"): (70042.0, None),
        ("client2", "retirement", "Roth IRA"): (18885.92, 508.0),
        ("client1", "non_retirement", "Checking"): (448.26, None),
        ("client1", "non_retirement", "Savings"): (44024.0, None),
        ("joint", "non_retirement", "FICA"): (44067.78, None),
        ("joint", "non_retirement", "Brokerage"): (0.0, None),
        ("client2", "non_retirement", "Inflow Acct"): (890.0, None),
        ("client2", "non_retirement", "Outflow Acct"): (12980.0, None),
        ("client2", "non_retirement", "Reserve"): (86768.0, None),
        ("joint", "liability", "P Mortg"): (224218.24, None),
        ("joint", "liability", "S Mortg"): (107587.31, None),
        ("joint", "liability", "Mercedes"): (11132.0, None),
        ("joint", "liability", "GMC Sierra"): (25992.0, None),
        ("joint", "liability", "Escalade"): (31627.52, None),
        ("joint", "liability", "PNC"): (14026.0, None),
        ("joint", "liability", "Health"): (1447.0, None),
    }

    for acc in accounts:
        if acc["category"] == "trust":
            balances["trust_value"] = 0.0
            continue
        key = (acc["owner"], acc["category"], acc["label"])
        amounts = sample_amounts.get(key)
        if amounts is None:
            continue
        bal, cash = amounts
        field = f"account_{acc['id']}"
        balances[field] = bal
        if cash is not None:
            balances[f"{field}_cash"] = cash

    calcs = build_full_calculations(client, accounts, balances)
    now = datetime.utcnow().isoformat()
    conn.execute(
        """
        INSERT INTO reports (client_id, report_date, balances_json, calculations_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (client_id, SAMPLE_REPORT_DATE, json.dumps(balances), json.dumps(calcs), now),
    )


def _insert_prd_sample_report(conn, client_id: int):
    client_row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
    client = row_to_dict(client_row)
    accounts = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM accounts WHERE client_id = ? ORDER BY sort_order, id",
            (client_id,),
        ).fetchall()
    ]

    # Values from PRD examples:
    # Inflow 15k, Outflow 11k; Retirement 26k (11k + 15k);
    # Non-retirement 50k; Trust 450k; Liabilities 200k.
    balances = {
        "private_reserve_balance": 40000.0,
        "schwab_brokerage_balance": 50000.0,
        "schwab_cash_balance": 2000.0,
        "trust_value": 450000.0,
    }
    sample_amounts = {
        ("client1", "retirement", "IRA"): (11000.0, None),
        ("client2", "retirement", "Roth IRA"): (15000.0, None),
        ("joint", "non_retirement", "Brokerage"): (50000.0, None),
        ("joint", "liability", "Mortgage"): (200000.0, None),
    }

    for acc in accounts:
        if acc["category"] == "trust":
            continue
        amounts = sample_amounts.get((acc["owner"], acc["category"], acc["label"]))
        if not amounts:
            continue
        bal, cash = amounts
        field = f"account_{acc['id']}"
        balances[field] = bal
        if cash is not None:
            balances[f"{field}_cash"] = cash

    calcs = build_full_calculations(client, accounts, balances)
    now = datetime.utcnow().isoformat()
    conn.execute(
        """
        INSERT INTO reports (client_id, report_date, balances_json, calculations_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (client_id, SAMPLE_REPORT_DATE, json.dumps(balances), json.dumps(calcs), now),
    )


def row_to_dict(row):
    return dict(row) if row else None


def list_clients():
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT c.*,
                   (SELECT MAX(report_date) FROM reports r WHERE r.client_id = c.id) AS last_report_date
            FROM clients c
            ORDER BY c.display_name
            """
        ).fetchall()
        return [row_to_dict(r) for r in rows]


def get_client(client_id: int):
    with get_conn() as conn:
        client = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        if not client:
            return None
        accounts = conn.execute(
            "SELECT * FROM accounts WHERE client_id = ? ORDER BY sort_order, id",
            (client_id,),
        ).fetchall()
        last_report = conn.execute(
            "SELECT * FROM reports WHERE client_id = ? ORDER BY report_date DESC, id DESC LIMIT 1",
            (client_id,),
        ).fetchone()
        return {
            "client": row_to_dict(client),
            "accounts": [row_to_dict(a) for a in accounts],
            "last_report": row_to_dict(last_report) if last_report else None,
        }


def save_client(data: dict, client_id: int | None = None) -> int:
    now = datetime.utcnow().isoformat()
    with get_conn() as conn:
        shares = (
            float(data["client1_inflow_share"]) if data.get("client1_inflow_share") else None,
            float(data["client2_inflow_share"]) if data.get("client2_inflow_share") else None,
        )
        if client_id:
            conn.execute(
                """
                UPDATE clients SET
                    display_name=?, client1_name=?, client1_dob=?, client1_ssn_last4=?,
                    client2_name=?, client2_dob=?, client2_ssn_last4=?,
                    monthly_inflow=?, monthly_outflow=?, insurance_deductibles=?,
                    private_reserve_target=?, trust_address=?,
                    client1_inflow_share=?, client2_inflow_share=?,
                    updated_at=?
                WHERE id=?
                """,
                (
                    data["display_name"],
                    data["client1_name"],
                    data.get("client1_dob") or None,
                    data.get("client1_ssn_last4") or None,
                    data.get("client2_name") or None,
                    data.get("client2_dob") or None,
                    data.get("client2_ssn_last4") or None,
                    float(data["monthly_inflow"]),
                    float(data["monthly_outflow"]),
                    float(data.get("insurance_deductibles") or 0),
                    float(data["private_reserve_target"]) if data.get("private_reserve_target") else None,
                    data.get("trust_address") or None,
                    shares[0],
                    shares[1],
                    now,
                    client_id,
                ),
            )
            conn.execute("DELETE FROM accounts WHERE client_id = ?", (client_id,))
        else:
            cur = conn.execute(
                """
                INSERT INTO clients (
                    display_name, client1_name, client1_dob, client1_ssn_last4,
                    client2_name, client2_dob, client2_ssn_last4,
                    monthly_inflow, monthly_outflow, insurance_deductibles,
                    private_reserve_target, trust_address,
                    client1_inflow_share, client2_inflow_share,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["display_name"],
                    data["client1_name"],
                    data.get("client1_dob") or None,
                    data.get("client1_ssn_last4") or None,
                    data.get("client2_name") or None,
                    data.get("client2_dob") or None,
                    data.get("client2_ssn_last4") or None,
                    float(data["monthly_inflow"]),
                    float(data["monthly_outflow"]),
                    float(data.get("insurance_deductibles") or 0),
                    float(data["private_reserve_target"]) if data.get("private_reserve_target") else None,
                    data.get("trust_address") or None,
                    shares[0],
                    shares[1],
                    now,
                    now,
                ),
            )
            client_id = cur.lastrowid

        for i, acc in enumerate(data.get("accounts", [])):
            conn.execute(
                """
                INSERT INTO accounts (client_id, owner, category, account_type, label, last_four, interest_rate, sort_order)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    client_id,
                    acc["owner"],
                    acc["category"],
                    acc["account_type"],
                    acc.get("label") or acc["account_type"],
                    acc.get("last_four") or "",
                    float(acc["interest_rate"]) if acc.get("interest_rate") else None,
                    i,
                ),
            )
        return client_id


def save_report(client_id: int, report_date: str, balances: dict, calculations: dict) -> int:
    now = datetime.utcnow().isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO reports (client_id, report_date, balances_json, calculations_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                client_id,
                report_date,
                json.dumps(balances),
                json.dumps(calculations),
                now,
            ),
        )
        return cur.lastrowid


def set_client_status(client_id: int, status: str) -> None:
    """Update a client's status. Allowed values: 'active', 'inactive'."""
    if status not in ("active", "inactive"):
        raise ValueError(f"Invalid status: {status!r}")
    now = datetime.utcnow().isoformat()
    with get_conn() as conn:
        conn.execute(
            "UPDATE clients SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, client_id),
        )


class ClientActiveError(RuntimeError):
    """Raised when attempting to delete a client that is still active."""


def delete_client(client_id: int) -> None:
    """Delete a client (and cascading accounts/reports). The client must be
    'inactive' first; active clients are protected from accidental deletion."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status FROM clients WHERE id = ?", (client_id,)
        ).fetchone()
        if not row:
            raise ClientActiveError("Client not found")
        if row[0] != "inactive":
            raise ClientActiveError(
                "Active clients cannot be deleted. Mark the client as Inactive first."
            )
        # Foreign keys are not enforced by default in SQLite; remove children
        # explicitly so the constraint behaves correctly across deployments.
        conn.execute("DELETE FROM reports  WHERE client_id = ?", (client_id,))
        conn.execute("DELETE FROM accounts WHERE client_id = ?", (client_id,))
        conn.execute("DELETE FROM clients  WHERE id = ?", (client_id,))


def list_reports_for_client(client_id: int, limit: int = 8):
    """Return a recent reports list for a client (id, date, totals)."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, report_date, calculations_json, created_at
            FROM reports
            WHERE client_id = ?
            ORDER BY report_date DESC, id DESC
            LIMIT ?
            """,
            (client_id, limit),
        ).fetchall()
    out = []
    for r in rows:
        d = row_to_dict(r)
        try:
            calcs = json.loads(d.get("calculations_json") or "{}")
        except Exception:
            calcs = {}
        tcc = calcs.get("tcc", {})
        sacs = calcs.get("sacs", {})
        out.append({
            "id": d["id"],
            "report_date": d["report_date"],
            "grand_total": tcc.get("grand_total", 0),
            "monthly_excess": sacs.get("excess", 0),
            "created_at": d.get("created_at"),
        })
    return out


def get_report(report_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if not row:
            return None
        d = row_to_dict(row)
        d["balances"] = json.loads(d["balances_json"])
        d["calculations"] = json.loads(d["calculations_json"])
        return d


def get_canva_token() -> dict | None:
    """Return stored Canva OAuth token (singleton), or None if none stored.

    Tolerates the schema not yet existing so callers can probe the
    connection state before ``init_db()`` has run.
    """
    try:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM canva_tokens WHERE key = 'default'"
            ).fetchone()
    except sqlite3.OperationalError:
        return None
    return row_to_dict(row) if row else None


def save_canva_token(token: dict) -> None:
    """Upsert the Canva OAuth token. ``token`` must include ``access_token``
    and ``expires_at`` (epoch seconds)."""
    now = datetime.utcnow().isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO canva_tokens (key, access_token, refresh_token, token_type, scope, expires_at, updated_at)
            VALUES ('default', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                access_token = excluded.access_token,
                refresh_token = COALESCE(excluded.refresh_token, canva_tokens.refresh_token),
                token_type = excluded.token_type,
                scope = excluded.scope,
                expires_at = excluded.expires_at,
                updated_at = excluded.updated_at
            """,
            (
                token["access_token"],
                token.get("refresh_token"),
                token.get("token_type"),
                token.get("scope"),
                int(token["expires_at"]),
                now,
            ),
        )


def clear_canva_token() -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM canva_tokens WHERE key = 'default'")


def age_from_dob(dob_str: str | None) -> int | None:
    if not dob_str:
        return None
    try:
        born = date.fromisoformat(dob_str[:10])
        today = date.today()
        return today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    except ValueError:
        return None
