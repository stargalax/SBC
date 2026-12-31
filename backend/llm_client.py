import os
import json
import time
import logging
import requests
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """

You are a GTM data enrichment assistant for ABC ltd (automated ISO 27001, GDPR, TISAX, and SOC 2 compliance for European SMBs).
Analyze the company/news signal and return ONLY valid JSON with these exact keys:
{
  "company_name": "<short clean company name, e.g. 'MotorK' or 'Ray Systems', or 'General Industry' if no single company>",
  "country": "<country mentioned, e.g. 'Italy', 'UK', 'Spain', or 'Europe'>",
  "compliance_fit": "ISO 27001 | GDPR | TISAX | SOC 2",
  "urgency_score": <integer 1-100>,
  "reason": "<one crisp sentence explaining why they need compliance now>"
}
"""

def _extract_json(text: str) -> dict:
    cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(cleaned)

def _call_gemini(prompt: str) -> str:
    from google import genai
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=f"{SYSTEM_PROMPT}\n\n{prompt}"
    )
    return response.text

def _call_groq(prompt: str) -> str:
    from groq import Groq
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    completion = client.chat.completions.create(
        model="openai/gpt-oss-120b",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt}
        ],
        timeout=60.0,
        max_retries=1,
        temperature=0.1,
        max_completion_tokens=500,
        stream=False
    )
    return completion.choices[0].message.content

def _call_anthropic(prompt: str) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    msg = client.messages.create(
        model="claude-3-5-haiku-latest",
        max_tokens=300,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}]
    )
    return msg.content[0].text

def score_lead_with_retry(company_info: dict, max_retries: int = 3) -> tuple[dict, str]:
    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    prompt = json.dumps(company_info)

    providers = {
        "gemini": _call_gemini,
        "groq": _call_groq,
        "anthropic": _call_anthropic,
    }
    if provider not in providers:
        raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")

    for attempt in range(1, max_retries + 1):
        try:
            raw_text = providers[provider](prompt)
            return _extract_json(raw_text), provider
        except Exception as e:
            wait = 2 ** attempt  # Exponential backoff
            logger.warning(f"[{provider}] Attempt {attempt}/{max_retries} failed: {e}. Retrying in {wait}s...")
            if attempt == max_retries:
                raise
            time.sleep(wait)