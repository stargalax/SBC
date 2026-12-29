import json
import os
import sqlite3
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from groq import Groq
from pydantic import BaseModel

load_dotenv()

app = FastAPI(title="ABC ltd AI Sales Research & Outreach Agent")

# Allow local React (Vite) dev server to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "https://sbc-ruddy-theta.vercel.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# Points to backend/gtm_pipeline.db
DB_PATH = Path("gtm_pipeline.db")

# Tracks API usage & rate-limit headroom in memory
api_usage = {
    "requests_made": 0,
    "tokens_used": 0,
    "remaining_requests": None,
    "limit_requests": None,
    "remaining_tokens": None,
    "limit_tokens": None,
}

SYSTEM_PROMPT = """
You are an elite B2B Account Executive assistant for ABC ltd (automated ISO 27001, GDPR, TISAX, and SOC 2 compliance for European startups & SMBs).
Given a target company, domain, and optional signal/context, return ONLY valid JSON with these exact keys:
{
  "company_summary": "<1-2 crisp sentences on what the company likely does and why compliance matters to them>",
  "recommended_frameworks": ["ISO 27001", "GDPR"],
  "buying_triggers": ["<trigger 1>", "<trigger 2>"],
  "cold_email_subject": "<short, natural subject line under 6 words>",
  "cold_email_body": "<concise 75-100 word personalized cold email with a low-friction CTA>",
  "linkedin_dm": "<short, casual 2-3 sentence LinkedIn DM>"
}
"""


class ResearchRequest(BaseModel):
    company_name: str
    domain: str = ""
    signal_context: str = ""


@app.get("/")
def root():
    return {"message": "ABC ltd AI Sales Research API is running. Visit /docs to test."}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/leads")
def get_hot_leads(min_score: int = 0):
    if not DB_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Database not found at {DB_PATH}. Copy gtm_pipeline.db into backend/ or run pipeline.py."
        )

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT
            a.id,
            a.company_name,
            a.domain AS source_url,
            a.country,
            ls.compliance_fit,
            ls.urgency_score,
            ls.reason,
            ls.scored_at
        FROM accounts a
        JOIN lead_scores ls ON a.id = ls.account_id
        WHERE ls.urgency_score >= ?
        ORDER BY ls.urgency_score DESC
    """, (min_score,))
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return {"leads": rows}

@app.get("/api/usage")
def get_api_usage():
    return api_usage

@app.post("/api/research")
def generate_research(req: ResearchRequest):
    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(status_code=500, detail="GROQ_API_KEY is missing in backend/.env")

    prompt = (
        f"Company: {req.company_name}\n"
        f"Domain: {req.domain or 'N/A'}\n"
        f"Recent Signal / Context: {req.signal_context or 'European B2B startup scaling enterprise sales'}"
    )
    try:
        raw_response = client.chat.completions.with_raw_response.create(
            model="openai/gpt-oss-120b",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_completion_tokens=2000,
        )
        headers = raw_response.headers
        completion = raw_response.parse()

        # Update live usage stats
        api_usage["requests_made"] += 1
        if completion.usage:
            api_usage["tokens_used"] += completion.usage.total_tokens
        api_usage["remaining_requests"] = headers.get("x-ratelimit-remaining-requests")
        api_usage["limit_requests"] = headers.get("x-ratelimit-limit-requests")
        api_usage["remaining_tokens"] = headers.get("x-ratelimit-remaining-tokens")
        api_usage["limit_tokens"] = headers.get("x-ratelimit-limit-tokens")

        content = completion.choices[0].message.content.strip()
        if content.startswith("```"):
            content = content.strip("`").replace("json\n", "", 1).strip()
        return json.loads(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))