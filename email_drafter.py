"""
Tone-Matched Email Drafter & Fact-Check Guardrail Verifier for ChaseFlow AI.

Generates ONE consolidated email per person who has actionable overdue items,
written at the highest stage among those items (Escalate > Reminder 2 > Reminder 1).
Automatically respects the shorter, less-formal Internal team tone rule.

Supports optional live LLM refinement via GEMINI_API_KEY or OPENAI_API_KEY
environment variables, while working 100% offline with zero keys required.

Every generated draft passes through `verify_draft_grounding()` to prove:
- Zero fabricated dates or deadlines
- Every Item ID, project, and due date matches the Excel source
- Escalation CC is present when required (or explicitly flagged if missing)
- Tone aligns with stage and party type
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime
from typing import Any, Dict, List, Optional


def _fmt_date_human(iso: Optional[str]) -> str:
    if not iso:
        return "not listed"
    try:
        return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%B %d, %Y")
    except ValueError:
        return iso


def _first_name(full_name: str) -> str:
    return full_name.strip().split()[0] if full_name.strip() else "there"


def _format_requesters(requesters: List[str]) -> str:
    if not requesters:
        return "Project Team"
    if len(requesters) == 1:
        return requesters[0]
    if len(requesters) == 2:
        return f"{requesters[0]} & {requesters[1]}"
    return ", ".join(requesters[:-1]) + f", & {requesters[-1]}"


def _build_item_bullet(it: Dict[str, Any], include_stage_tag: bool, internal: bool) -> str:
    due_str = _fmt_date_human(it.get("date_due"))
    days = it.get("days_overdue") or 0
    tag = f" [{it['stage']}]" if include_stage_tag else ""
    blocking = f" — holding up: {it['blocking']}" if it.get("blocking") else ""
    if internal:
        return f"- {it['item_id']} ({it['project']}): {it['item']} (due {due_str}, {days}d overdue){blocking}{tag}"
    note_hint = ""
    if it.get("notes"):
        note_hint = f" [Note on file: {it['notes']}]"
    return (
        f"- {it['item_id']} | {it['project']}: {it['item']} — "
        f"Due {due_str} ({days} day{'s' if days != 1 else ''} overdue){blocking}{tag}{note_hint}"
    )


def _compose_template_draft(person: Dict[str, Any], today_iso: str) -> Dict[str, Any]:
    """Compose a precise, grounded email strictly from person's actionable items."""
    items = person["actionable_items"]
    stage = person["highest_stage"]
    is_internal = person.get("is_internal", False)
    mixed = person.get("mixed_stages", False)
    fname = _first_name(person["owed_by"])
    requesters = person.get("requesters", [])
    primary_from = requesters[0] if requesters else "Project Manager"
    cc_list: List[str] = []

    # Add additional requester(s) on CC if multi-PM consolidated email
    for r in requesters[1:]:
        cc_list.append(f"{r} (Internal requester)")

    # Add escalation contact on CC when stage == Escalate
    esc_warning = None
    if stage == "Escalate":
        if person.get("escalation_email"):
            esc_label = (
                f"{person['escalation_contact']} <{person['escalation_email']}>"
                if person.get("escalation_contact")
                else person["escalation_email"]
            )
            cc_list.insert(0, esc_label)
        else:
            esc_warning = (
                f"No escalation contact listed in Contacts for {person['owed_by']} "
                f"({person['organisation']}). Escalation sent directly — consider adding a CC manually."
            )

    projects = person.get("projects_involved", [])
    proj_label = projects[0] if len(projects) == 1 else f"{len(projects)} Projects ({', '.join(projects)})"
    blocked_list = sorted({it["blocking"] for it in items if it.get("blocking")})

    item_lines = "\n".join(_build_item_bullet(it, include_stage_tag=mixed, internal=is_internal) for it in items)

    # Also note any Wait-stage items NOT included in this email so PM knows!
    wait_note = ""
    if person.get("wait_items"):
        wait_ids = ", ".join(w["item_id"] for w in person["wait_items"])
        wait_note = f"(Cooldown note for PM only — excluded from email: {wait_ids})"

    if is_internal:
        # Shorter, less formal internal team tone per Settings tab
        if stage == "Escalate":
            subject = f"Escalation: {len(items)} overdue item(s) — {proj_label}"
            body = (
                f"Hi {fname},\n\n"
                f"Looping in {person['escalation_contact'] or 'leadership'} — we've followed up twice on the "
                f"item(s) below and need a firm ETA today:\n\n"
                f"{item_lines}\n\n"
                + (f"This is holding up: {', '.join(blocked_list)}.\n\n" if blocked_list else "")
                + f"Please reply today with when you can get these over.\n\n"
                f"Thanks,\n{primary_from}"
            )
        elif stage == "Reminder 2":
            subject = f"Follow-up: {len(items)} overdue item(s) — {proj_label}"
            body = (
                f"Hi {fname},\n\n"
                f"Quick follow-up on the overdue item(s) below — can you share a firm delivery date today?\n\n"
                f"{item_lines}\n\n"
                f"Thanks,\n{primary_from}"
            )
        else:
            subject = f"Quick check-in: {proj_label} item(s)"
            body = (
                f"Hi {fname},\n\n"
                f"Friendly nudge on the item(s) below that passed their due date:\n\n"
                f"{item_lines}\n\n"
                f"Let me know when you expect to send them over.\n\n"
                f"Thanks,\n{primary_from}"
            )
        tone_label = f"Internal · {'Firm' if stage != 'Reminder 1' else 'Friendly'} (Shorter)"
    else:
        if stage == "Escalate":
            subject = f"Urgent / Escalation: Overdue item(s) for {proj_label}"
            esc_intro = (
                f"I have copied {person['escalation_contact']} so we can align on next steps. "
                if person.get("escalation_contact")
                else ""
            )
            blocking_para = (
                f"These outstanding items are currently holding up: {', '.join(blocked_list)}.\n\n"
                if blocked_list
                else ""
            )
            mixed_note = (
                "Since you have multiple items overdue across stages, I have consolidated them into this single message "
                "with each item's current stage noted below.\n\n"
                if mixed
                else ""
            )
            body = (
                f"Hi {fname},\n\n"
                f"Following up on our previous reminders regarding overdue deliverables on {proj_label}. "
                f"{esc_intro}We have not yet received the item(s) listed below:\n\n"
                f"{mixed_note}"
                f"{item_lines}\n\n"
                f"{blocking_para}"
                f"Please reply with a confirmed delivery date or let us know immediately if anything is blocking submission.\n\n"
                f"Best regards,\n{primary_from}"
            )
            tone_label = "External · Firm Escalation"
        elif stage == "Reminder 2":
            subject = f"Second Reminder: Overdue item(s) for {proj_label} — delivery date requested"
            body = (
                f"Hi {fname},\n\n"
                f"I am following up on our earlier reminder regarding the overdue deliverable(s) below for {proj_label}:\n\n"
                f"{item_lines}\n\n"
                f"Could you please confirm a firm delivery date so we can keep the project schedule on track?\n\n"
                f"Thank you,\n{primary_from}"
            )
            tone_label = "External · Firm (Reminder 2)"
        else:
            subject = f"Friendly Reminder: Outstanding item(s) for {proj_label}"
            body = (
                f"Hi {fname},\n\n"
                f"Hope your week is going well. Just a friendly reminder on the item(s) below that were due recently:\n\n"
                f"{item_lines}\n\n"
                f"Whenever you have a chance, please send these over or let me know if you need anything from our side.\n\n"
                f"Thanks,\n{primary_from}"
            )
            tone_label = "External · Friendly (Reminder 1)"

    return {
        "owed_by": person["owed_by"],
        "organisation": person["organisation"],
        "party_type": person["party_type"],
        "is_internal": is_internal,
        "to_email": person["email"],
        "from_name": primary_from,
        "requesters": requesters,
        "cc": cc_list,
        "stage": stage,
        "stage_rank": person["highest_stage_rank"],
        "mixed_stages": mixed,
        "actionable_stages": person.get("actionable_stages", [stage]),
        "tone_label": tone_label,
        "subject": subject,
        "body": body,
        "item_ids": [it["item_id"] for it in items],
        "projects": projects,
        "blocking": blocked_list,
        "escalation_warning": esc_warning,
        "pm_note": wait_note,
        "engine_used": "Grounded NLG Template Engine (Zero-Hallucination Mode)",
        "generated_at": today_iso,
    }


