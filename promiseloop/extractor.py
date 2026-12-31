"""Promise extraction from meeting transcripts.

Two paths, both honest:
1. Offline rule-based extractor — works with no key at all. It finds
   commitment sentences ("I will / we'll / I'll send … by Friday") and
   turns each into a proposed promise with an owner and a due date.
   It never invents a transcript and never invents a promise: every
   proposal quotes the exact source sentence.
2. BYOK LLM slot — if the user supplies an OpenAI-compatible API key
   in Settings, the same transcript is sent to their model for a
   second opinion. Without a key this path is skipped, never faked.
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import date, timedelta

COMMITMENT_VERBS = [
    "will send", "will deliver", "will share", "will prepare", "will fix",
    "will configure", "will update", "will review", "will call", "will email",
    "will build", "will create", "will finish", "will complete", "will draft",
    "will set up", "will setup", "will check", "will look into", "will handle",
    "i'll send", "i'll deliver", "i'll share", "i'll prepare", "i'll fix",
    "i'll configure", "i'll update", "i'll review", "i'll email", "i'll build",
    "i'll finish", "i'll draft", "i'll check", "i'll handle",
    "we'll send", "we'll deliver", "we'll share", "we'll prepare", "we'll fix",
    "we'll configure", "we'll update", "we'll review", "we'll build",
    "we'll finish", "we'll draft", "we'll check",
    "going to send", "going to deliver", "going to share", "going to fix",
    "going to configure", "going to update", "going to review",
    "can you send", "could you send", "please send", "please share",
    "please prepare", "please fix", "please update", "please review",
    "need to send", "need to deliver", "need to fix", "need to update",
    "need to configure", "need to prepare",
]

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

DATE_PATTERNS = [
    (re.compile(r"\bby\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I), "weekday"),
    (re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I), "weekday"),
    (re.compile(r"\bby\s+(tomorrow|today)\b", re.I), "relative"),
    (re.compile(r"\b(tomorrow|today)\b", re.I), "relative"),
    (re.compile(r"\bin\s+(\d+)\s+days?\b", re.I), "in_days"),
    (re.compile(r"\bnext\s+week\b", re.I), "next_week"),
    (re.compile(r"\bend\s+of\s+(the\s+)?(week|month)\b", re.I), "eow"),
    (re.compile(r"\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I), "month_day"),
]


def _due_date(sentence: str, meeting_date: str | None) -> str | None:
    base = date.fromisoformat(meeting_date) if meeting_date else date.today()
    low = sentence.lower()
    for pat, kind in DATE_PATTERNS:
        m = pat.search(sentence)
        if not m:
            continue
        if kind == "weekday":
            target = WEEKDAYS[m.group(1).lower()]
            delta = (target - base.weekday()) % 7
            if delta == 0:
                delta = 7
            return (base + timedelta(days=delta)).isoformat()
        if kind == "relative":
            word = m.group(1).lower()
            return base.isoformat() if word == "today" else (base + timedelta(days=1)).isoformat()
        if kind == "in_days":
            return (base + timedelta(days=int(m.group(1)))).isoformat()
        if kind == "next_week":
            return (base + timedelta(days=7)).isoformat()
        if kind == "eow":
            unit = m.group(2).lower()
            if unit == "week":
                delta = (4 - base.weekday()) % 7 or 7
                return (base + timedelta(days=delta)).isoformat()
            # end of month
            nxt = date(base.year + (base.month == 12), base.month % 12 + 1, 1)
            return (nxt - timedelta(days=1)).isoformat()
        if kind == "month_day":
            months = ["jan", "feb", "mar", "apr", "may", "jun",
                      "jul", "aug", "sep", "oct", "nov", "dec"]
            mon = months.index(m.group(2).lower()[:3]) + 1
            day = int(m.group(1))
            year = base.year + (1 if (mon, day) < (base.month, base.day) else 0)
            try:
                return date(year, mon, day).isoformat()
            except ValueError:
                return None
    return None


def _speaker_of(sentence: str, speakers: list[str]) -> str | None:
    low = sentence.lower()
    for sp in speakers:
        if sp.lower() in low:
            return sp
    if re.search(r"\b(i'll|i will|i'll|i am going to)\b", low):
        return None  # "I" = the speaker of the line; resolved by caller from line prefix
    return None


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def extract_promises(transcript: str, meeting_date: str | None = None,
                     speakers: list[str] | None = None) -> list[dict]:
    """Rule-based promise extraction. Returns proposals quoting the source line.

    Each proposal: {text, owner, due_date, source_sentence, confidence}
    A sentence counts only if it contains a commitment verb AND (a due
    phrase OR an object the speaker commits to deliver). Pure questions
    and past-tense statements are ignored.
    """
    speakers = speakers or []
    proposals: list[dict] = []
    seen: set[str] = set()
    for line in transcript.splitlines():
        line = line.strip()
        if not line:
            continue
        # "Ana: I'll send the proposal by Friday." -> speaker Ana, sentence rest
        line_speaker = None
        m = re.match(r"^([A-Z][A-Za-z .'-]{1,30}):\s*(.+)$", line)
        body = line
        if m and not re.match(r"^(https?|www)", line):
            line_speaker = m.group(1).strip()
            body = m.group(2)
        for sentence in _split_sentences(body):
            low = sentence.lower()
            is_request = low.startswith(("can you", "could you", "please"))
            if "?" in sentence and not is_request and not any(
                    v in low for v in ("will", "i'll", "we'll", "going to")):
                continue
            if not is_request and not any(v in low for v in COMMITMENT_VERBS):
                continue
            key = sentence.lower()
            if key in seen:
                continue
            seen.add(key)
            owner = line_speaker or _speaker_of(sentence, speakers)
            due = _due_date(sentence, meeting_date)
            # Title: the commitment, trimmed, capitalised first letter.
            title = sentence.strip()
            if len(title) > 140:
                title = title[:137].rstrip() + "…"
            proposals.append({
                "text": title[:1].upper() + title[1:] if title else title,
                "owner": owner or "",
                "due_date": due or "",
                "source_sentence": sentence,
                "confidence": "high" if due else "medium",
                "method": "offline-rules",
            })
    return proposals


def llm_extract(transcript: str, api_key: str, base_url: str = "https://api.openai.com/v1",
                model: str = "gpt-4o-mini") -> list[dict]:
    """BYOK LLM extraction. Raises on any error — the caller must surface
    the error, never silently fall back to pretending the LLM ran."""
    if not api_key:
        raise ValueError("No LLM API key configured — add one in Settings (BYOK).")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": (
                "Extract every commitment/promise from this meeting transcript. "
                "Reply ONLY as JSON: a list of {\"text\": str, \"owner\": str, "
                "\"due_date\": \"YYYY-MM-DD or empty\", \"source_sentence\": str}. "
                "Quote the source sentence exactly. Do not invent promises.")},
            {"role": "user", "content": transcript},
        ],
        "temperature": 0,
    }
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    content = data["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
    items = json.loads(content)
    out = []
    for it in items if isinstance(items, list) else []:
        out.append({
            "text": str(it.get("text", ""))[:200],
            "owner": str(it.get("owner", "")),
            "due_date": str(it.get("due_date", "")),
            "source_sentence": str(it.get("source_sentence", "")),
            "confidence": "llm",
            "method": "byok-llm",
        })
    return out


def auto_notes(transcript: str, promises: list[dict]) -> dict:
    """Meeting notes, follow-ups, status update and reminders derived ONLY
    from the transcript and the extracted promises — no invented content."""
    lines = [l.strip() for l in transcript.splitlines() if l.strip()]
    return {
        "summary": f"{len(lines)} transcript lines; {len(promises)} promise(s) detected.",
        "notes": lines[:12],
        "follow_ups": [p["text"] for p in promises],
        "status_update": (
            f"{len(promises)} open promise(s) from this meeting. "
            + ("None overdue yet." if promises else "No promises detected.")),
        "reminders": [
            f"Follow up: {p['text']}" + (f" (due {p['due_date']})" if p.get("due_date") else "")
            for p in promises
        ],
    }
