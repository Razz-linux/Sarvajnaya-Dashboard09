"""
Sarvajnaya CRM - Database Layer
--------------------------------
All SQLite access lives here so the UI code in sarvajnaya_dashboard.py stays
free of raw SQL. Every query is parameterized. Schema creation/migration is
additive-only (CREATE TABLE IF NOT EXISTS + ALTER TABLE ADD COLUMN) so an
existing sarvajnaya.db with real data is never dropped or overwritten.
"""

import sqlite3
import shutil
from datetime import datetime, date

DB_FILE = "sarvajnaya.db"


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------

def get_conn():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------------------
# Schema definitions (target state). Migration adds any missing column.
# ---------------------------------------------------------------------------

LEADS_COLUMNS = {
    "name": "TEXT NOT NULL DEFAULT ''",
    "mobile": "TEXT",
    "email": "TEXT",
    "company": "TEXT",
    "source": "TEXT",
    "assigned_to": "TEXT",
    "status": "TEXT DEFAULT 'New'",
    "date_added": "TEXT",
    "next_followup_date": "TEXT",
    "remarks": "TEXT",
    "converted_to_prospect": "INTEGER DEFAULT 0",
    "prospect_id": "INTEGER",
}

PROSPECTS_COLUMNS = {
    "lead_id": "INTEGER",
    "name": "TEXT NOT NULL DEFAULT ''",
    "phone": "TEXT",
    "email": "TEXT",
    "source": "TEXT",
    "qualification_status": "TEXT DEFAULT 'New'",
    "followup_date": "TEXT",
    "notes": "TEXT",
    "remarks": "TEXT",
    "status": "TEXT DEFAULT 'New'",
    "date_added": "TEXT",
    "converted_to_client": "INTEGER DEFAULT 0",
    "client_id": "INTEGER",
}

CLIENTS_COLUMNS = {
    "prospect_id": "INTEGER",
    "name": "TEXT NOT NULL DEFAULT ''",
    "phone": "TEXT",
    "email": "TEXT",
    "company": "TEXT",
    "gmb_profile": "TEXT",
    "website": "TEXT",
    "domain": "TEXT",
    "hosting": "TEXT",
    "social_profiles": "TEXT",
    "service_start_date": "TEXT",
    "service_end_date": "TEXT",
    "payment_status": "TEXT DEFAULT 'Not Paid'",
    "total_payment": "REAL DEFAULT 0",
    "remaining_payment": "REAL DEFAULT 0",
    "payment_reminder_date": "TEXT",
    "domain_renewal_date": "TEXT",
    "hosting_renewal_date": "TEXT",
    "remarks": "TEXT",
    "date_added": "TEXT",
    # legacy columns kept for backward compatibility with the original file
    "potential": "INTEGER DEFAULT 0",
    "reminder_date": "TEXT",
}

REMINDERS_COLUMNS = {
    "client_id": "INTEGER",
    "reminder_type": "TEXT DEFAULT 'Custom Reminder'",
    "title": "TEXT",
    "reminder_date": "TEXT",
    "notes": "TEXT",
    "completed": "INTEGER DEFAULT 0",
    "date_added": "TEXT",
}

# -- Authentication tables (additive only - does not touch any CRM data) ---

USERS_COLUMNS = {
    # NOTE: uniqueness on 'username' is NOT declared here - SQLite's
    # ALTER TABLE ADD COLUMN does not support UNIQUE constraints, so it is
    # enforced separately via a UNIQUE INDEX created in init_db().
    "username": "TEXT NOT NULL DEFAULT ''",
    "password_hash": "TEXT NOT NULL DEFAULT ''",
    "full_name": "TEXT",
    "role": "TEXT DEFAULT 'Employee'",   # 'Admin' or 'Employee'
    "is_active": "INTEGER DEFAULT 1",
    "date_added": "TEXT",
    "last_login": "TEXT",
}

USER_SESSIONS_COLUMNS = {
    # Same note as above - 'token' uniqueness is enforced via a UNIQUE INDEX.
    "token": "TEXT NOT NULL DEFAULT ''",
    "user_id": "INTEGER NOT NULL DEFAULT 0",
    "created_at": "TEXT",
    "expires_at": "TEXT NOT NULL DEFAULT ''",
}


def _existing_columns(cur, table):
    cur.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in cur.fetchall()}


