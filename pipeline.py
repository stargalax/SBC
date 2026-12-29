import os
import json
import sqlite3
import logging
import requests
from dotenv import load_dotenv
from llm_client import score_lead_with_retry
from openpyxl import Workbook, load_workbook

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

DB_PATH = "gtm_pipeline.db"
WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL")
SCORE_THRESHOLD = 75

import csv
from datetime import datetime

import feedparser

def ingest_from_rss(conn: sqlite3.Connection, feed_url: str = "https://www.eu-startups.com/feed/", limit: int = 5):
    logger.info(f"Fetching live signals from {feed_url}...")
    feed = feedparser.parse(feed_url)

    if feed.bozo:
        logger.warning(f"RSS feed warning: {feed.bozo_exception}")

    cur = conn.cursor()
    count = 0
    for entry in feed.entries[:limit]:
        title = entry.get("title", "Unknown").strip()
        if title.upper().startswith(("OPINION:", "PODCAST:", "INTERVIEW:")):
            logger.info(f"Skipping non-signal article: {title}")
            continue

        summary = entry.get("summary", "")[:400]  # keep prompt short & fast
        link = entry.get("link", "")

        # Use article link as a unique domain/key for deduplication
        cur.execute("""
            INSERT OR IGNORE INTO accounts (domain, company_name, country, employee_count)
            VALUES (?, ?, ?, ?)
        """, (link, title[:80], "Europe", None))

        cur.execute("SELECT id FROM accounts WHERE domain = ?", (link,))
        account_id = cur.fetchone()[0]

        cur.execute("""
            INSERT OR IGNORE INTO signals (account_id, signal_type, description, source_url)
            VALUES (?, ?, ?, ?)
        """, (account_id, "rss_news", f"{title} — {summary}", link))
        count += 1

    conn.commit()
    logger.info(f"Ingested and deduplicated {count} live RSS signals.")

def export_excel_report(conn: sqlite3.Connection, output_dir: str = "reports"):
    os.makedirs(output_dir, exist_ok=True)
    filename = os.path.join(output_dir, "hot_leads.xlsx")
    sheet_name = datetime.now().strftime("%Y-%m-%d")

    cur = conn.cursor()
    cur.execute("""
        SELECT
            a.company_name,
            a.domain,
            a.country,
            a.employee_count,
            s.signal_type,
            ls.compliance_fit,
            ls.urgency_score,
            ls.reason,
            COALESCE(wl.success, 0) AS webhook_sent,
            ls.scored_at
        FROM accounts a
        JOIN signals s ON a.id = s.account_id
        JOIN lead_scores ls ON a.id = ls.account_id
        LEFT JOIN webhook_logs wl ON a.id = wl.account_id AND wl.success = 1
        ORDER BY ls.urgency_score DESC
    """)
    rows = cur.fetchall()

    headers = [
        "Company", "Source URL", "Country", "Employees", "Signal Type",
        "Compliance Fit", "Urgency Score", "Why Now", "Webhook Sent", "Scored At"
    ]

    if os.path.exists(filename):
        wb = load_workbook(filename)
        if sheet_name in wb.sheetnames:
            # Replace today's tab if re-running on the same day
            del wb[sheet_name]
        ws = wb.create_sheet(title=sheet_name)
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = sheet_name

    ws.append(headers)
    for row in rows:
        ws.append(list(row))

    try:
        wb.save(filename)
        logger.info(f"Saved {len(rows)} leads to sheet '{sheet_name}' in {filename}")
    except PermissionError:
        logger.error(f"Could not save {filename} — close it in Excel and re-run!")

def init_db(conn: sqlite3.Connection):
    with open("schema.sql", "r") as f:
        conn.executescript(f.read())
    conn.commit()

