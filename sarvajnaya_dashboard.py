"""
Sarvajnaya CRM Dashboard
------------------------
A modern CRM-style Streamlit app for managing the Lead -> Prospect -> Client
pipeline, follow-ups, reminders and payments for the Sarvajnaya business.

Run locally:
    pip install -r requirements.txt
    streamlit run sarvajnaya_dashboard.py

Data is stored in a local SQLite file (sarvajnaya.db) that is created and
safely migrated automatically on first run. See README.md for deployment
and backup instructions.
"""

import io
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import auth
import db
import login
import utils

ASSETS_DIR = Path(__file__).parent / "assets"

# ---------------------------------------------------------------------------
# Database + authentication bootstrap
# ---------------------------------------------------------------------------
# NOTE: these calls only touch st.session_state / st.query_params (no UI is
# rendered yet), so they are safe to run before st.set_page_config, which
# must remain the first *rendering* Streamlit command in each branch below.

db.init_db()
auth.ensure_default_users()
auth.restore_session_from_token()

if not auth.is_logged_in():
    # Not authenticated -> show the login screen only, and stop here so the
    # dashboard below (and its own st.set_page_config) never executes.
    login.render_login_page()
    st.stop()

# ---------------------------------------------------------------------------
# Page config + theming (only reached once the user is authenticated)
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Sarvajnaya CRM",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .block-container {padding-top: 1.6rem; padding-bottom: 3rem;}
    div[data-testid="stMetric"] {
        background: var(--secondary-background-color);
        border: 1px solid rgba(128,128,128,0.25);
        border-radius: 12px;
        padding: 14px 16px 10px 16px;
    }
    .sv-card {
        border: 1px solid rgba(128,128,128,0.25);
        border-radius: 12px;
        padding: 16px 18px;
        margin-bottom: 10px;
        background: var(--secondary-background-color);
    }
    .sv-section-title {
        font-size: 1.05rem;
        font-weight: 700;
        margin-top: 0.4rem;
        margin-bottom: 0.6rem;
    }
    .sv-muted {color: #8a8f98; font-size: 0.85rem;}
    a {text-decoration: none;}
</style>
""", unsafe_allow_html=True)

# Professional, app-wide UI polish (sidebar, buttons, tables, cards, forms).
_style_css = ASSETS_DIR / "style.css"
if _style_css.exists():
    st.markdown(f"<style>{_style_css.read_text()}</style>", unsafe_allow_html=True)

CHART_COLORS = ["#6366f1", "#22c55e", "#f59e0b", "#ef4444", "#06b6d4", "#8b5cf6", "#ec4899", "#84cc16"]


# ---------------------------------------------------------------------------
# Small reusable UI pieces
# ---------------------------------------------------------------------------

def render_table(df: pd.DataFrame, columns=None, badge_cols=None, url_cols=None, height=None):
    """Render a dataframe as HTML so status/url columns can be styled,
    falling back gracefully for empty frames."""
    if df.empty:
        st.info("No records to show yet.")
        return
    show = df.copy()
    if columns:
        show = show[[c for c in columns if c in show.columns]]
    badge_cols = badge_cols or []
    url_cols = url_cols or []
    for c in badge_cols:
        if c in show.columns:
            show[c] = show[c].apply(lambda v: utils.badge(utils.safe_str(v)))
    for c in url_cols:
        if c in show.columns:
            show[c] = show[c].apply(utils.clickable_url)
    for c in show.columns:
        if c not in badge_cols and c not in url_cols:
            show[c] = show[c].apply(lambda v: utils.safe_str(v))
    html = show.to_html(escape=False, index=False)
    st.markdown(f'<div style="overflow-x:auto">{html}</div>', unsafe_allow_html=True)


def chart_bar(df, x, y, title):
    fig = px.bar(df, x=x, y=y, title=title, color=x, color_discrete_sequence=CHART_COLORS)
    fig.update_layout(showlegend=False, margin=dict(t=40, b=10, l=10, r=10), height=320)
    st.plotly_chart(fig, use_container_width=True)


def chart_pie(df, names, values, title):
    fig = px.pie(df, names=names, values=values, title=title, hole=0.45,
                 color_discrete_sequence=CHART_COLORS)
    fig.update_layout(margin=dict(t=40, b=10, l=10, r=10), height=320)
    st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# DASHBOARD
# ---------------------------------------------------------------------------

def page_dashboard():
    st.title("📊 Sarvajnaya — CRM Dashboard")
    st.caption("Lead → Prospect → Client pipeline at a glance")

    leads_df = db.get_leads_df()
    prospects_df = db.get_prospects_df()
    clients_df = db.get_clients_df()
    reminders_df = db.get_reminders_df()

    today = date.today()

    total_leads = len(leads_df)
    total_prospects = len(prospects_df)
    total_clients = len(clients_df)

    if not clients_df.empty:
        active_clients = int(clients_df["service_end_date"].apply(
            lambda v: (utils.to_date_obj(v) is None) or (utils.to_date_obj(v) >= today)
        ).sum())
        pending_payments = int((clients_df["payment_status"] != "Paid").sum())
    else:
        active_clients = 0
        pending_payments = 0

    todays_followups = 0
    for d in list(leads_df.get("next_followup_date", [])) + list(prospects_df.get("followup_date", [])):
        if utils.followup_bucket(d) == "Today":
            todays_followups += 1

    upcoming_reminders = 0
    if not reminders_df.empty:
        upcoming_reminders = int(reminders_df.apply(
            lambda r: r["completed"] == 0 and utils.followup_bucket(r["reminder_date"]) in ("Today", "Tomorrow", "Upcoming"),
            axis=1,
        ).sum())

    upcoming_renewals = 0
    if not clients_df.empty:
        for col in ["service_end_date", "domain_renewal_date", "hosting_renewal_date"]:
            if col in clients_df.columns:
                days = clients_df[col].apply(utils.days_until)
                upcoming_renewals += int(days.apply(lambda d: d is not None and 0 <= d <= 30).sum())

    row1 = st.columns(4)
    row1[0].metric("Total Leads", total_leads)
    row1[1].metric("Total Prospects", total_prospects)
    row1[2].metric("Total Clients", total_clients)
    row1[3].metric("Active Clients", active_clients)

    row2 = st.columns(4)
    row2[0].metric("Pending Payments", pending_payments)
    row2[1].metric("Today's Follow-ups", todays_followups)
    row2[2].metric("Upcoming Reminders", upcoming_reminders)
    row2[3].metric("Upcoming Renewals (30d)", upcoming_renewals)

    st.markdown("### Overview Charts")
    c1, c2 = st.columns(2)
    with c1:
        if not leads_df.empty:
            status_counts = leads_df["status"].fillna("Unknown").value_counts().reset_index()
            status_counts.columns = ["status", "count"]
            chart_bar(status_counts, "status", "count", "Lead Status")
        else:
            st.info("No lead data yet for the status chart.")
    with c2:
        if not leads_df.empty:
            source_counts = leads_df["source"].fillna("Unknown").value_counts().reset_index()
            source_counts.columns = ["source", "count"]
            chart_pie(source_counts, "source", "count", "Lead Sources")
        else:
            st.info("No lead data yet for the source chart.")

    c3, c4 = st.columns(2)
    with c3:
        if not clients_df.empty:
            pay_counts = clients_df["payment_status"].fillna("Unknown").value_counts().reset_index()
            pay_counts.columns = ["payment_status", "count"]
            chart_pie(pay_counts, "payment_status", "count", "Payment Status")
        else:
            st.info("No client data yet for the payment chart.")
    with c4:
        if not clients_df.empty and "date_added" in clients_df.columns:
            growth = clients_df.copy()
            growth["month"] = pd.to_datetime(growth["date_added"], errors="coerce").dt.to_period("M").astype(str)
            growth = growth.dropna(subset=["month"]).groupby("month").size().reset_index(name="new_clients")
            growth = growth.sort_values("month")
            if not growth.empty:
                fig = px.line(growth, x="month", y="new_clients", markers=True, title="Client Growth")
                fig.update_layout(margin=dict(t=40, b=10, l=10, r=10), height=320)
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Not enough date data for client growth yet.")
        else:
            st.info("No client data yet for the growth chart.")

    st.markdown("### Recent Activity")
    t1, t2, t3, t4 = st.tabs(["Recent Leads", "Recent Clients", "Upcoming Follow-ups", "Upcoming Reminders"])
    with t1:
        render_table(leads_df.head(8), columns=["id", "name", "mobile", "source", "status", "date_added"],
                     badge_cols=["status"])
    with t2:
        render_table(clients_df.head(8), columns=["id", "name", "phone", "payment_status", "service_end_date"],
                     badge_cols=["payment_status"])
    with t3:
        rows = []
        for _, r in leads_df.iterrows():
            b = utils.followup_bucket(r.get("next_followup_date"))
            if b in ("Overdue", "Today", "Tomorrow", "Upcoming"):
                rows.append({"Type": "Lead", "Name": r["name"], "Date": r.get("next_followup_date"), "Status": b})
        for _, r in prospects_df.iterrows():
            b = utils.followup_bucket(r.get("followup_date"))
            if b in ("Overdue", "Today", "Tomorrow", "Upcoming"):
                rows.append({"Type": "Prospect", "Name": r["name"], "Date": r.get("followup_date"), "Status": b})
        if rows:
            fdf = pd.DataFrame(rows).sort_values("Date")
            render_table(fdf, badge_cols=["Status"])
        else:
            st.info("No upcoming follow-ups.")
    with t4:
        if not reminders_df.empty:
            upcoming = reminders_df[reminders_df["completed"] == 0].copy()
            upcoming["bucket"] = upcoming["reminder_date"].apply(utils.followup_bucket)
            upcoming = upcoming[upcoming["bucket"].isin(["Overdue", "Today", "Tomorrow", "Upcoming"])]
            render_table(upcoming, columns=["reminder_type", "title", "client_name", "reminder_date", "bucket"],
                         badge_cols=["bucket"])
        else:
            st.info("No reminders yet — add one from the Reminders page.")


# ---------------------------------------------------------------------------
# LEADS
# ---------------------------------------------------------------------------

def lead_edit_form(row):
    lid = int(row["id"])
    if not auth.can_edit():
        st.caption("🔒 You have read-only access. Contact an Administrator to make changes.")
        return
    with st.form(f"edit_lead_{lid}"):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Name", value=utils.safe_str(row["name"], ""), key=f"lead_name_{lid}")
            mobile = st.text_input("Mobile", value=utils.safe_str(row["mobile"], ""), key=f"lead_mobile_{lid}")
            email = st.text_input("Email", value=utils.safe_str(row["email"], ""), key=f"lead_email_{lid}")
            company = st.text_input("Company", value=utils.safe_str(row["company"], ""), key=f"lead_company_{lid}")
        with c2:
            source = st.selectbox("Source", db.LEAD_SOURCES,
                                   index=db.LEAD_SOURCES.index(row["source"]) if row["source"] in db.LEAD_SOURCES else 0,
                                   key=f"lead_source_{lid}")
            assigned_to = st.text_input("Assigned To", value=utils.safe_str(row["assigned_to"], ""), key=f"lead_assigned_{lid}")
            status = st.selectbox("Status", db.LEAD_STATUSES,
                                   index=db.LEAD_STATUSES.index(row["status"]) if row["status"] in db.LEAD_STATUSES else 0,
                                   key=f"lead_status_{lid}")
            followup = st.date_input("Next Follow-up Date", value=utils.to_date_obj(row["next_followup_date"]),
                                      key=f"lead_followup_{lid}")
        remarks = st.text_area("Remarks", value=utils.safe_str(row["remarks"], ""), key=f"lead_remarks_{lid}")
        saved = st.form_submit_button("💾 Save Changes")
        if saved:
            auth.require_admin()
            if not name.strip():
                st.error("Name is required.")
            else:
                db.update_lead(lid, {
                    "name": name.strip(), "mobile": mobile, "email": email, "company": company,
                    "source": source, "assigned_to": assigned_to, "status": status,
                    "next_followup_date": utils.parse_date(followup), "remarks": remarks,
                })
                st.success("Lead updated.")
                st.rerun()


def page_leads():
    st.title("🧲 Leads")
    df = db.get_leads_df()

    with st.expander("🔎 Search & Filters", expanded=True):
        f1, f2, f3 = st.columns([2, 1, 1])
        search = f1.text_input("Search by name, mobile, email or company", key="lead_search")
        status_filter = f2.multiselect("Status", db.LEAD_STATUSES, key="lead_status_filter")
        source_filter = f3.multiselect("Source", db.LEAD_SOURCES, key="lead_source_filter")

    filtered = df.copy()
    if search:
        s = search.lower()
        mask = filtered.apply(
            lambda r: s in str(r["name"]).lower() or s in str(r["mobile"]).lower()
            or s in str(r["email"]).lower() or s in str(r["company"]).lower(), axis=1
        )
        filtered = filtered[mask]
    if status_filter:
        filtered = filtered[filtered["status"].isin(status_filter)]
    if source_filter:
        filtered = filtered[filtered["source"].isin(source_filter)]

    st.caption(f"Showing {len(filtered)} of {len(df)} leads")

    if filtered.empty:
        st.info("No leads match your filters yet. Add one from the 'Add Lead' page.")
        return

    for _, row in filtered.iterrows():
        lid = int(row["id"])
        header = f"#{lid} · {utils.safe_str(row['name'])} — {utils.safe_str(row['status'])}"
        with st.expander(header):
            top = st.columns([1, 1, 1, 1])
            top[0].markdown(f"**Mobile:** {utils.safe_str(row['mobile'])}")
            top[1].markdown(f"**Email:** {utils.safe_str(row['email'])}")
            top[2].markdown(f"**Company:** {utils.safe_str(row['company'])}")
            top[3].markdown(f"**Source:** {utils.safe_str(row['source'])}")
            st.markdown(
                f"**Added:** {utils.safe_str(row['date_added'])} &nbsp;&nbsp; "
                f"**Next Follow-up:** {utils.safe_str(row['next_followup_date'])} &nbsp;&nbsp; "
                f"**Assigned To:** {utils.safe_str(row['assigned_to'])}",
                unsafe_allow_html=True,
            )
            if utils.safe_str(row["remarks"], "") != "-":
                st.markdown(f"**Remarks:** {row['remarks']}")

            lead_edit_form(row)

            if auth.can_edit():
                st.markdown("&nbsp;", unsafe_allow_html=True)
                btn_cols = st.columns([1.5, 1, 1.2, 1, 2])
                already_converted = bool(row.get("converted_to_prospect"))
                
                with btn_cols[0]:
                    if already_converted:
                        st.button("✅ Already a Prospect", key=f"conv_lead_{lid}", disabled=True)
                    else:
                        if st.button("➡️ Convert to Prospect", key=f"conv_lead_{lid}"):
                            auth.require_admin()
                            db.convert_lead_to_prospect(lid)
                            st.success("Converted to Prospect.")
                            st.rerun()
                
                with btn_cols[1]:
                    if st.button("📤 Share", key=f"share_lead_{lid}"):
                        st.session_state[f"show_share_{lid}"] = not st.session_state.get(f"show_share_{lid}", False)
                
                with btn_cols[2]:
                    confirm = st.checkbox("Confirm delete", key=f"del_confirm_lead_{lid}")
                    
                with btn_cols[3]:
                    if st.button("🗑️ Delete", key=f"del_lead_{lid}"):
                        auth.require_admin()
                        if confirm:
                            db.delete_lead(lid)
                            st.success("Lead deleted.")
                            st.rerun()
                        else:
                            st.warning("Check 'Confirm delete' first.")
                            
                if st.session_state.get(f"show_share_{lid}", False):
                    st.markdown("---")
                    st.write("**Share Lead Details (PDF via Email)**")
                    share_cols = st.columns([3, 1, 3])
                    with share_cols[0]:
                        target_email = st.text_input("Email Address", key=f"email_lead_{lid}")
                    with share_cols[1]:
                        st.markdown("<div style='margin-top: 27px;'></div>", unsafe_allow_html=True)
                        if st.button("📨 Send PDF", key=f"send_pdf_{lid}"):
                            if target_email:
                                with st.spinner("Generating PDF and sending email..."):
                                    pdf_bytes = utils.generate_lead_pdf(row)
                                    success, msg = utils.send_pdf_email(target_email, pdf_bytes, utils.safe_str(row['name']))
                                    if success:
                                        st.success(msg)
                                        st.session_state[f"show_share_{lid}"] = False
                                    else:
                                        st.error(msg)
                            else:
                                st.error("Please enter an email address.")


def page_add_lead():
    auth.require_admin()
    st.title("➕ Add Lead")
    with st.form("add_lead_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Name *")
            mobile = st.text_input("Mobile Number")
            email = st.text_input("Email")
            company = st.text_input("Company Name")
        with c2:
            source = st.selectbox("Source", db.LEAD_SOURCES)
            assigned_to = st.text_input("Assigned To")
            status = st.selectbox("Status", db.LEAD_STATUSES)
            next_followup = st.date_input("Next Follow-up Date", value=None)
        remarks = st.text_area("Remarks")
        submitted = st.form_submit_button("Add Lead")
        if submitted:
            auth.require_admin()
            if not name.strip():
                st.error("Name is required.")
            else:
                db.add_lead({
                    "name": name.strip(), "mobile": mobile, "email": email, "company": company,
                    "source": source, "assigned_to": assigned_to, "status": status,
                    "next_followup_date": utils.parse_date(next_followup), "remarks": remarks,
                })
                st.success(f"Lead '{name}' added successfully.")


# ---------------------------------------------------------------------------
# PROSPECTS
# ---------------------------------------------------------------------------

def prospect_edit_form(row):
    pid = int(row["id"])
    if not auth.can_edit():
        st.caption("🔒 You have read-only access. Contact an Administrator to make changes.")
        return
    with st.form(f"edit_prospect_{pid}"):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Name", value=utils.safe_str(row["name"], ""), key=f"pr_name_{pid}")
            phone = st.text_input("Phone", value=utils.safe_str(row["phone"], ""), key=f"pr_phone_{pid}")
            email = st.text_input("Email", value=utils.safe_str(row["email"], ""), key=f"pr_email_{pid}")
            source = st.text_input("Source", value=utils.safe_str(row["source"], ""), key=f"pr_source_{pid}")
        with c2:
            qual = st.text_input("Qualification Status", value=utils.safe_str(row["qualification_status"], ""), key=f"pr_qual_{pid}")
            status = st.selectbox("Status", db.PROSPECT_STATUSES,
                                   index=db.PROSPECT_STATUSES.index(row["status"]) if row["status"] in db.PROSPECT_STATUSES else 0,
                                   key=f"pr_status_{pid}")
            followup = st.date_input("Follow-up Date", value=utils.to_date_obj(row["followup_date"]), key=f"pr_followup_{pid}")
        notes = st.text_area("Meeting / Call Notes", value=utils.safe_str(row["notes"], ""), key=f"pr_notes_{pid}")
        remarks = st.text_area("Remarks", value=utils.safe_str(row["remarks"], ""), key=f"pr_remarks_{pid}")
        saved = st.form_submit_button("💾 Save Changes")
        if saved:
            auth.require_admin()
            if not name.strip():
                st.error("Name is required.")
            else:
                db.update_prospect(pid, {
                    "name": name.strip(), "phone": phone, "email": email, "source": source,
                    "qualification_status": qual, "followup_date": utils.parse_date(followup),
                    "notes": notes, "remarks": remarks, "status": status,
                })
                st.success("Prospect updated.")
                st.rerun()


def page_prospects():
    st.title("🎯 Prospects")
    df = db.get_prospects_df()

    with st.expander("🔎 Search & Filters", expanded=True):
        f1, f2 = st.columns([2, 1])
        search = f1.text_input("Search by name, phone or email", key="prospect_search")
        status_filter = f2.multiselect("Status", db.PROSPECT_STATUSES, key="prospect_status_filter")

    filtered = df.copy()
    if search:
        s = search.lower()
        mask = filtered.apply(
            lambda r: s in str(r["name"]).lower() or s in str(r["phone"]).lower() or s in str(r["email"]).lower(),
            axis=1,
        )
        filtered = filtered[mask]
    if status_filter:
        filtered = filtered[filtered["status"].isin(status_filter)]

    st.caption(f"Showing {len(filtered)} of {len(df)} prospects")

    if filtered.empty:
        st.info("No prospects match your filters yet. Convert a lead, or add one from 'Add Prospect'.")
        return

    for _, row in filtered.iterrows():
        pid = int(row["id"])
        header = f"#{pid} · {utils.safe_str(row['name'])} — {utils.safe_str(row['status'])}"
        with st.expander(header):
            top = st.columns([1, 1, 1])
            top[0].markdown(f"**Phone:** {utils.safe_str(row['phone'])}")
            top[1].markdown(f"**Email:** {utils.safe_str(row['email'])}")
            top[2].markdown(f"**Source:** {utils.safe_str(row['source'])}")
            st.markdown(
                f"**Qualification:** {utils.safe_str(row['qualification_status'])} &nbsp;&nbsp; "
                f"**Follow-up Date:** {utils.safe_str(row['followup_date'])}",
                unsafe_allow_html=True,
            )
            if utils.safe_str(row["notes"], "") != "-":
                st.markdown(f"**Notes:** {row['notes']}")
            if utils.safe_str(row["remarks"], "") != "-":
                st.markdown(f"**Remarks:** {row['remarks']}")

            prospect_edit_form(row)

            if auth.can_edit():
                st.markdown("&nbsp;", unsafe_allow_html=True)
                btn_cols = st.columns([1.4, 1, 3])
                already_converted = bool(row.get("converted_to_client"))
                with btn_cols[0]:
                    if already_converted:
                        st.button("✅ Already a Client", key=f"conv_pr_{pid}", disabled=True)
                    else:
                        if st.button("➡️ Convert to Client", key=f"conv_pr_{pid}"):
                            auth.require_admin()
                            db.convert_prospect_to_client(pid)
                            st.success("Converted to Client.")
                            st.rerun()
                with btn_cols[1]:
                    confirm = st.checkbox("Confirm delete", key=f"del_confirm_pr_{pid}")
                    if st.button("🗑️ Delete", key=f"del_pr_{pid}"):
                        auth.require_admin()
                        if confirm:
                            db.delete_prospect(pid)
                            st.success("Prospect deleted.")
                            st.rerun()
                        else:
                            st.warning("Check 'Confirm delete' first.")


def page_add_prospect():
    auth.require_admin()
    st.title("➕ Add Prospect")
    with st.form("add_prospect_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Name *")
            phone = st.text_input("Phone")
            email = st.text_input("Email")
        with c2:
            source = st.selectbox("Source", db.LEAD_SOURCES)
            qual = st.text_input("Qualification Status", value="New")
            status = st.selectbox("Status", db.PROSPECT_STATUSES)
        followup = st.date_input("Follow-up Date", value=None)
        notes = st.text_area("Meeting / Call Notes")
        remarks = st.text_area("Remarks")
        submitted = st.form_submit_button("Add Prospect")
        if submitted:
            auth.require_admin()
            if not name.strip():
                st.error("Name is required.")
            else:
                db.add_prospect({
                    "name": name.strip(), "phone": phone, "email": email, "source": source,
                    "qualification_status": qual, "followup_date": utils.parse_date(followup),
                    "notes": notes, "remarks": remarks, "status": status,
                })
                st.success(f"Prospect '{name}' added successfully.")


# ---------------------------------------------------------------------------
# CLIENTS
# ---------------------------------------------------------------------------

def client_edit_form(row):
    cid = int(row["id"])
    if not auth.can_edit():
        st.caption("🔒 You have read-only access. Contact an Administrator to make changes.")
        return
    with st.form(f"edit_client_{cid}"):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Name", value=utils.safe_str(row["name"], ""), key=f"cl_name_{cid}")
            phone = st.text_input("Phone", value=utils.safe_str(row["phone"], ""), key=f"cl_phone_{cid}")
            email = st.text_input("Email", value=utils.safe_str(row["email"], ""), key=f"cl_email_{cid}")
            company = st.text_input("Company", value=utils.safe_str(row["company"], ""), key=f"cl_company_{cid}")
            gmb = st.text_input("GMB Profile URL", value=utils.safe_str(row["gmb_profile"], ""), key=f"cl_gmb_{cid}")
            website = st.text_input("Website", value=utils.safe_str(row["website"], ""), key=f"cl_website_{cid}")
            domain = st.text_input("Domain", value=utils.safe_str(row["domain"], ""), key=f"cl_domain_{cid}")
            hosting = st.text_input("Hosting", value=utils.safe_str(row["hosting"], ""), key=f"cl_hosting_{cid}")
            socials = st.text_area("Social Media Profiles (comma separated)",
                                    value=utils.safe_str(row["social_profiles"], ""), key=f"cl_socials_{cid}")
        with c2:
            start = st.date_input("Service Start Date", value=utils.to_date_obj(row["service_start_date"]), key=f"cl_start_{cid}")
            end = st.date_input("Service End Date", value=utils.to_date_obj(row["service_end_date"]), key=f"cl_end_{cid}")
            payment_status = st.selectbox("Payment Status", db.PAYMENT_STATUSES,
                                           index=db.PAYMENT_STATUSES.index(row["payment_status"]) if row["payment_status"] in db.PAYMENT_STATUSES else 0,
                                           key=f"cl_pay_{cid}")
            total_payment = st.number_input("Total Payment", min_value=0.0, value=float(row["total_payment"] or 0),
                                             format="%.2f", key=f"cl_total_{cid}")
            remaining_payment = st.number_input("Remaining Payment", min_value=0.0, value=float(row["remaining_payment"] or 0),
                                                 format="%.2f", key=f"cl_remaining_{cid}")
            payment_reminder = st.date_input("Payment Reminder Date", value=utils.to_date_obj(row["payment_reminder_date"]), key=f"cl_payrem_{cid}")
            domain_renewal = st.date_input("Domain Renewal Date", value=utils.to_date_obj(row["domain_renewal_date"]), key=f"cl_domren_{cid}")
            hosting_renewal = st.date_input("Hosting Renewal Date", value=utils.to_date_obj(row["hosting_renewal_date"]), key=f"cl_hostren_{cid}")
        remarks = st.text_area("Remarks", value=utils.safe_str(row["remarks"], ""), key=f"cl_remarks_{cid}")
        saved = st.form_submit_button("💾 Save Changes")
        if saved:
            auth.require_admin()
            if not name.strip():
                st.error("Name is required.")
            else:
                db.update_client(cid, {
                    "name": name.strip(), "phone": phone, "email": email, "company": company,
                    "gmb_profile": gmb, "website": website, "domain": domain, "hosting": hosting,
                    "social_profiles": socials, "service_start_date": utils.parse_date(start),
                    "service_end_date": utils.parse_date(end), "payment_status": payment_status,
                    "total_payment": total_payment, "remaining_payment": remaining_payment,
                    "payment_reminder_date": utils.parse_date(payment_reminder),
                    "domain_renewal_date": utils.parse_date(domain_renewal),
                    "hosting_renewal_date": utils.parse_date(hosting_renewal),
                    "remarks": remarks,
                })
                st.success("Client updated.")
                st.rerun()


def page_clients():
    st.title("🏢 Clients")
    df = db.get_clients_df()

    with st.expander("🔎 Search & Filters", expanded=True):
        f1, f2, f3 = st.columns([2, 1, 1])
        search = f1.text_input("Search by name, phone, email or company", key="client_search")
        payment_filter = f2.multiselect("Payment Status", db.PAYMENT_STATUSES, key="client_payment_filter")
        active_only = f3.checkbox("Active services only", key="client_active_only")

    filtered = df.copy()
    if search:
        s = search.lower()
        mask = filtered.apply(
            lambda r: s in str(r["name"]).lower() or s in str(r["phone"]).lower()
            or s in str(r["email"]).lower() or s in str(r["company"]).lower(), axis=1
        )
        filtered = filtered[mask]
    if payment_filter:
        filtered = filtered[filtered["payment_status"].isin(payment_filter)]
    if active_only and not filtered.empty:
        today = date.today()
        filtered = filtered[filtered["service_end_date"].apply(
            lambda v: (utils.to_date_obj(v) is None) or (utils.to_date_obj(v) >= today)
        )]

    st.caption(f"Showing {len(filtered)} of {len(df)} clients")

    if filtered.empty:
        st.info("No clients match your filters yet. Convert a prospect, or add one from 'Add Client'.")
        return

    for _, row in filtered.iterrows():
        cid = int(row["id"])
        header = f"#{cid} · {utils.safe_str(row['name'])} — {utils.safe_str(row['payment_status'])}"
        with st.expander(header):
            top = st.columns([1, 1, 1])
            top[0].markdown(f"**Phone:** {utils.safe_str(row['phone'])}")
            top[1].markdown(f"**Email:** {utils.safe_str(row['email'])}")
            top[2].markdown(f"**Company:** {utils.safe_str(row['company'])}")

            links = st.columns([1, 1, 1, 1])
            links[0].markdown(f"**GMB:** {utils.clickable_url(row['gmb_profile'])}", unsafe_allow_html=True)
            links[1].markdown(f"**Website:** {utils.clickable_url(row['website'])}", unsafe_allow_html=True)
            links[2].markdown(f"**Domain:** {utils.safe_str(row['domain'])}")
            links[3].markdown(f"**Hosting:** {utils.safe_str(row['hosting'])}")

            st.markdown(
                f"**Service:** {utils.safe_str(row['service_start_date'])} → {utils.safe_str(row['service_end_date'])} &nbsp;&nbsp; "
                f"**Total:** ₹{utils.safe_str(row['total_payment'], '0')} &nbsp;&nbsp; "
                f"**Remaining:** ₹{utils.safe_str(row['remaining_payment'], '0')}",
                unsafe_allow_html=True,
            )
            st.markdown(
                f"**Payment Reminder:** {utils.safe_str(row['payment_reminder_date'])} &nbsp;&nbsp; "
                f"**Domain Renewal:** {utils.safe_str(row['domain_renewal_date'])} &nbsp;&nbsp; "
                f"**Hosting Renewal:** {utils.safe_str(row['hosting_renewal_date'])}",
                unsafe_allow_html=True,
            )
            if utils.safe_str(row["social_profiles"], "") != "-":
                st.markdown(f"**Social Profiles:** {row['social_profiles']}")
            if utils.safe_str(row["remarks"], "") != "-":
                st.markdown(f"**Remarks:** {row['remarks']}")

            client_edit_form(row)

            if auth.can_edit():
                st.markdown("&nbsp;", unsafe_allow_html=True)
                btn_cols = st.columns([1, 3])
                with btn_cols[0]:
                    confirm = st.checkbox("Confirm delete", key=f"del_confirm_cl_{cid}")
                    if st.button("🗑️ Delete", key=f"del_cl_{cid}"):
                        auth.require_admin()
                        if confirm:
                            db.delete_client(cid)
                            st.success("Client deleted.")
                            st.rerun()
                        else:
                            st.warning("Check 'Confirm delete' first.")


def page_add_client():
    auth.require_admin()
    st.title("➕ Add Client")
    with st.form("add_client_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Name *")
            phone = st.text_input("Phone")
            email = st.text_input("Email")
            company = st.text_input("Company")
            gmb = st.text_input("GMB Profile URL")
            website = st.text_input("Website")
            domain = st.text_input("Domain")
            hosting = st.text_input("Hosting")
            socials = st.text_area("Social Media Profiles (comma separated)")
        with c2:
            start = st.date_input("Service Start Date", value=None)
            end = st.date_input("Service End Date", value=None)
            payment_status = st.selectbox("Payment Status", db.PAYMENT_STATUSES)
            total_payment = st.number_input("Total Payment", min_value=0.0, value=0.0, format="%.2f")
            remaining_payment = st.number_input("Remaining Payment", min_value=0.0, value=0.0, format="%.2f")
            payment_reminder = st.date_input("Payment Reminder Date", value=None)
            domain_renewal = st.date_input("Domain Renewal Date", value=None)
            hosting_renewal = st.date_input("Hosting Renewal Date", value=None)
        remarks = st.text_area("Remarks")
        submitted = st.form_submit_button("Add Client")
        if submitted:
            auth.require_admin()
            if not name.strip():
                st.error("Name is required.")
            else:
                db.add_client({
                    "name": name.strip(), "phone": phone, "email": email, "company": company,
                    "gmb_profile": gmb, "website": website, "domain": domain, "hosting": hosting,
                    "social_profiles": socials, "service_start_date": utils.parse_date(start),
                    "service_end_date": utils.parse_date(end), "payment_status": payment_status,
                    "total_payment": total_payment, "remaining_payment": remaining_payment,
                    "payment_reminder_date": utils.parse_date(payment_reminder),
                    "domain_renewal_date": utils.parse_date(domain_renewal),
                    "hosting_renewal_date": utils.parse_date(hosting_renewal),
                    "remarks": remarks,
                })
                st.success(f"Client '{name}' added successfully.")


# ---------------------------------------------------------------------------
# FOLLOW-UPS
# ---------------------------------------------------------------------------

def page_followups():
    st.title("📅 Follow-ups")
    leads_df = db.get_leads_df()
    prospects_df = db.get_prospects_df()

    items = []
    for _, r in leads_df.iterrows():
        b = utils.followup_bucket(r.get("next_followup_date"))
        if b != "No date":
            items.append({"type": "lead", "id": int(r["id"]), "name": r["name"], "phone": r.get("mobile"),
                          "date": r.get("next_followup_date"), "remarks": r.get("remarks"), "bucket": b})
    for _, r in prospects_df.iterrows():
        b = utils.followup_bucket(r.get("followup_date"))
        if b != "No date":
            items.append({"type": "prospect", "id": int(r["id"]), "name": r["name"], "phone": r.get("phone"),
                          "date": r.get("followup_date"), "remarks": r.get("notes"), "bucket": b})

    tabs = st.tabs(["🔴 Overdue", "🟡 Today", "🟢 Tomorrow", "🔵 Upcoming"])
    for tab, bucket in zip(tabs, ["Overdue", "Today", "Tomorrow", "Upcoming"]):
        with tab:
            bucket_items = [i for i in items if i["bucket"] == bucket]
            if not bucket_items:
                st.info(f"No {bucket.lower()} follow-ups.")
                continue
            bucket_items.sort(key=lambda i: i["date"])
            for item in bucket_items:
                key_base = f"{item['type']}_{item['id']}"
                with st.container():
                    st.markdown(
                        f'<div class="sv-card"><b>{utils.safe_str(item["name"])}</b> '
                        f'<span class="sv-muted">({item["type"].title()} #{item["id"]})</span><br>'
                        f'📞 {utils.safe_str(item["phone"])} &nbsp;|&nbsp; 📆 {utils.safe_str(item["date"])}<br>'
                        f'<span class="sv-muted">{utils.safe_str(item["remarks"], "No remarks")}</span></div>',
                        unsafe_allow_html=True,
                    )
                    if auth.can_edit():
                        c1, c2, c3 = st.columns([1, 1.4, 2])
                        with c1:
                            if st.button("✅ Mark Completed", key=f"complete_{key_base}"):
                                auth.require_admin()
                                if item["type"] == "lead":
                                    db.update_lead_followup(item["id"], None)
                                else:
                                    db.update_prospect_followup(item["id"], None)
                                st.success("Marked as completed.")
                                st.rerun()
                        with c2:
                            new_date = st.date_input("Reschedule to", value=None, key=f"resched_date_{key_base}",
                                                      label_visibility="collapsed")
                            if st.button("🔁 Reschedule", key=f"resched_btn_{key_base}"):
                                auth.require_admin()
                                if new_date:
                                    iso = utils.parse_date(new_date)
                                    if item["type"] == "lead":
                                        db.update_lead_followup(item["id"], iso)
                                    else:
                                        db.update_prospect_followup(item["id"], iso)
                                    st.success("Follow-up rescheduled.")
                                    st.rerun()
                                else:
                                    st.warning("Pick a date first.")
                        with c3:
                            note = st.text_input("Add note", key=f"note_{key_base}", label_visibility="collapsed",
                                                  placeholder="Add a follow-up note…")
                            if st.button("📝 Save Note", key=f"note_btn_{key_base}"):
                                auth.require_admin()
                                if item["type"] == "lead":
                                    db.update_lead_followup(item["id"], item["date"], note)
                                else:
                                    db.update_prospect_followup(item["id"], item["date"], note)
                                st.success("Note saved.")
                                st.rerun()


# ---------------------------------------------------------------------------
# REMINDERS
# ---------------------------------------------------------------------------

def page_reminders():
    st.title("🔔 Reminders")

    clients_df = db.get_clients_df()
    reminders_df = db.get_reminders_df()

    if auth.can_edit():
        st.markdown('<div class="sv-section-title">Add a Reminder</div>', unsafe_allow_html=True)
        with st.form("add_reminder_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                rtype = st.selectbox("Reminder Type", db.REMINDER_TYPES)
            with c2:
                client_options = [None] + clients_df["id"].tolist() if not clients_df.empty else [None]
                client_id = st.selectbox(
                    "Link to Client (optional)", client_options,
                    format_func=lambda x: "— none —" if x is None else f"{x} - {clients_df.loc[clients_df['id'] == x, 'name'].values[0]}",
                )
            with c3:
                rdate = st.date_input("Reminder Date")
            title = st.text_input("Title", placeholder="e.g. Renew hosting for ABC Traders")
            notes = st.text_area("Notes")
            submitted = st.form_submit_button("Add Reminder")
            if submitted:
                auth.require_admin()
                if not title.strip():
                    st.error("Title is required.")
                else:
                    db.add_reminder({
                        "client_id": client_id, "reminder_type": rtype, "title": title,
                        "reminder_date": utils.parse_date(rdate), "notes": notes,
                    })
                    st.success("Reminder added.")
                    st.rerun()

    st.markdown('<div class="sv-section-title">All Reminders</div>', unsafe_allow_html=True)

    # Merge client-level auto reminders (payment/domain/hosting/service) as read-only rows
    auto_rows = []
    if not clients_df.empty:
        mapping = [
            ("payment_reminder_date", "Payment Reminder"),
            ("domain_renewal_date", "Domain Renewal"),
            ("hosting_renewal_date", "Hosting Renewal"),
            ("service_end_date", "Service Renewal"),
        ]
        for _, r in clients_df.iterrows():
            for col, label in mapping:
                val = r.get(col)
                b = utils.followup_bucket(val)
                if b != "No date":
                    auto_rows.append({
                        "id": None, "reminder_type": label, "title": f"{label} — {r['name']}",
                        "client_name": r["name"], "reminder_date": val, "completed": 0, "bucket": b,
                        "source": "client record",
                    })

    manual_rows = []
    if not reminders_df.empty:
        for _, r in reminders_df.iterrows():
            b = utils.followup_bucket(r["reminder_date"])
            manual_rows.append({
                "id": int(r["id"]), "reminder_type": r["reminder_type"], "title": r["title"],
                "client_name": r.get("client_name"), "reminder_date": r["reminder_date"],
                "completed": r["completed"], "bucket": b if b != "No date" else "No date",
                "source": "manual",
            })

    all_rows = auto_rows + manual_rows
    if not all_rows:
        st.info("No reminders yet.")
        return

    combined = pd.DataFrame(all_rows)

    tabs = st.tabs(["🔴 Overdue", "🟡 Today", "🟢 Tomorrow", "🔵 Upcoming", "✅ Completed"])
    for tab, bucket in zip(tabs[:4], ["Overdue", "Today", "Tomorrow", "Upcoming"]):
        with tab:
            subset = combined[(combined["bucket"] == bucket) & (combined["completed"] == 0)]
            if subset.empty:
                st.info(f"No {bucket.lower()} reminders.")
                continue
            for _, r in subset.iterrows():
                c1, c2 = st.columns([4, 1])
                with c1:
                    st.markdown(
                        f'<div class="sv-card">{utils.badge(r["reminder_type"], "#6366f1")} '
                        f'<b>{utils.safe_str(r["title"])}</b><br>'
                        f'<span class="sv-muted">Client: {utils.safe_str(r["client_name"])} &nbsp;|&nbsp; '
                        f'Due: {utils.safe_str(r["reminder_date"])} &nbsp;|&nbsp; Source: {r["source"]}</span></div>',
                        unsafe_allow_html=True,
                    )
                with c2:
                    if r["source"] == "manual" and r["id"] is not None and auth.can_edit():
                        if st.button("✅ Done", key=f"rem_done_{int(r['id'])}"):
                            auth.require_admin()
                            db.mark_reminder_completed(int(r["id"]))
                            st.rerun()
                        if st.button("🗑️ Delete", key=f"rem_del_{int(r['id'])}"):
                            auth.require_admin()
                            db.delete_reminder(int(r["id"]))
                            st.rerun()
    with tabs[4]:
        done = combined[combined["completed"] == 1]
        if done.empty:
            st.info("No completed reminders yet.")
        else:
            render_table(done, columns=["reminder_type", "title", "client_name", "reminder_date"])


# ---------------------------------------------------------------------------
# SETTINGS / EXPORT
# ---------------------------------------------------------------------------

def page_settings():
    auth.require_admin()
    st.title("⚙️ Settings & Export")

    # Resolve the logged-in user locally instead of relying on the
    # module-level `user` global defined near the bottom of this file.
    # Reading it here makes this function self-contained and removes any
    # risk of a NameError if page_settings() is ever invoked (directly,
    # via a test, or via a future refactor) before that module-level
    # assignment has run.
    current_user = auth.current_user()

    leads_df = db.get_leads_df()
    prospects_df = db.get_prospects_df()
    clients_df = db.get_clients_df()

    st.markdown('<div class="sv-section-title">Export Data</div>', unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    with c1:
        st.download_button("⬇️ Leads (CSV)", leads_df.to_csv(index=False), "leads.csv", "text/csv",
                            use_container_width=True)
    with c2:
        st.download_button("⬇️ Prospects (CSV)", prospects_df.to_csv(index=False), "prospects.csv", "text/csv",
                            use_container_width=True)
    with c3:
        st.download_button("⬇️ Clients (CSV)", clients_df.to_csv(index=False), "clients.csv", "text/csv",
                            use_container_width=True)

    st.markdown("&nbsp;", unsafe_allow_html=True)
    excel_buffer = io.BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        leads_df.to_excel(writer, sheet_name="Leads", index=False)
        prospects_df.to_excel(writer, sheet_name="Prospects", index=False)
        clients_df.to_excel(writer, sheet_name="Clients", index=False)
    st.download_button(
        "⬇️ Download All Data (Excel Workbook)", excel_buffer.getvalue(),
        "sarvajnaya_export.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    # -----------------------------------------------------------------
    # CSV Upload / Import (Admin only - lives here, inside Settings, and
    # nowhere else in the app)
    # -----------------------------------------------------------------
    st.markdown('<div class="sv-section-title">CSV Upload</div>', unsafe_allow_html=True)
    st.caption(
        "Import records in bulk from a CSV file. Only columns matching the "
        "fields below are read - unrecognized columns are ignored, and "
        "missing columns are simply left blank."
    )

    import_tabs = st.tabs(["Leads", "Prospects", "Clients"])

    with import_tabs[0]:
        st.caption(
            "Recognized columns: name, mobile, email, company, source, "
            "assigned_to, status, date_added, next_followup_date, remarks."
        )
        leads_file = st.file_uploader("Upload Leads CSV", type=["csv"], key="import_leads_csv")
        if leads_file is not None and st.button("📥 Import Leads", key="import_leads_btn"):
            auth.require_admin()
            try:
                import_df = pd.read_csv(leads_file)
                imported, errors = 0, []
                for idx, row in import_df.iterrows():
                    row_data = row.to_dict()
                    try:
                        db.add_lead({
                            "name": utils.safe_str(row_data.get("name"), "").strip() or row_data.get("name"),
                            "mobile": row_data.get("mobile"),
                            "email": row_data.get("email"),
                            "company": row_data.get("company"),
                            "source": row_data.get("source"),
                            "assigned_to": row_data.get("assigned_to"),
                            "status": row_data.get("status") or "New",
                            "date_added": utils.parse_date(row_data.get("date_added")),
                            "next_followup_date": utils.parse_date(row_data.get("next_followup_date")),
                            "remarks": row_data.get("remarks"),
                        })
                        imported += 1
                    except Exception as row_err:
                        errors.append(f"Row {idx + 2}: {row_err}")
                if imported:
                    st.success(f"✅ Imported {imported} lead(s) successfully.")
                if errors:
                    st.error("Some rows could not be imported:\n" + "\n".join(errors))
                if imported:
                    st.rerun()
            except Exception as e:
                st.error(f"Failed to read CSV file: {e}")

    with import_tabs[1]:
        st.caption(
            "Recognized columns: name, phone, email, source, "
            "qualification_status, followup_date, notes, remarks, status, "
            "date_added."
        )
        prospects_file = st.file_uploader("Upload Prospects CSV", type=["csv"], key="import_prospects_csv")
        if prospects_file is not None and st.button("📥 Import Prospects", key="import_prospects_btn"):
            auth.require_admin()
            try:
                import_df = pd.read_csv(prospects_file)
                imported, errors = 0, []
                for idx, row in import_df.iterrows():
                    row_data = row.to_dict()
                    try:
                        db.add_prospect({
                            "name": row_data.get("name"),
                            "phone": row_data.get("phone"),
                            "email": row_data.get("email"),
                            "source": row_data.get("source"),
                            "qualification_status": row_data.get("qualification_status") or "New",
                            "followup_date": utils.parse_date(row_data.get("followup_date")),
                            "notes": row_data.get("notes"),
                            "remarks": row_data.get("remarks"),
                            "status": row_data.get("status") or "New",
                            "date_added": utils.parse_date(row_data.get("date_added")),
                        })
                        imported += 1
                    except Exception as row_err:
                        errors.append(f"Row {idx + 2}: {row_err}")
                if imported:
                    st.success(f"✅ Imported {imported} prospect(s) successfully.")
                if errors:
                    st.error("Some rows could not be imported:\n" + "\n".join(errors))
                if imported:
                    st.rerun()
            except Exception as e:
                st.error(f"Failed to read CSV file: {e}")

    with import_tabs[2]:
        st.caption(
            "Recognized columns: name, phone, email, company, gmb_profile, "
            "website, domain, hosting, social_profiles, service_start_date, "
            "service_end_date, payment_status, total_payment, "
            "remaining_payment, payment_reminder_date, domain_renewal_date, "
            "hosting_renewal_date, remarks, date_added."
        )
        clients_file = st.file_uploader("Upload Clients CSV", type=["csv"], key="import_clients_csv")
        if clients_file is not None and st.button("📥 Import Clients", key="import_clients_btn"):
            auth.require_admin()
            try:
                import_df = pd.read_csv(clients_file)
                imported, errors = 0, []
                for idx, row in import_df.iterrows():
                    row_data = row.to_dict()
                    try:
                        db.add_client({
                            "name": row_data.get("name"),
                            "phone": row_data.get("phone"),
                            "email": row_data.get("email"),
                            "company": row_data.get("company"),
                            "gmb_profile": row_data.get("gmb_profile"),
                            "website": row_data.get("website"),
                            "domain": row_data.get("domain"),
                            "hosting": row_data.get("hosting"),
                            "social_profiles": row_data.get("social_profiles"),
                            "service_start_date": utils.parse_date(row_data.get("service_start_date")),
                            "service_end_date": utils.parse_date(row_data.get("service_end_date")),
                            "payment_status": row_data.get("payment_status") or "Not Paid",
                            "total_payment": row_data.get("total_payment") or 0,
                            "remaining_payment": row_data.get("remaining_payment") or 0,
                            "payment_reminder_date": utils.parse_date(row_data.get("payment_reminder_date")),
                            "domain_renewal_date": utils.parse_date(row_data.get("domain_renewal_date")),
                            "hosting_renewal_date": utils.parse_date(row_data.get("hosting_renewal_date")),
                            "remarks": row_data.get("remarks"),
                            "date_added": utils.parse_date(row_data.get("date_added")),
                        })
                        imported += 1
                    except Exception as row_err:
                        errors.append(f"Row {idx + 2}: {row_err}")
                if imported:
                    st.success(f"✅ Imported {imported} client(s) successfully.")
                if errors:
                    st.error("Some rows could not be imported:\n" + "\n".join(errors))
                if imported:
                    st.rerun()
            except Exception as e:
                st.error(f"Failed to read CSV file: {e}")

    st.markdown('<div class="sv-section-title">Database Backup</div>', unsafe_allow_html=True)
    st.caption("Download a copy of the live SQLite database file for safekeeping.")
    try:
        with open(db.DB_FILE, "rb") as f:
            db_bytes = f.read()
        st.download_button(
            f"⬇️ Backup Database ({db.DB_FILE})", db_bytes,
            file_name=f"sarvajnaya_backup_{date.today().isoformat()}.db",
            mime="application/octet-stream",
        )
    except FileNotFoundError:
        st.info("Database file not found yet — add some data first.")

    st.markdown('<div class="sv-section-title">User Management</div>', unsafe_allow_html=True)
    st.caption("Create additional Admin or Employee logins, and enable/disable existing accounts.")

    with st.expander("➕ Add a new user", expanded=False):
        with st.form("add_user_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                new_username = st.text_input("Username", key="new_user_username")
                new_full_name = st.text_input("Full Name", key="new_user_full_name")
            with c2:
                new_password = st.text_input("Temporary Password", type="password", key="new_user_password")
                new_role = st.selectbox("Role", db.USER_ROLES, key="new_user_role")
            submitted = st.form_submit_button("Create User")
            if submitted:
                auth.require_admin()
                if not new_username.strip() or not new_password:
                    st.error("Username and password are required.")
                elif db.get_user_by_username(new_username.strip()):
                    st.error("That username already exists.")
                else:
                    db.create_user(
                        new_username.strip(), auth.hash_password(new_password),
                        new_full_name.strip() or new_username.strip(), new_role,
                    )
                    st.success(f"User '{new_username}' created successfully.")
                    st.rerun()

    users_df = db.get_users_df()
    if users_df.empty:
        st.info("No users found.")
    else:
        display_df = users_df.copy()
        display_df["is_active"] = display_df["is_active"].apply(lambda v: "Active" if v else "Disabled")
        render_table(
            display_df,
            columns=["id", "username", "full_name", "role", "is_active", "last_login"],
            badge_cols=["role", "is_active"],
        )
        active_admins = db.count_active_admins()
        for _, r in users_df.iterrows():
            uid = int(r["id"])
            is_self = bool(current_user and current_user["id"] == uid)
            is_only_active_admin = r["role"] == "Admin" and bool(r["is_active"]) and active_admins <= 1

            with st.container():
                st.markdown(
                    f'<div class="sv-card"><b>{utils.safe_str(r["username"])}</b> — '
                    f'{utils.safe_str(r["full_name"])} {"&nbsp;<span class=\'sv-muted\'>(you)</span>" if is_self else ""}'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                c1, c2, c3 = st.columns([1.2, 1.6, 1.6])

                # --- Activate / deactivate ---------------------------------
                with c1:
                    if bool(r["is_active"]):
                        disable_blocked = is_self or is_only_active_admin
                        if st.button("🚫 Disable", key=f"disable_user_{uid}", disabled=disable_blocked):
                            auth.require_admin()
                            db.set_user_active(uid, False)
                            st.success(f"'{r['username']}' disabled.")
                            st.rerun()
                        if is_self:
                            st.caption("Can't disable your own account.")
                        elif is_only_active_admin:
                            st.caption("Last active Admin — can't disable.")
                    else:
                        if st.button("✅ Enable", key=f"enable_user_{uid}"):
                            auth.require_admin()
                            db.set_user_active(uid, True)
                            st.success(f"'{r['username']}' enabled.")
                            st.rerun()

                # --- Change role ---------------------------------------------
                with c2:
                    role_blocked = is_self or is_only_active_admin
                    new_role = st.selectbox(
                        "Role", db.USER_ROLES,
                        index=db.USER_ROLES.index(r["role"]) if r["role"] in db.USER_ROLES else 0,
                        key=f"role_select_{uid}", label_visibility="collapsed", disabled=role_blocked,
                    )
                    if not role_blocked and new_role != r["role"]:
                        if st.button("🔄 Update Role", key=f"role_btn_{uid}"):
                            auth.require_admin()
                            db.update_user_role(uid, new_role)
                            st.success(f"'{r['username']}' is now {new_role}.")
                            st.rerun()
                    if is_self:
                        st.caption("Can't change your own role.")
                    elif is_only_active_admin:
                        st.caption("Last active Admin — can't change role.")

                # --- Reset password --------------------------------------
                with c3:
                    new_pw = st.text_input(
                        "New password", key=f"resetpw_{uid}", type="password",
                        label_visibility="collapsed", placeholder="Set new password",
                    )
                    if st.button("🔑 Reset Password", key=f"resetpw_btn_{uid}"):
                        auth.require_admin()
                        if not new_pw:
                            st.warning("Enter a new password first.")
                        elif len(new_pw) < 6:
                            st.warning("Password should be at least 6 characters.")
                        else:
                            db.update_user_password(uid, auth.hash_password(new_pw))
                            st.success(f"Password reset for '{r['username']}'.")
                            st.rerun()

    st.markdown('<div class="sv-section-title">About</div>', unsafe_allow_html=True)
    st.caption(
        "Sarvajnaya CRM — built with Streamlit, SQLite and Pandas. "
        "New columns are added automatically and safely when the app is upgraded; "
        "existing data is never deleted."
    )


# ---------------------------------------------------------------------------
# SIDEBAR NAVIGATION
# ---------------------------------------------------------------------------

PAGES = {
    "Dashboard": page_dashboard,
    "Leads": page_leads,
    "Prospects": page_prospects,
    "Clients": page_clients,
    "Follow-ups": page_followups,
    "Reminders": page_reminders,
    "Add Lead": page_add_lead,
    "Add Prospect": page_add_prospect,
    "Add Client": page_add_client,
    "Settings": page_settings,
}

PAGE_ICONS = {
    "Dashboard": "📊", "Leads": "🧲", "Prospects": "🎯", "Clients": "🏢",
    "Follow-ups": "📅", "Reminders": "🔔", "Add Lead": "➕", "Add Prospect": "➕",
    "Add Client": "➕", "Settings": "⚙️",
}

# Pages visible to every logged-in role vs. Admin-only pages. Employee/User
# accounts are read-only, so every page that lets you create or manage
# records/users is hidden from their navigation. This is a UX convenience
# only - the same restriction is enforced server-side via auth.require_admin()
# inside each of these pages/actions, so a User can't reach the write paths
# even by direct manipulation.
ADMIN_ONLY_PAGES = {"Add Lead", "Add Prospect", "Add Client", "Settings"}

user = auth.current_user()
visible_pages = [
    p for p in PAGES
    if p not in ADMIN_ONLY_PAGES or (user and user["role"] == "Admin")
]

with st.sidebar:
    st.markdown("## 🏛️ Sarvajnaya")
    st.caption("CRM Dashboard")

    if user:
        role_class = "sv-role-admin" if user["role"] == "Admin" else "sv-role-employee"
        st.markdown(
            f'<div class="sv-sidebar-user">'
            f'👤 <b>{utils.safe_str(user["full_name"])}</b><br>'
            f'<span class="sv-muted">@{utils.safe_str(user["username"])}</span><br>'
            f'<span class="sv-role-badge {role_class}">{utils.safe_str(user["role"])}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

    st.markdown("---")
    choice = st.radio(
        "Navigate",
        visible_pages,
        format_func=lambda p: f"{PAGE_ICONS[p]}  {p}",
        label_visibility="collapsed",
    )
    st.markdown("---")
    if st.button("🚪 Logout", key="sidebar_logout_btn", use_container_width=True):
        auth.logout()
        st.rerun()
    st.caption("Data stored locally in sarvajnaya.db")

PAGES[choice]()