def _ensure_table(cur, table, columns: dict):
    """Create table with an id primary key if missing, then add any columns
    that don't exist yet. Never drops or rewrites existing data."""
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {table} (
            id INTEGER PRIMARY KEY AUTOINCREMENT
        )
    """)
    existing = _existing_columns(cur, table)
    for col, col_def in columns.items():
        if col not in existing:
            try:
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
            except sqlite3.OperationalError:
                # Column may already exist under a race condition - ignore.
                pass


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    _ensure_table(cur, "leads", LEADS_COLUMNS)
    _ensure_table(cur, "prospects", PROSPECTS_COLUMNS)
    _ensure_table(cur, "clients", CLIENTS_COLUMNS)
    _ensure_table(cur, "reminders", REMINDERS_COLUMNS)
    _ensure_table(cur, "users", USERS_COLUMNS)
    _ensure_table(cur, "user_sessions", USER_SESSIONS_COLUMNS)

    # Uniqueness for username / session token is enforced here via indexes
    # rather than inline column constraints (see note on USERS_COLUMNS).
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username)")
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_user_sessions_token ON user_sessions(token)")

    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _today_iso():
    return date.today().isoformat()


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def backup_database(dest_path: str):
    """Copy the SQLite file to dest_path. Safe to call while the app is
    running because SQLite files can be copied at the OS level between
    writes (Streamlit is single-writer for this app)."""
    shutil.copyfile(DB_FILE, dest_path)
    return dest_path


# ---------------------------------------------------------------------------
# LEADS
# ---------------------------------------------------------------------------

LEAD_STATUSES = ["New", "Contacted", "Qualified", "Follow-up", "Converted", "Lost"]
LEAD_SOURCES = ["Facebook", "Instagram", "Google", "Website", "Referral", "WhatsApp", "LinkedIn", "Other"]


def add_lead(data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO leads (name, mobile, email, company, source, assigned_to,
                            status, date_added, next_followup_date, remarks)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get("name"), data.get("mobile"), data.get("email"), data.get("company"),
        data.get("source"), data.get("assigned_to"), data.get("status", "New"),
        data.get("date_added") or _today_iso(), data.get("next_followup_date"),
        data.get("remarks"),
    ))
    conn.commit()
    lead_id = cur.lastrowid
    conn.close()
    return lead_id


def update_lead(lead_id: int, data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE leads SET name=?, mobile=?, email=?, company=?, source=?, assigned_to=?,
                          status=?, next_followup_date=?, remarks=?
        WHERE id=?
    """, (
        data.get("name"), data.get("mobile"), data.get("email"), data.get("company"),
        data.get("source"), data.get("assigned_to"), data.get("status"),
        data.get("next_followup_date"), data.get("remarks"), lead_id,
    ))
    conn.commit()
    conn.close()


def delete_lead(lead_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM leads WHERE id=?", (lead_id,))
    conn.commit()
    conn.close()


def get_leads_df():
    import pandas as pd
    conn = get_conn()
    df = pd.read_sql_query("SELECT * FROM leads ORDER BY id DESC", conn)
    conn.close()
    return df


def get_lead(lead_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM leads WHERE id=?", (lead_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def convert_lead_to_prospect(lead_id: int):
    """Copy a lead's info into prospects, mark the lead as converted, and
    link the two records. Returns the new prospect id, or the existing one
    if this lead was already converted (avoids duplicate records)."""
    lead = get_lead(lead_id)
    if lead is None:
        return None
    if lead.get("converted_to_prospect") and lead.get("prospect_id"):
        return lead["prospect_id"]

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO prospects (lead_id, name, phone, email, source, qualification_status,
                                followup_date, notes, remarks, status, date_added)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        lead_id, lead.get("name"), lead.get("mobile"), lead.get("email"), lead.get("source"),
        "New", lead.get("next_followup_date"), "", lead.get("remarks"), "New", _today_iso(),
    ))
    prospect_id = cur.lastrowid
    cur.execute(
        "UPDATE leads SET converted_to_prospect=1, prospect_id=?, status='Converted' WHERE id=?",
        (prospect_id, lead_id),
    )
    conn.commit()
    conn.close()
    return prospect_id


# ---------------------------------------------------------------------------
# PROSPECTS
# ---------------------------------------------------------------------------

PROSPECT_STATUSES = ["New", "Follow-up", "Contacted", "Qualified", "Converted", "Lost"]


def add_prospect(data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO prospects (lead_id, name, phone, email, source, qualification_status,
                                followup_date, notes, remarks, status, date_added)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get("lead_id"), data.get("name"), data.get("phone"), data.get("email"),
        data.get("source"), data.get("qualification_status", "New"),
        data.get("followup_date"), data.get("notes"), data.get("remarks"),
        data.get("status", "New"), data.get("date_added") or _today_iso(),
    ))
    conn.commit()
    pid = cur.lastrowid
    conn.close()
    return pid


