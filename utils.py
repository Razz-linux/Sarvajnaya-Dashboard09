"""
Sarvajnaya CRM - Shared UI/formatting helpers.
"""

from datetime import datetime, date, timedelta
import smtplib
from email.message import EmailMessage
import streamlit as st
from fpdf import FPDF
STATUS_COLORS = {
    "New": "#3b82f6",
    "Contacted": "#8b5cf6",
    "Qualified": "#06b6d4",
    "Follow-up": "#f59e0b",
    "Converted": "#22c55e",
    "Lost": "#ef4444",
    "Paid": "#22c55e",
    "Partial": "#f59e0b",
    "Not Paid": "#ef4444",
}


def parse_date(val):
    """Normalize any date-ish input (date, datetime, str, None) to an ISO
    'YYYY-MM-DD' string, or None."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    val = str(val).strip()
    if not val:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(val, fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(val).date().isoformat()
    except ValueError:
        return None


def to_date_obj(val):
    """Parse a stored ISO date string back into a python date, or None."""
    iso = parse_date(val)
    if not iso:
        return None
    try:
        return datetime.strptime(iso, "%Y-%m-%d").date()
    except ValueError:
        return None


def days_until(val):
    d = to_date_obj(val)
    if d is None:
        return None
    return (d - date.today()).days


def badge(text, color=None):
    if not text:
        text = "-"
    color = color or STATUS_COLORS.get(text, "#6b7280")
    return (
        f'<span style="background-color:{color}20;color:{color};'
        f'padding:3px 10px;border-radius:12px;font-size:0.82rem;font-weight:600;'
        f'border:1px solid {color}55;white-space:nowrap;">{text}</span>'
    )


def clickable_url(url):
    if not url or str(url).strip() in ("", "None", "nan"):
        return "-"
    url = str(url).strip()
    href = url if url.startswith(("http://", "https://")) else f"https://{url}"
    return f'<a href="{href}" target="_blank">{url}</a>'


def followup_bucket(val):
    """Classify a follow-up/reminder date as Overdue / Today / Tomorrow /
    Upcoming / (No date)."""
    d = to_date_obj(val)
    if d is None:
        return "No date"
    today = date.today()
    if d < today:
        return "Overdue"
    if d == today:
        return "Today"
    if d == today + timedelta(days=1):
        return "Tomorrow"
    return "Upcoming"


def safe_str(val, default="-"):
    if val is None:
        return default
    s = str(val).strip()
    if s in ("", "None", "nan", "NaT"):
        return default
    return s


def generate_lead_pdf(lead_data):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=16, style='B')
    pdf.cell(200, 10, txt="Lead Details", ln=True, align='C')
    pdf.ln(10)
    
    pdf.set_font("Arial", size=12)
    pdf.cell(200, 10, txt=f"Name: {safe_str(lead_data.get('name'))}", ln=True)
    pdf.cell(200, 10, txt=f"Mobile: {safe_str(lead_data.get('mobile'))}", ln=True)
    pdf.cell(200, 10, txt=f"Email: {safe_str(lead_data.get('email'))}", ln=True)
    pdf.cell(200, 10, txt=f"Company: {safe_str(lead_data.get('company'))}", ln=True)
    pdf.cell(200, 10, txt=f"Source: {safe_str(lead_data.get('source'))}", ln=True)
    pdf.cell(200, 10, txt=f"Status: {safe_str(lead_data.get('status'))}", ln=True)
    pdf.cell(200, 10, txt=f"Assigned To: {safe_str(lead_data.get('assigned_to'))}", ln=True)
    pdf.cell(200, 10, txt=f"Added: {safe_str(lead_data.get('date_added'))}", ln=True)
    pdf.cell(200, 10, txt=f"Next Follow-up: {safe_str(lead_data.get('next_followup_date'))}", ln=True)
    
    remarks = safe_str(lead_data.get('remarks'), "")
    if remarks and remarks != "-":
        pdf.ln(5)
        pdf.multi_cell(0, 10, txt=f"Remarks: {remarks}")
        
    return pdf.output()


def send_pdf_email(to_email, pdf_bytes, lead_name):
    # Try to get credentials from st.secrets, otherwise return an error message
    try:
        smtp_server = st.secrets["smtp"]["server"]
        smtp_port = st.secrets["smtp"]["port"]
        smtp_user = st.secrets["smtp"]["user"]
        smtp_password = st.secrets["smtp"]["password"]
    except Exception:
        return False, "SMTP configuration not found in st.secrets. Please configure it to send emails."
        
    msg = EmailMessage()
    msg['Subject'] = f'Lead Details: {lead_name}'
    msg['From'] = smtp_user
    msg['To'] = to_email
    msg.set_content(f"Hello,\n\nPlease find the details for the lead '{lead_name}' attached.\n\nBest regards,\nSarvajnaya CRM")
    
    msg.add_attachment(pdf_bytes, maintype='application', subtype='pdf', filename=f'lead_{lead_name}.pdf')
    
    try:
        with smtplib.SMTP_SSL(smtp_server, smtp_port) as server:
            server.login(smtp_user, smtp_password)
            server.send_message(msg)
        return True, "Email sent successfully!"
    except Exception as e:
        return False, f"Failed to send email: {e}"
