# Sarvajnaya CRM Dashboard

A modern, CRM-style Streamlit dashboard for managing the **Lead → Prospect →
Client** pipeline for the Sarvajnaya business — including follow-ups,
renewal/payment reminders, reporting, and a secure login system.

## Project Files

```
sarvajnaya/
├── sarvajnaya_dashboard.py   # Main Streamlit app (auth gate + UI + navigation)
├── auth.py                   # Password hashing, session/login/logout logic
├── login.py                  # Glassmorphism login page UI
├── db.py                     # SQLite database layer (schema, migrations, CRUD)
├── utils.py                  # Shared formatting/date helpers
├── assets/
│   ├── login_style.css       # Login page styling (animated gradient, glass card)
│   └── style.css             # App-wide UI polish (sidebar, buttons, tables, cards)
├── requirements.txt          # Python dependencies
└── README.md                 # This file
```

The app creates and manages a local SQLite database file, `sarvajnaya.db`,
in the same folder the app is run from.

## 1. Install Dependencies

Use Python 3.9+ and a virtual environment (recommended):

```bash
python -m venv venv
source venv/bin/activate      # on Windows: venv\Scripts\activate

pip install -r requirements.txt
```

## 2. Run the Application Locally

```bash
streamlit run sarvajnaya_dashboard.py
```

Streamlit will print a local URL (usually `http://localhost:8501`) — open
it in your browser. On first run, `sarvajnaya.db` is created automatically
with all required tables, and you'll land on the login screen.

## 3. Logging In

Two default accounts are created automatically the very first time the app
runs (only if no users exist yet):

| Username   | Password       | Role     |
|------------|----------------|----------|
| `admin`    | `Admin@123`    | Admin    |
| `employee` | `Employee@123` | Employee |

**Change these passwords (or create fresh accounts and disable these ones)
before using the app with real data** — go to **Settings → User
Management** (visible to Admins only) to add users, assign roles,
enable/disable accounts, change roles, and reset passwords.

- **Admin** role: full access — Dashboard, Leads, Prospects, Clients,
  Follow-ups, Reminders (view + add/edit/delete/convert/complete), Settings,
  exports, database backup, and User Management (add users, change roles,
  activate/deactivate, reset passwords).
- **Employee/User** role: **read-only** access — Dashboard, Leads,
  Prospects, Clients, Follow-ups, and Reminders are all visible with full
  search/filter, but every add/edit/delete/convert/complete/reschedule
  action is hidden, and the Add Lead / Add Prospect / Add Client / Settings
  pages don't appear in their navigation at all.
- **Remember me**: keeps you signed in for 7 days; otherwise a session
  lasts 12 hours. Logging out (sidebar button) ends the session
  immediately.
- Passwords are never stored in plain text — they're hashed with
  PBKDF2-HMAC-SHA256 (200,000 iterations) using Python's standard library
  only, so no extra dependency is required.

### How permissions are enforced (not just UI hiding)

Every action that changes data goes through two independent layers:

1. **UI layer** — `auth.can_edit()` (Admin-only) decides whether an
   edit/delete/convert/add control is rendered at all for the current
   session. Employee/User sessions never see these controls.
2. **Server-side layer** — immediately before every database write
   (`db.add_*`, `db.update_*`, `db.delete_*`, `db.convert_*`,
   `db.mark_reminder_completed`, `db.set_user_active`,
   `db.update_user_role`, `db.update_user_password`, `db.create_user`),
   the code calls `auth.require_admin()`. If the logged-in session is not
   an Admin, the action is refused and the script halts right there — so
   even if a request somehow reached that code path (e.g. a stale page,
   a replayed form submission, or a modified client), the write is still
   blocked. Hiding a button is never treated as sufficient access control
   on its own.

`auth.py` exposes three small, reusable checks used throughout the app:
`is_admin()`, `can_edit()` (currently an alias for `is_admin()`, kept
separate so a future "editor" role could be added without touching every
call site), and `require_admin()` (the hard server-side gate).

User Management also protects against accidental lockouts: you can't
disable or demote your own currently-logged-in account, and you can't
disable or demote the last remaining active Admin account.


## 4. How the Database Works

- **Engine:** SQLite, stored in a single file: `sarvajnaya.db`.
- **Tables:** `leads`, `prospects`, `clients`, `reminders`, `users`,
  `user_sessions`.
- **Safe, additive migrations:** every time the app starts, `db.init_db()`
  checks each table's existing columns (via `PRAGMA table_info`) and adds
  any missing columns with `ALTER TABLE ... ADD COLUMN`. It never drops a
  table or column and never overwrites existing rows — so upgrading the
  app to a newer version of this project is safe even if you already have
  real data in `sarvajnaya.db`.