def update_prospect(prospect_id: int, data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE prospects SET name=?, phone=?, email=?, source=?, qualification_status=?,
                              followup_date=?, notes=?, remarks=?, status=?
        WHERE id=?
    """, (
        data.get("name"), data.get("phone"), data.get("email"), data.get("source"),
        data.get("qualification_status"), data.get("followup_date"), data.get("notes"),
        data.get("remarks"), data.get("status"), prospect_id,
    ))
    conn.commit()
    conn.close()


def delete_prospect(prospect_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM prospects WHERE id=?", (prospect_id,))
    conn.commit()
    conn.close()


def get_prospects_df():
    import pandas as pd
    conn = get_conn()
    df = pd.read_sql_query("SELECT * FROM prospects ORDER BY id DESC", conn)
    conn.close()
    return df


def get_prospect(prospect_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM prospects WHERE id=?", (prospect_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def convert_prospect_to_client(prospect_id: int):
    """Copy a prospect's basic info into clients, mark it converted, and
    link the two records. Idempotent - re-clicking won't duplicate."""
    prospect = get_prospect(prospect_id)
    if prospect is None:
        return None
    if prospect.get("converted_to_client") and prospect.get("client_id"):
        return prospect["client_id"]

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO clients (prospect_id, name, phone, email, remarks, payment_status,
                              total_payment, remaining_payment, date_added)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        prospect_id, prospect.get("name"), prospect.get("phone"), prospect.get("email"),
        prospect.get("remarks"), "Not Paid", 0, 0, _today_iso(),
    ))
    client_id = cur.lastrowid
    cur.execute(
        "UPDATE prospects SET converted_to_client=1, client_id=?, status='Converted' WHERE id=?",
        (client_id, prospect_id),
    )
    conn.commit()
    conn.close()
    return client_id


# ---------------------------------------------------------------------------
# CLIENTS
# ---------------------------------------------------------------------------

PAYMENT_STATUSES = ["Not Paid", "Partial", "Paid"]


def add_client(data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO clients (name, phone, email, company, gmb_profile, website, domain,
                              hosting, social_profiles, service_start_date, service_end_date,
                              payment_status, total_payment, remaining_payment,
                              payment_reminder_date, domain_renewal_date, hosting_renewal_date,
                              remarks, date_added)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get("name"), data.get("phone"), data.get("email"), data.get("company"),
        data.get("gmb_profile"), data.get("website"), data.get("domain"), data.get("hosting"),
        data.get("social_profiles"), data.get("service_start_date"), data.get("service_end_date"),
        data.get("payment_status", "Not Paid"), float(data.get("total_payment") or 0),
        float(data.get("remaining_payment") or 0), data.get("payment_reminder_date"),
        data.get("domain_renewal_date"), data.get("hosting_renewal_date"),
        data.get("remarks"), data.get("date_added") or _today_iso(),
    ))
    conn.commit()
    cid = cur.lastrowid
    conn.close()
    return cid


def update_client(client_id: int, data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE clients SET name=?, phone=?, email=?, company=?, gmb_profile=?, website=?,
                            domain=?, hosting=?, social_profiles=?, service_start_date=?,
                            service_end_date=?, payment_status=?, total_payment=?,
                            remaining_payment=?, payment_reminder_date=?, domain_renewal_date=?,
                            hosting_renewal_date=?, remarks=?
        WHERE id=?
    """, (
        data.get("name"), data.get("phone"), data.get("email"), data.get("company"),
        data.get("gmb_profile"), data.get("website"), data.get("domain"), data.get("hosting"),
        data.get("social_profiles"), data.get("service_start_date"), data.get("service_end_date"),
        data.get("payment_status"), float(data.get("total_payment") or 0),
        float(data.get("remaining_payment") or 0), data.get("payment_reminder_date"),
        data.get("domain_renewal_date"), data.get("hosting_renewal_date"),
        data.get("remarks"), client_id,
    ))
    conn.commit()
    conn.close()


def delete_client(client_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM clients WHERE id=?", (client_id,))
    conn.commit()
    conn.close()


def get_clients_df():
    import pandas as pd
    conn = get_conn()
    df = pd.read_sql_query("SELECT * FROM clients ORDER BY id DESC", conn)
    conn.close()
    return df


def get_client(client_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM clients WHERE id=?", (client_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# REMINDERS (standalone reminders; renewal/payment dates also live on clients)
# ---------------------------------------------------------------------------

REMINDER_TYPES = ["Payment Reminder", "Domain Renewal", "Hosting Renewal",
                   "Service Renewal", "GMB Reminder", "Custom Reminder"]


def add_reminder(data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO reminders (client_id, reminder_type, title, reminder_date, notes,
                                completed, date_added)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get("client_id"), data.get("reminder_type", "Custom Reminder"), data.get("title"),
        data.get("reminder_date"), data.get("notes"), 0, _today_iso(),
    ))
    conn.commit()
    rid = cur.lastrowid
    conn.close()
    return rid


def update_reminder(reminder_id: int, data: dict):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE reminders SET reminder_type=?, title=?, reminder_date=?, notes=?, completed=?
        WHERE id=?
    """, (
        data.get("reminder_type"), data.get("title"), data.get("reminder_date"),
        data.get("notes"), int(data.get("completed", 0)), reminder_id,
    ))
    conn.commit()
    conn.close()


