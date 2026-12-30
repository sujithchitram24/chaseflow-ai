"""
Inbound Reply Parser & Update Suggester (Bonus Feature) for ChaseFlow AI.

Given a pasted reply email from a consultant/agency/internal teammate,
detects which Item ID(s) it references, classifies the intent
(Received / New ETA / Blocked / Need Clarification), extracts any promised
date, and proposes a one-click Register update for human approval.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional


MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def _extract_promised_date(text: str, ref_year: int = 2026) -> Optional[str]:
    # ISO date
    m_iso = re.search(r"(202\d-\d{2}-\d{2})", text)
    if m_iso:
        return m_iso.group(1)
    # Month DD(, YYYY)
    m = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(202\d))?",
        text,
        re.IGNORECASE,
    )
    if m:
        month = MONTH_MAP[m.group(1).lower()]
        day = int(m.group(2))
        year = int(m.group(3)) if m.group(3) else (2027 if month < 6 else ref_year)
        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


def parse_reply(reply_text: str, items: List[Dict[str, Any]], today_iso: str) -> Dict[str, Any]:
    text = (reply_text or "").strip()
    if not text:
        return {"error": "Paste a reply email to analyze."}

    low = text.lower()
    matched_items: List[Dict[str, Any]] = []

    # 1. Explicit Item ID match
    explicit_ids = set(re.findall(r"OI-\d+", text.upper()))
    for it in items:
        if it["item_id"].upper() in explicit_ids:
            matched_items.append(it)

    # 2. Fuzzy keyword match on item title / project / sender name if no explicit ID
    if not matched_items:
        best_score = 0
        best_item = None
        for it in items:
            if not it.get("is_open"):
                continue
            score = 0
            words = [w for w in re.findall(r"[a-z]{4,}", it["item"].lower()) if w not in ("with", "from", "plan", "update", "response", "town")]
            for w in words:
                if w in low:
                    score += 2
            if it["owed_by"].lower() in low or it["owed_by"].split()[0].lower() in low:
                score += 1
            if it["project"].lower() in low:
                score += 2
            if score > best_score:
                best_score = score
                best_item = it
        if best_item and best_score >= 2:
            matched_items.append(best_item)

    # 3. Classify intent
    received_kw = ["attached", "uploaded", "sent over", "please find", "here is", "completed", "submitted", "signed off", "ready now", "link below"]
    delay_kw = ["delay", "delayed", "push", "pushed", "next week", "will have", "by ", "eta", "deliver", "revised date", "waiting on lab", "shortly"]
    cancel_kw = ["no longer needed", "cancel", "out of scope", "removed from scope"]

    is_received = any(k in low for k in received_kw)
    is_cancel = any(k in low for k in cancel_kw)
    is_delay = any(k in low for k in delay_kw)
    promised_date = _extract_promised_date(text)

    if is_cancel:
        intent = "Suggest Cancel"
        suggested_status = "Cancelled"
        confidence = "High"
        rationale = "Reply indicates the item is out of scope or no longer required."
    elif is_received:
        intent = "Mark Received"
        suggested_status = "Received"
        confidence = "High" if matched_items else "Medium"
        rationale = "Reply indicates deliverable is attached, uploaded, or submitted."
    elif is_delay or promised_date:
        intent = "Update ETA / Note"
        suggested_status = "Open"
        confidence = "High" if promised_date else "Medium"
        rationale = (
            f"Reply gives a new expected date ({promised_date}) without delivering yet."
            if promised_date
            else "Reply mentions a delay or upcoming delivery without attaching the file."
        )
    else:
        intent = "Needs Review"
        suggested_status = "Open"
        confidence = "Low"
        rationale = "Intent is ambiguous — please review manually before updating the register."

    suggested_note = f"Reply ({today_iso}): " + (
        f"Promised for {promised_date}. " if promised_date else ""
    ) + text[:140].replace("\n", " ").strip()

    return {
        "intent": intent,
        "confidence": confidence,
        "rationale": rationale,
        "suggested_status": suggested_status,
        "suggested_date_received": today_iso if suggested_status == "Received" else None,
        "promised_date": promised_date,
        "suggested_note": suggested_note,
        "matched_items": [
            {
                "item_id": m["item_id"],
                "project": m["project"],
                "item": m["item"],
                "owed_by": m["owed_by"],
                "current_stage": m["stage"],
            }
            for m in matched_items
        ],
    }