- **Lead → Prospect → Client conversion:** clicking "Convert to Prospect"
  or "Convert to Client" copies the relevant fields into the next table and
  marks the source record as converted (with a link back via `lead_id` /
  `prospect_id`). Re-clicking convert on an already-converted record does
  **not** create a duplicate — it reuses the existing linked record.
- **Reminders:** the `reminders` table stores custom/manual reminders.
  Client-level dates (payment reminder, domain renewal, hosting renewal,
  service end date) are automatically surfaced on the Reminders and
  Dashboard pages as well, without needing a duplicate manual entry.

## 5. Email Setup (SMTP Configuration)

To enable email functionality in the dashboard, you need to configure your SMTP settings using Streamlit's secrets management.

1. Create a `.streamlit` folder in the root directory of your project.
2. Inside that folder, create a file named `secrets.toml`.
3. Add your SMTP configuration to the file in the following format:

```toml
[smtp]
server = "smtp.gmail.com"  # Replace with your SMTP server
port = 587                 # Usually 587 for TLS, or 465 for SSL
user = "your_email@gmail.com"
password = "your_app_password" # Use an App Password, not your regular password
```

> **Note:** For Gmail, you'll need to enable 2-Step Verification and generate an "App Password" to use in the `password` field. Make sure your `.streamlit/secrets.toml` file is added to your `.gitignore` so it isn't committed to version control.

## 6. Deployment


### Option A — Streamlit Community Cloud
1. Push this project folder to a GitHub repository.
2. Go to [share.streamlit.io](https://share.streamlit.io) and create a new
   app pointing at your repo, branch, and `sarvajnaya_dashboard.py` as the
   entry point.
3. Streamlit Cloud installs `requirements.txt` automatically and starts the
   app. The SQLite file will be created on first run.

> **Note:** Streamlit Community Cloud's filesystem is ephemeral on
> redeploys/restarts — periodically download a database backup (see below)
> if you rely on this for production data, or point `DB_FILE` in `db.py` at
> a persistent volume/mounted disk if your host supports one.

### Option B — Render
1. Push the project to GitHub.
2. Create a new **Web Service** on [Render](https://render.com), connect
   the repo.
3. **Build command:** `pip install -r requirements.txt`
4. **Start command:**
   ```bash
   streamlit run sarvajnaya_dashboard.py --server.port $PORT --server.address 0.0.0.0
   ```
5. Attach a **Render Disk** (persistent volume) mounted at the project
   directory if you want `sarvajnaya.db` to survive deploys/restarts.

## 7. Backing Up the Database

Two ways to back up your data:

1. **In-app:** go to **Settings → Database Backup** and click
   "Backup Database" to download a timestamped copy of `sarvajnaya.db`.
2. **Manually:** simply copy the `sarvajnaya.db` file from the server/host
   to a safe location — it's a single self-contained SQLite file.

You can also export **Leads**, **Prospects**, and **Clients** individually
as CSV, or all three at once as a multi-sheet Excel workbook, from the
Settings page.

## Features

- **Dashboard:** key metrics (leads, prospects, clients, active clients,
  pending payments, today's follow-ups, upcoming reminders/renewals),
  charts (lead status, lead sources, payment status, client growth), and
  recent-activity tabs.
- **Leads:** full CRUD, search, filter by status/source, follow-up
  tracking, one-click "Convert to Prospect".
- **Prospects:** full CRUD, search, filter by status, meeting/call notes,
  one-click "Convert to Client".
- **Clients:** full CRUD with service/payment/renewal tracking, clickable
  GMB/website links, search and filters.
- **Follow-ups:** Overdue / Today / Tomorrow / Upcoming tabs for leads and
  prospects, with mark-completed, reschedule, and note actions.
- **Reminders:** manual reminders (payment, domain, hosting, service, GMB,
  custom) plus auto-surfaced client renewal/payment dates, bucketed by
  urgency.
- **Settings:** CSV/Excel export, one-click database backup, and Admin-only
  User Management (add users, change roles, activate/deactivate, reset
  passwords).
- **Role-based access control:** Admin (full read/write) vs. Employee/User
  (strictly read-only), enforced both in the UI and server-side before
  every database write — see "How permissions are enforced" above.

## Troubleshooting

- **"Duplicate widget key" errors:** every form/button/input in this app is
  keyed by record ID, so this shouldn't occur. If you copy/paste sections
  of the code, make sure any new widgets keep unique `key=` values.
- **Blank charts:** charts simply hide themselves and show an info message
  until there's enough data (e.g. add a few leads/clients).
- **Resetting the app:** delete `sarvajnaya.db` to start with a fresh,
  empty database (this permanently removes all data — back it up first!).
