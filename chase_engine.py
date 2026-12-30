"""
Deterministic Chase Rule Engine & Data-Quality Validator for ChaseFlow AI.

Implements every rule from the Settings tab without guessing missing or
anomalous data. All AI drafting happens strictly downstream of this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


STAGE_ORDER = {
    "Escalate": 6,
    "Reminder 2": 5,
    "Reminder 1": 4,
    "Data Issue": 3,
    "No due date": 3,
    "Wait": 2,
    "Heads-up": 1,
    "Due today": 1,
    "On track": 0,
    "Received": -1,
    "Cancelled": -2,
}


def parse_date(val: Any) -> Optional[date]:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def fmt_date(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


def fmt_human_date(d: Optional[date]) -> str:
    if not d:
        return "Not set"
    return d.strftime("%b %d, %Y")


def evaluate_register(
    items: List[Dict[str, Any]],
    contacts: Dict[str, Dict[str, Any]],
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Evaluate every register item against Settings rules and Contacts lookup.
    Returns structured items, project summaries, person summaries,
    heads-up items, data-quality flags, and KPI totals.
    """
    today = parse_date(settings.get("today")) or date(2026, 12, 29)
    days_between = int(settings.get("days_between_reminders", 7))
    reminders_before_esc = int(settings.get("reminders_before_escalation", 2))
    heads_up_window = int(settings.get("heads_up_window_days", 3))

    evaluated_items: List[Dict[str, Any]] = []
    data_flags: List[Dict[str, Any]] = []

    for raw in items:
        item_id = str(raw.get("item_id", "")).strip()
        project = str(raw.get("project", "")).strip() or "Unassigned Project"
        title = str(raw.get("item", "")).strip()
        item_type = str(raw.get("type", "")).strip()
        owed_by = str(raw.get("owed_by", "")).strip() or "Unknown"
        org = str(raw.get("organisation", "")).strip()
        party_type = str(raw.get("party_type", "")).strip()
        email = (raw.get("email") or "").strip() or None
        requested_by = str(raw.get("requested_by", "")).strip() or "Project Team"
        date_requested = parse_date(raw.get("date_requested"))
        date_due = parse_date(raw.get("date_due"))
        status = str(raw.get("status", "Open")).strip() or "Open"
        date_received = parse_date(raw.get("date_received"))
        reminders_sent = int(raw.get("reminders_sent") or 0)
        last_reminder = parse_date(raw.get("last_reminder"))
        priority = str(raw.get("priority", "Medium")).strip() or "Medium"
        blocking = (raw.get("blocking") or "").strip() or None
        notes = (raw.get("notes") or "").strip() or None

        contact = contacts.get(owed_by.lower(), {})
        if not email and contact.get("email"):
            email = contact.get("email")
        esc_contact = (contact.get("escalation_contact") or "").strip() or None
        esc_email = (contact.get("escalation_email") or "").strip() or None
        if not party_type and contact.get("party_type"):
            party_type = contact.get("party_type")

        item_flags: List[Dict[str, str]] = []
        is_open = status.lower() == "open"
        days_overdue: Optional[int] = None
        days_until_due: Optional[int] = None
        days_since_last_rem: Optional[int] = None
        next_eligible_date: Optional[date] = None
        is_overdue = False
        stage = status
        actionable = False
        stage_reason = ""

        if last_reminder:
            days_since_last_rem = (today - last_reminder).days

        if not is_open:
            stage = status
            stage_reason = f"Closed ({status})" + (
                f" on {fmt_human_date(date_received)}" if date_received else ""
            )
        else:
            # --- Data integrity checks on Open items ---
            has_date_anomaly = False
            if date_requested and date_due and date_due < date_requested:
                has_date_anomaly = True
                msg = (
                    f"Due date ({fmt_human_date(date_due)}) is earlier than requested date "
                    f"({fmt_human_date(date_requested)}). Verify before chasing."
                )
                item_flags.append({"code": "DATE_ANOMALY", "severity": "error", "message": msg})
                data_flags.append({
                    "item_id": item_id,
                    "project": project,
                    "owed_by": owed_by,
                    "code": "DATE_ANOMALY",
                    "severity": "error",
                    "title": "Due date before requested date",
                    "message": msg,
                    "action": "Confirm real due date with requester — do not auto-guess.",
                })

            if not email:
                msg = f"No email address on file for {owed_by}." + (
                    f" Note: {notes}" if notes else ""
                )
                item_flags.append({"code": "MISSING_EMAIL", "severity": "error", "message": msg})
                data_flags.append({
                    "item_id": item_id,
                    "project": project,
                    "owed_by": owed_by,
                    "code": "MISSING_EMAIL",
                    "severity": "error",
                    "title": "Missing email address",
                    "message": msg,
                    "action": "Add contact email or follow up by phone.",
                })

            if date_due is None:
                stage = "No due date"
                msg = "Open item has no due date. Cannot determine overdue status."
                item_flags.append({"code": "MISSING_DUE_DATE", "severity": "warning", "message": msg})
                data_flags.append({
                    "item_id": item_id,
                    "project": project,
                    "owed_by": owed_by,
                    "code": "MISSING_DUE_DATE",
                    "severity": "warning",
                    "title": "Missing due date",
                    "message": msg,
                    "action": "Ask a person to add a due date.",
                })
                stage_reason = "Open with no due date — ask a person to add a date."
            elif has_date_anomaly:
                # Still mark date diff for visibility, but block automated chasing!
                days_overdue = (today - date_due).days if date_due < today else 0
                is_overdue = False  # Do NOT silently treat invalid date as overdue chase!
                stage = "Data Issue"
                actionable = False
                stage_reason = (
                    f"Flagged: due date ({fmt_human_date(date_due)}) precedes requested date "
                    f"({fmt_human_date(date_requested)}). Held for human verification."
                )
            else:
                delta = (date_due - today).days
                if delta < 0:
                    is_overdue = True
                    days_overdue = abs(delta)
                    # Determine cooldown / stage per Settings tab
                    if reminders_sent == 0:
                        stage = "Reminder 1"
                        actionable = bool(email)
                        stage_reason = (
                            f"Open and {days_overdue}d overdue, 0 reminders sent. "
                            f"Friendly reminder."
                        )
                    elif days_since_last_rem is not None and days_since_last_rem < days_between:
                        stage = "Wait"
                        actionable = False
                        next_eligible_date = last_reminder + timedelta(days=days_between)
                        stage_reason = (
                            f"Last reminder sent {days_since_last_rem}d ago "
                            f"(< {days_between}d cooldown). Next eligible {fmt_human_date(next_eligible_date)}."
                        )
                    elif reminders_sent < reminders_before_esc:
                        stage = "Reminder 2"
                        actionable = bool(email)
                        stage_reason = (
                            f"{reminders_sent} reminder sent"
                            + (f" {days_since_last_rem}d ago" if days_since_last_rem is not None else "")
                            + f" (>= {days_between}d). Firm reminder asking for delivery date."
                        )
                    else:
                        stage = "Escalate"
                        actionable = bool(email)
                        stage_reason = (
                            f"{reminders_sent} reminders sent"
                            + (f", last {days_since_last_rem}d ago" if days_since_last_rem is not None else "")
                            + f" (>= {reminders_before_esc} threshold & >= {days_between}d). Escalation required."
                        )
                        if not esc_contact or not esc_email:
                            msg = (
                                f"Escalation stage reached, but no escalation contact/email "
                                f"is listed for {owed_by} ({org})."
                            )
                            item_flags.append({
                                "code": "MISSING_ESCALATION",
                                "severity": "warning",
                                "message": msg,
                            })
                            data_flags.append({
                                "item_id": item_id,
                                "project": project,
                                "owed_by": owed_by,
                                "code": "MISSING_ESCALATION",
                                "severity": "warning",
                                "title": "Missing escalation contact",
                                "message": msg,
                                "action": "Send direct firm escalation and assign an internal/external escalation contact.",
                            })
                elif delta == 0:
                    days_until_due = 0
                    stage = "Due today"
                    stage_reason = "Due today — not yet overdue."
                elif delta <= heads_up_window:
                    days_until_due = delta
                    stage = "Heads-up"
                    stage_reason = f"Due in {delta} day(s) (within {heads_up_window}-day heads-up window)."
                else:
                    days_until_due = delta
                    stage = "On track"
                    stage_reason = f"Due in {delta} days."

        # Also flag missing email blocking Reminder 1/2/Escalate
        if is_open and is_overdue and not email and stage != "Wait":
            stage_reason += " Held: missing email address (cannot draft email)."

        evaluated_items.append({
            "item_id": item_id,
            "project": project,
            "item": title,
            "type": item_type,
            "owed_by": owed_by,
            "organisation": org,
            "party_type": party_type,
            "email": email,
            "escalation_contact": esc_contact,
            "escalation_email": esc_email,
            "requested_by": requested_by,
            "date_requested": fmt_date(date_requested),
            "date_due": fmt_date(date_due),
            "status": status,
            "date_received": fmt_date(date_received),
            "reminders_sent": reminders_sent,
            "last_reminder": fmt_date(last_reminder),
            "days_since_last_reminder": days_since_last_rem,
            "next_eligible_date": fmt_date(next_eligible_date),
            "priority": priority,
            "blocking": blocking,
            "notes": notes,
            "is_open": is_open,
            "is_overdue": is_overdue,
            "days_overdue": days_overdue,
            "days_until_due": days_until_due,
            "stage": stage,
            "stage_rank": STAGE_ORDER.get(stage, 0),
            "stage_reason": stage_reason,
            "actionable": actionable,
            "is_internal": party_type.lower() == "internal",
            "flags": item_flags,
        })

    # --- Aggregate by Project ---
    projects_map: Dict[str, Dict[str, Any]] = {}
    for it in evaluated_items:
        p = it["project"]
        if p not in projects_map:
            projects_map[p] = {
                "project": p,
                "total": 0,
                "open": 0,
                "received": 0,
                "cancelled": 0,
                "overdue": 0,
                "escalate": 0,
                "reminder_2": 0,
                "reminder_1": 0,
                "wait": 0,
                "heads_up": 0,
                "due_today": 0,
                "flagged": 0,
                "max_days_overdue": 0,
                "blocked_milestones": [],
                "items": [],
            }
        rec = projects_map[p]
        rec["total"] += 1
        rec["items"].append(it)
        if it["status"].lower() == "received":
            rec["received"] += 1
        elif it["status"].lower() == "cancelled":
            rec["cancelled"] += 1
        elif it["is_open"]:
            rec["open"] += 1
        if it["is_overdue"]:
            rec["overdue"] += 1
            if (it["days_overdue"] or 0) > rec["max_days_overdue"]:
                rec["max_days_overdue"] = it["days_overdue"] or 0
            if it["blocking"] and it["blocking"] not in rec["blocked_milestones"]:
                rec["blocked_milestones"].append(it["blocking"])
        if it["stage"] == "Escalate":
            rec["escalate"] += 1
        elif it["stage"] == "Reminder 2":
            rec["reminder_2"] += 1
        elif it["stage"] == "Reminder 1":
            rec["reminder_1"] += 1
        elif it["stage"] == "Wait":
            rec["wait"] += 1
        elif it["stage"] == "Heads-up":
            rec["heads_up"] += 1
        elif it["stage"] == "Due today":
            rec["due_today"] += 1
        if it["flags"]:
            rec["flagged"] += 1

    projects = sorted(
        projects_map.values(),
        key=lambda x: (-x["escalate"], -x["overdue"], x["project"]),
    )

    # --- Aggregate by Person ---
    people_map: Dict[str, Dict[str, Any]] = {}
    for it in evaluated_items:
        name = it["owed_by"]
        if name not in people_map:
            people_map[name] = {
                "owed_by": name,
                "organisation": it["organisation"],
                "party_type": it["party_type"],
                "is_internal": it["is_internal"],
                "email": it["email"],
                "escalation_contact": it["escalation_contact"],
                "escalation_email": it["escalation_email"],
                "total_items": 0,
                "open_items": 0,
                "overdue_items": [],
                "actionable_items": [],
                "wait_items": [],
                "heads_up_items": [],
                "flagged_items": [],
                "all_items": [],
                "highest_stage": "On track",
                "highest_stage_rank": -99,
                "mixed_stages": False,
                "requesters": [],
                "projects_involved": [],
            }
        rec = people_map[name]
        rec["total_items"] += 1
        rec["all_items"].append(it)
        if it["is_open"]:
            rec["open_items"] += 1
        if it["is_overdue"]:
            rec["overdue_items"].append(it)
        if it["actionable"]:
            rec["actionable_items"].append(it)
            if it["requested_by"] not in rec["requesters"]:
                rec["requesters"].append(it["requested_by"])
            if it["project"] not in rec["projects_involved"]:
                rec["projects_involved"].append(it["project"])
        if it["stage"] == "Wait":
            rec["wait_items"].append(it)
        if it["stage"] in ("Heads-up", "Due today"):
            rec["heads_up_items"].append(it)
        if it["flags"]:
            rec["flagged_items"].append(it)
        if it["actionable"] and it["stage_rank"] > rec["highest_stage_rank"]:
            rec["highest_stage_rank"] = it["stage_rank"]
            rec["highest_stage"] = it["stage"]

    for rec in people_map.values():
        actionable_stages = {it["stage"] for it in rec["actionable_items"]}
        rec["mixed_stages"] = len(actionable_stages) > 1
        rec["actionable_stages"] = sorted(
            list(actionable_stages), key=lambda s: -STAGE_ORDER.get(s, 0)
        )
        if not rec["actionable_items"]:
            if rec["flagged_items"]:
                rec["highest_stage"] = rec["flagged_items"][0]["stage"]
                rec["highest_stage_rank"] = 3
            elif rec["wait_items"]:
                rec["highest_stage"] = "Wait"
                rec["highest_stage_rank"] = 2
            elif rec["heads_up_items"]:
                rec["highest_stage"] = rec["heads_up_items"][0]["stage"]
                rec["highest_stage_rank"] = 1
            else:
                rec["highest_stage"] = "Clear"
                rec["highest_stage_rank"] = 0
        # Sort person's actionable items by stage desc, days overdue desc
        rec["actionable_items"].sort(
            key=lambda x: (-x["stage_rank"], -(x["days_overdue"] or 0), x["item_id"])
        )
        rec["overdue_items"].sort(
            key=lambda x: (-x["stage_rank"], -(x["days_overdue"] or 0), x["item_id"])
        )
        rec["needs_email"] = len(rec["actionable_items"]) > 0
        rec["missing_escalation_on_escalate"] = (
            rec["highest_stage"] == "Escalate"
            and (not rec["escalation_contact"] or not rec["escalation_email"])
        )

    people = sorted(
        people_map.values(),
        key=lambda x: (-x["highest_stage_rank"], -len(x["overdue_items"]), x["owed_by"]),
    )

    # --- KPI Summary ---
    kpis = {
        "total_items": len(evaluated_items),
        "open_items": sum(1 for i in evaluated_items if i["is_open"]),
        "received_items": sum(1 for i in evaluated_items if i["status"].lower() == "received"),
        "cancelled_items": sum(1 for i in evaluated_items if i["status"].lower() == "cancelled"),
        "overdue_items": sum(1 for i in evaluated_items if i["is_overdue"]),
        "actionable_items": sum(1 for i in evaluated_items if i["actionable"]),
        "emails_to_draft": sum(1 for p in people if p["needs_email"]),
        "escalate_items": sum(1 for i in evaluated_items if i["stage"] == "Escalate"),
        "reminder_2_items": sum(1 for i in evaluated_items if i["stage"] == "Reminder 2"),
        "reminder_1_items": sum(1 for i in evaluated_items if i["stage"] == "Reminder 1"),
        "wait_items": sum(1 for i in evaluated_items if i["stage"] == "Wait"),
        "heads_up_items": sum(1 for i in evaluated_items if i["stage"] == "Heads-up"),
        "due_today_items": sum(1 for i in evaluated_items if i["stage"] == "Due today"),
        "data_flags_count": len(data_flags),
        "flagged_items_count": sum(1 for i in evaluated_items if i["flags"]),
        "mixed_stage_people": sum(1 for p in people if p["mixed_stages"]),
    }

    heads_up_list = [i for i in evaluated_items if i["stage"] in ("Heads-up", "Due today")]
    heads_up_list.sort(key=lambda x: (x["days_until_due"] or 0, x["item_id"]))

    return {
        "settings": {
            "today": fmt_date(today),
            "days_between_reminders": days_between,
            "reminders_before_escalation": reminders_before_esc,
            "heads_up_window_days": heads_up_window,
        },
        "kpis": kpis,
        "items": evaluated_items,
        "projects": projects,
        "people": people,
        "heads_up": heads_up_list,
        "data_flags": data_flags,
    }