def ingest_leads(conn: sqlite3.Connection, leads_file: str = "sample_leads.json"):
    with open(leads_file, "r") as f:
        leads = json.load(f)

    cur = conn.cursor()
    for lead in leads:
        cur.execute("""
            INSERT OR IGNORE INTO accounts (domain, company_name, country, employee_count)
            VALUES (?, ?, ?, ?)
        """, (lead["domain"], lead["company_name"], lead["country"], lead["employee_count"]))

        cur.execute("SELECT id FROM accounts WHERE domain = ?", (lead["domain"],))
        account_id = cur.fetchone()[0]

        cur.execute("""
            INSERT OR IGNORE INTO signals (account_id, signal_type, description, source_url)
            VALUES (?, ?, ?, ?)
        """, (account_id, lead["signal_type"], lead["description"], lead["source_url"]))

    conn.commit()
    logger.info(f"Ingested and deduplicated {len(leads)} leads.")

def score_unscored_accounts(conn: sqlite3.Connection):
    cur = conn.cursor()
    cur.execute("""
        SELECT a.id, a.company_name, a.domain, a.country, a.employee_count, s.signal_type, s.description
        FROM accounts a
        JOIN signals s ON a.id = s.account_id
        LEFT JOIN lead_scores ls ON a.id = ls.account_id
        WHERE ls.id IS NULL
    """)
    rows = cur.fetchall()

    for row in rows:
        account_id, name, domain, country, emp_count, sig_type, desc = row
        payload = {
            "company": name,
            "domain": domain,
            "country": country,
            "employees": emp_count,
            "signal_type": sig_type,
            "signal_description": desc,
        }
        try:
            result, provider = score_lead_with_retry(payload)
            cur.execute("""
                UPDATE accounts
                SET company_name = ?, country = ?
                WHERE id = ?
            """, (result.get("company_name", name), result.get("country", country), account_id))

            cur.execute("""
                INSERT OR REPLACE INTO lead_scores (account_id, compliance_fit, urgency_score, reason, provider_used)
                VALUES (?, ?, ?, ?, ?)
            """, (account_id, result["compliance_fit"], result["urgency_score"], result["reason"], provider))
        except Exception as e:
            logger.error(f"Failed to score {name}: {e}")

def dispatch_hot_leads(conn: sqlite3.Connection):
    if not WEBHOOK_URL:
        logger.warning("No ALERT_WEBHOOK_URL set. Skipping webhook dispatch.")
        return

    cur = conn.cursor()
    cur.execute("""
        SELECT a.id, a.company_name, a.domain, ls.compliance_fit, ls.urgency_score, ls.reason
        FROM accounts a
        JOIN lead_scores ls ON a.id = ls.account_id
        LEFT JOIN webhook_logs wl ON a.id = wl.account_id AND wl.success = 1
        WHERE ls.urgency_score >= ? AND wl.id IS NULL
    """, (SCORE_THRESHOLD,))
    hot_leads = cur.fetchall()

    for account_id, name, domain, fit, score, reason in hot_leads:
        alert_payload = {
            "text": f"🔥 Hot Lead: *{name}* ({domain})\nScore: {score}/100 | Fit: {fit}\nWhy now: {reason}"
        }
        try:
            resp = requests.post(WEBHOOK_URL, json=alert_payload, timeout=10)
            success = 200 <= resp.status_code < 300
            cur.execute("""
                INSERT INTO webhook_logs (account_id, status_code, success, error_message)
                VALUES (?, ?, ?, ?)
            """, (account_id, resp.status_code, success, None if success else resp.text))
            logger.info(f"Webhook sent for {name} (status {resp.status_code})")
        except Exception as e:
            cur.execute("""
                INSERT INTO webhook_logs (account_id, status_code, success, error_message)
                VALUES (?, NULL, 0, ?)
            """, (account_id, str(e)))
            logger.error(f"Webhook failed for {name}: {e}")
        conn.commit()

if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    try:
            init_db(conn)
            ingest_from_rss(conn, limit=5)
            score_unscored_accounts(conn)
            dispatch_hot_leads(conn)
            export_excel_report(conn)
    finally:
            conn.close()