def mark_reminder_completed(reminder_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE reminders SET completed=1 WHERE id=?", (reminder_id,))
    conn.commit()
    conn.close()


def delete_reminder(reminder_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM reminders WHERE id=?", (reminder_id,))
    conn.commit()
    conn.close()


def get_reminders_df():
    import pandas as pd
    conn = get_conn()
    df = pd.read_sql_query("""
        SELECT r.*, c.name AS client_name
        FROM reminders r
        LEFT JOIN clients c ON r.client_id = c.id
        ORDER BY r.reminder_date ASC
    """, conn)
    conn.close()
    return df


# ---------------------------------------------------------------------------
# Follow-up helpers (leads + prospects, both carry a follow-up date column)
# ---------------------------------------------------------------------------

def update_lead_followup(lead_id: int, followup_date: str, remarks: str = None):
    conn = get_conn()
    cur = conn.cursor()
    if remarks is not None:
        cur.execute("UPDATE leads SET next_followup_date=?, remarks=? WHERE id=?",
                    (followup_date, remarks, lead_id))
    else:
        cur.execute("UPDATE leads SET next_followup_date=? WHERE id=?", (followup_date, lead_id))
    conn.commit()
    conn.close()


def update_prospect_followup(prospect_id: int, followup_date: str, notes: str = None):
    conn = get_conn()
    cur = conn.cursor()
    if notes is not None:
        cur.execute("UPDATE prospects SET followup_date=?, notes=? WHERE id=?",
                    (followup_date, notes, prospect_id))
    else:
        cur.execute("UPDATE prospects SET followup_date=? WHERE id=?", (followup_date, prospect_id))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# USERS (authentication)
# ---------------------------------------------------------------------------

USER_ROLES = ["Admin", "Employee"]


def count_users() -> int:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    n = cur.fetchone()[0]
    conn.close()
    return n


def create_user(username: str, password_hash: str, full_name: str, role: str = "Employee"):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (username, password_hash, full_name, role, is_active, date_added) "
        "VALUES (?, ?, ?, ?, 1, ?)",
        (username, password_hash, full_name, role, _now_iso()),
    )
    conn.commit()
    conn.close()


def get_user_by_username(username: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_id(user_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def get_users_df():
    import pandas as pd
    conn = get_conn()
    df = pd.read_sql_query(
        "SELECT id, username, full_name, role, is_active, date_added, last_login "
        "FROM users ORDER BY id",
        conn,
    )
    conn.close()
    return df


def update_last_login(user_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET last_login=? WHERE id=?", (_now_iso(), user_id))
    conn.commit()
    conn.close()


def update_user_password(user_id: int, password_hash: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id))
    conn.commit()
    conn.close()


def set_user_active(user_id: int, is_active: bool):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET is_active=? WHERE id=?", (1 if is_active else 0, user_id))
    conn.commit()
    conn.close()


def update_user_role(user_id: int, role: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
    conn.commit()
    conn.close()


def count_active_admins() -> int:
    """Used to stop the last remaining Admin from being demoted/disabled,
    which would otherwise lock everyone out of User Management."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users WHERE role='Admin' AND is_active=1")
    n = cur.fetchone()[0]
    conn.close()
    return n


# ---------------------------------------------------------------------------
# SESSIONS (for "Remember me" + surviving a browser refresh)
# ---------------------------------------------------------------------------

def create_session(token: str, user_id: int, expires_at: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO user_sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, _now_iso(), expires_at),
    )
    conn.commit()
    conn.close()


def get_valid_session(token: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM user_sessions WHERE token = ? AND expires_at > ?",
        (token, datetime.utcnow().isoformat()),
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def delete_session(token: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
    conn.commit()
    conn.close()


def delete_expired_sessions():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (datetime.utcnow().isoformat(),))
    conn.commit()
    conn.close()