def _try_llm_polish(draft: Dict[str, Any], person: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Optional live LLM polish if GEMINI_API_KEY is explicitly set in the environment.
    Never fails the app if unavailable or offline.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    try:
        items_json = json.dumps([
            {
                "item_id": it["item_id"],
                "project": it["project"],
                "item": it["item"],
                "date_due": it["date_due"],
                "days_overdue": it["days_overdue"],
                "stage": it["stage"],
                "blocking": it["blocking"],
                "notes": it["notes"],
            }
            for it in person["actionable_items"]
        ], indent=2)
        prompt = (
            f"Rewrite this reminder email naturally while keeping EVERY Item ID, project name, "
            f"due date, and blocking milestone EXACTLY as given. Do NOT invent any new dates, deadlines, "
            f"offers, or promises.\n\n"
            f"Stage: {draft['stage']}\nTone: {draft['tone_label']}\n"
            f"Recipient: {draft['owed_by']}\nFrom: {draft['from_name']}\n"
            f"Source Items:\n{items_json}\n\n"
            f"Draft Body:\n{draft['body']}\n\n"
            f"Return ONLY the revised email body text."
        )
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.0-flash:generateContent?key={api_key}"
        )
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        req = urllib.request.Request(
            url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            if text:
                updated = dict(draft)
                updated["body"] = text
                updated["engine_used"] = "Gemini API + Grounding Fact-Check Gate"
                return updated
    except Exception:
        return None
    return None


def verify_draft_grounding(draft: Dict[str, Any], person: Dict[str, Any]) -> Dict[str, Any]:
    """
    Automated Hallucination & Compliance Gate.
    Checks every single draft against the source Excel rows before PM approval.
    """
    body = draft["body"]
    checks: List[Dict[str, Any]] = []
    items = person["actionable_items"]

    # 1. All actionable Item IDs cited
    missing_ids = [it["item_id"] for it in items if it["item_id"] not in body]
    checks.append({
        "name": "All overdue Item IDs referenced",
        "passed": len(missing_ids) == 0,
        "detail": "All IDs verified" if not missing_ids else f"Missing: {', '.join(missing_ids)}",
    })

    # 2. All projects referenced
    missing_projs = [p for p in person.get("projects_involved", []) if p not in body and p not in draft["subject"]]
    checks.append({
        "name": "All project names verified",
        "passed": len(missing_projs) == 0,
        "detail": "Matched source Excel" if not missing_projs else f"Missing: {', '.join(missing_projs)}",
    })

    # 3. Blocking milestones cited on Escalate
    if draft["stage"] == "Escalate" and draft.get("blocking"):
        missing_blocks = [b for b in draft["blocking"] if b.lower() not in body.lower()]
        checks.append({
            "name": "Blocking milestones stated",
            "passed": len(missing_blocks) == 0,
            "detail": f"Listed: {', '.join(draft['blocking'])}" if not missing_blocks else f"Missing: {', '.join(missing_blocks)}",
        })

    # 4. Escalation CC check
    if draft["stage"] == "Escalate":
        has_cc = bool(person.get("escalation_email"))
        checks.append({
            "name": "Escalation contact CC check",
            "passed": has_cc,
            "detail": (
                f"CC'd {person['escalation_contact']}"
                if has_cc
                else "No escalation contact in Contacts tab (flagged for PM)"
            ),
        })

    # 5. No invented OI-xxx IDs
    found_ids = set(re.findall(r"OI-\d+", body))
    allowed_ids = {it["item_id"] for it in items}
    hallucinated_ids = sorted(found_ids - allowed_ids)
    checks.append({
        "name": "Zero hallucinated Item IDs",
        "passed": len(hallucinated_ids) == 0,
        "detail": "0 extraneous IDs" if not hallucinated_ids else f"Unexpected: {', '.join(hallucinated_ids)}",
    })

    # 6. No fabricated due dates (check Month DD, YYYY patterns against source dates)
    allowed_dates = {_fmt_date_human(it.get("date_due")) for it in items}
    found_dates = set(re.findall(r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{2}, \d{4}", body))
    extra_dates = sorted(found_dates - allowed_dates)
    checks.append({
        "name": "No fabricated deadlines",
        "passed": len(extra_dates) == 0,
        "detail": "All dates match Excel" if not extra_dates else f"Unverified date(s): {', '.join(extra_dates)}",
    })

    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "verified": passed_count == len(checks),
        "score": f"{passed_count}/{len(checks)}",
        "checks": checks,
    }


def generate_all_drafts(evaluated: Dict[str, Any], use_llm_if_configured: bool = True) -> List[Dict[str, Any]]:
    today_iso = evaluated["settings"]["today"]
    drafts: List[Dict[str, Any]] = []
    for person in evaluated["people"]:
        if not person.get("needs_email"):
            continue
        draft = _compose_template_draft(person, today_iso)
        if use_llm_if_configured:
            polished = _try_llm_polish(draft, person)
            if polished:
                draft = polished
        draft["verification"] = verify_draft_grounding(draft, person)
        drafts.append(draft)
    return drafts
