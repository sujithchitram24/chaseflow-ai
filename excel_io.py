"""
Excel Input/Output Layer for ChaseFlow AI.

Reads the Patry AI Hackathon Project 1 Excel format (Read first, Register,
Contacts, Settings) and exports a fully updated workbook preserving original
tabs plus two value-add tabs:
- Chase Status (computed stage, days overdue, data-quality flags per item)
- Audit Log (every approved draft & received update during the session)
"""

from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any, BinaryIO, Dict, List, Tuple

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from chase_engine import parse_date


def _norm_header(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip().lower()


def load_workbook_data(source: Any) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Load Register, Contacts, and Settings from a file path or bytes buffer."""
    wb = openpyxl.load_workbook(source, data_only=True)

    # --- Settings ---
    settings: Dict[str, Any] = {
        "today": "2026-12-29",
        "days_between_reminders": 7,
        "reminders_before_escalation": 2,
        "heads_up_window_days": 3,
    }
    if "Settings" in wb.sheetnames:
        ws = wb["Settings"]
        for r in range(2, ws.max_row + 1):
            key = _norm_header(ws.cell(r, 1).value)
            val = ws.cell(r, 2).value
            if "today" in key and val is not None:
                d = parse_date(val)
                if d:
                    settings["today"] = d.isoformat()
            elif "days between" in key and val is not None:
                settings["days_between_reminders"] = int(val)
            elif "reminders before escalation" in key and val is not None:
                settings["reminders_before_escalation"] = int(val)
            elif "heads-up" in key and val is not None:
                settings["heads_up_window_days"] = int(val)

    # --- Contacts ---
    contacts: Dict[str, Dict[str, Any]] = {}
    if "Contacts" in wb.sheetnames:
        ws = wb["Contacts"]
        headers = [_norm_header(ws.cell(1, c).value) for c in range(1, ws.max_column + 1)]
        for r in range(2, ws.max_row + 1):
            row_vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
            if not any(row_vals):
                continue
            rmap = dict(zip(headers, row_vals))
            name = str(rmap.get("name") or "").strip()
            if not name:
                continue
            contacts[name.lower()] = {
                "name": name,
                "organisation": str(rmap.get("organisation") or "").strip(),
                "party_type": str(rmap.get("party type") or "").strip(),
                "email": str(rmap.get("email") or "").strip() or None,
                "escalation_contact": str(rmap.get("escalation contact") or "").strip() or None,
                "escalation_email": str(rmap.get("escalation email") or "").strip() or None,
            }

    # --- Register ---
    items: List[Dict[str, Any]] = []
    reg_sheet = "Register" if "Register" in wb.sheetnames else wb.sheetnames[0]
    ws = wb[reg_sheet]
    headers = [_norm_header(ws.cell(1, c).value) for c in range(1, ws.max_column + 1)]
    for r in range(2, ws.max_row + 1):
        row_vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
        if not any(v is not None and str(v).strip() != "" for v in row_vals):
            continue
        rmap = dict(zip(headers, row_vals))
        item_id = str(rmap.get("item id") or f"OI-{r-1:03d}").strip()
        items.append({
            "item_id": item_id,
            "project": str(rmap.get("project") or "").strip(),
            "item": str(rmap.get("item") or "").strip(),
            "type": str(rmap.get("type") or "").strip(),
            "owed_by": str(rmap.get("owed by") or "").strip(),
            "organisation": str(rmap.get("organisation") or "").strip(),
            "party_type": str(rmap.get("party type") or "").strip(),
            "email": str(rmap.get("email") or "").strip() or None,
            "requested_by": str(rmap.get("requested by") or "").strip(),
            "date_requested": parse_date(rmap.get("date requested")).isoformat() if parse_date(rmap.get("date requested")) else None,
            "date_due": parse_date(rmap.get("date due")).isoformat() if parse_date(rmap.get("date due")) else None,
            "status": str(rmap.get("status") or "Open").strip(),
            "date_received": parse_date(rmap.get("date received")).isoformat() if parse_date(rmap.get("date received")) else None,
            "reminders_sent": int(rmap.get("reminders sent") or 0),
            "last_reminder": parse_date(rmap.get("last reminder")).isoformat() if parse_date(rmap.get("last reminder")) else None,
            "priority": str(rmap.get("priority") or "Medium").strip(),
            "blocking": str(rmap.get("blocking") or "").strip() or None,
            "notes": str(rmap.get("notes") or "").strip() or None,
        })

    return items, contacts, settings


def export_updated_workbook(
    raw_items: List[Dict[str, Any]],
    contacts: Dict[str, Dict[str, Any]],
    evaluated: Dict[str, Any],
    audit_log: List[Dict[str, Any]],
) -> io.BytesIO:
    """Export an updated, styled .xlsx workbook."""
    wb = openpyxl.Workbook()
    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    esc_fill = PatternFill("solid", fgColor="FEE2E2")
    r2_fill = PatternFill("solid", fgColor="FFEDD5")
    r1_fill = PatternFill("solid", fgColor="FEF9C3")
    ok_fill = PatternFill("solid", fgColor="DCFCE7")
    flag_fill = PatternFill("solid", fgColor="F3E8FF")

    def style_header(ws, cols):
        for idx, col in enumerate(cols, start=1):
            c = ws.cell(1, idx, col)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(vertical="center", horizontal="left")
        ws.row_dimensions[1].height = 24
        ws.freeze_panes = "A2"

    def autosize(ws, max_w=46):
        for col_idx in range(1, ws.max_column + 1):
            letter = get_column_letter(col_idx)
            max_len = 12
            for row in range(1, min(ws.max_row + 1, 60)):
                v = ws.cell(row, col_idx).value
                if v is not None:
                    max_len = max(max_len, min(max_w, len(str(v)) + 2))
            ws.column_dimensions[letter].width = max_len

    # 1. Register (updated)
    ws_reg = wb.active
    ws_reg.title = "Register"
    reg_cols = [
        "Item ID", "Project", "Item", "Type", "Owed by", "Organisation",
        "Party type", "Email", "Requested by", "Date requested", "Date due",
        "Status", "Date received", "Reminders sent", "Last reminder",
        "Priority", "Blocking", "Notes",
    ]
    style_header(ws_reg, reg_cols)
    for r_idx, it in enumerate(raw_items, start=2):
        ws_reg.cell(r_idx, 1, it["item_id"])
        ws_reg.cell(r_idx, 2, it["project"])
        ws_reg.cell(r_idx, 3, it["item"])
        ws_reg.cell(r_idx, 4, it["type"])
        ws_reg.cell(r_idx, 5, it["owed_by"])
        ws_reg.cell(r_idx, 6, it["organisation"])
        ws_reg.cell(r_idx, 7, it["party_type"])
        ws_reg.cell(r_idx, 8, it["email"])
        ws_reg.cell(r_idx, 9, it["requested_by"])
        ws_reg.cell(r_idx, 10, it["date_requested"])
        ws_reg.cell(r_idx, 11, it["date_due"])
        ws_reg.cell(r_idx, 12, it["status"])
        ws_reg.cell(r_idx, 13, it["date_received"])
        ws_reg.cell(r_idx, 14, it["reminders_sent"])
        ws_reg.cell(r_idx, 15, it["last_reminder"])
        ws_reg.cell(r_idx, 16, it["priority"])
        ws_reg.cell(r_idx, 17, it["blocking"])
        ws_reg.cell(r_idx, 18, it["notes"])
    autosize(ws_reg)

    # 2. Chase Status (computed)
    ws_cs = wb.create_sheet("Chase Status")
    cs_cols = [
        "Item ID", "Project", "Owed by", "Stage", "Days overdue",
        "Actionable", "Escalation contact", "Data flags", "Rule explanation",
    ]
    style_header(ws_cs, cs_cols)
    for r_idx, it in enumerate(evaluated["items"], start=2):
        flags_txt = "; ".join(f["message"] for f in it["flags"])
        ws_cs.cell(r_idx, 1, it["item_id"])
        ws_cs.cell(r_idx, 2, it["project"])
        ws_cs.cell(r_idx, 3, it["owed_by"])
        st_cell = ws_cs.cell(r_idx, 4, it["stage"])
        if it["stage"] == "Escalate":
            st_cell.fill = esc_fill
        elif it["stage"] == "Reminder 2":
            st_cell.fill = r2_fill
        elif it["stage"] == "Reminder 1":
            st_cell.fill = r1_fill
        elif it["stage"] in ("Received", "On track"):
            st_cell.fill = ok_fill
        elif it["stage"] in ("Data Issue", "No due date"):
            st_cell.fill = flag_fill
        ws_cs.cell(r_idx, 5, it["days_overdue"])
        ws_cs.cell(r_idx, 6, "Yes" if it["actionable"] else "No")
        ws_cs.cell(r_idx, 7, it["escalation_contact"] or "None listed")
        ws_cs.cell(r_idx, 8, flags_txt)
        ws_cs.cell(r_idx, 9, it["stage_reason"])
    autosize(ws_cs)

    # 3. Contacts
    ws_ct = wb.create_sheet("Contacts")
    ct_cols = ["Name", "Organisation", "Party type", "Email", "Escalation contact", "Escalation email"]
    style_header(ws_ct, ct_cols)
    for r_idx, c in enumerate(contacts.values(), start=2):
        ws_ct.cell(r_idx, 1, c["name"])
        ws_ct.cell(r_idx, 2, c["organisation"])
        ws_ct.cell(r_idx, 3, c["party_type"])
        ws_ct.cell(r_idx, 4, c["email"])
        ws_ct.cell(r_idx, 5, c["escalation_contact"])
        ws_ct.cell(r_idx, 6, c["escalation_email"])
    autosize(ws_ct)

    # 4. Settings
    ws_st = wb.create_sheet("Settings")
    style_header(ws_st, ["Setting", "Value"])
    for r_idx, (k, v) in enumerate(evaluated["settings"].items(), start=2):
        ws_st.cell(r_idx, 1, k)
        ws_st.cell(r_idx, 2, v)
    autosize(ws_st)

    # 5. Audit Log
    ws_al = wb.create_sheet("Audit Log")
    al_cols = ["Timestamp", "Action", "Target", "Items", "Details"]
    style_header(ws_al, al_cols)
    for r_idx, entry in enumerate(audit_log, start=2):
        ws_al.cell(r_idx, 1, entry.get("timestamp", ""))
        ws_al.cell(r_idx, 2, entry.get("action", ""))
        ws_al.cell(r_idx, 3, entry.get("target", ""))
        ws_al.cell(r_idx, 4, ", ".join(entry.get("item_ids", [])))
        ws_al.cell(r_idx, 5, entry.get("details", ""))
    autosize(ws_al)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
