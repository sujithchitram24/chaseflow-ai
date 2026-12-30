"""
ChaseFlow AI — Construction Outstanding Items Chaser
FastAPI backend serving the interactive web UI and REST API.

All emails are SIMULATED ONLY (approved drafts enter an internal Outbox &
Audit Log; nothing is ever sent over SMTP). Works 100% offline with zero
API keys required.
"""

from __future__ import annotations

import io
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from chase_engine import evaluate_register
from email_drafter import generate_all_drafts, verify_draft_grounding
from excel_io import export_updated_workbook, load_workbook_data
from reply_parser import parse_reply

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_XLSX = BASE_DIR / "data" / "Project 1 sample data.xlsx"

app = FastAPI(title="ChaseFlow AI", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# In-memory session state (clean, zero-setup, easy live finalist demo)
STATE: Dict[str, Any] = {
    "loaded": False,
    "filename": None,
    "raw_items": [],
    "contacts": {},
    "settings": {
        "today": "2026-12-29",
        "days_between_reminders": 7,
        "reminders_before_escalation": 2,
        "heads_up_window_days": 3,
    },
    "draft_status": {},   # owed_by -> {"status": "approved"|"skipped"|"pending", "subject": ..., "body": ..., "cc": [...]}
    "approved_outbox": [],
    "audit_log": [],
}


def _recompute() -> Dict[str, Any]:
    if not STATE["loaded"]:
        return {"loaded": False}
    evaluated = evaluate_register(STATE["raw_items"], STATE["contacts"], STATE["settings"])
    drafts = generate_all_drafts(evaluated, use_llm_if_configured=True)
    # Apply any edits / statuses from PM review
    merged_drafts = []
    for d in drafts:
        saved = STATE["draft_status"].get(d["owed_by"])
        if saved:
            d["status"] = saved.get("status", "pending")
            if saved.get("subject"):
                d["subject"] = saved["subject"]
            if saved.get("body"):
                d["body"] = saved["body"]
                person = next((p for p in evaluated["people"] if p["owed_by"] == d["owed_by"]), None)
                if person:
                    d["verification"] = verify_draft_grounding(d, person)
        else:
            d["status"] = "pending"
        merged_drafts.append(d)

    # Build weekly summary text per project
    weekly_summaries = []
    for proj in evaluated["projects"]:
        blocks = ", ".join(proj["blocked_milestones"]) if proj["blocked_milestones"] else "None currently blocked"
        weekly_summaries.append({
            "project": proj["project"],
            "overdue": proj["overdue"],
            "escalate": proj["escalate"],
            "reminder_2": proj["reminder_2"],
            "reminder_1": proj["reminder_1"],
            "wait": proj["wait"],
            "heads_up": proj["heads_up"],
            "received": proj["received"],
            "flagged": proj["flagged"],
            "max_days_overdue": proj["max_days_overdue"],
            "blocked_milestones": proj["blocked_milestones"],
            "summary_line": (
                f"{proj['project']}: {proj['overdue']} overdue "
                f"({proj['escalate']} escalate, {proj['reminder_2']} firm, {proj['reminder_1']} friendly, {proj['wait']} waiting) | "
                f"{proj['heads_up']} heads-up | {proj['flagged']} data flag(s) | "
                f"Blocking: {blocks}."
            ),
        })

    return {
        "loaded": True,
        "filename": STATE["filename"],
        "llm_mode": "Gemini API Enabled" if os.getenv("GEMINI_API_KEY") else "Grounded NLG Engine (Offline / Zero-Key)",
        "evaluated": evaluated,
        "drafts": merged_drafts,
        "weekly_summaries": weekly_summaries,
        "approved_outbox": STATE["approved_outbox"],
        "audit_log": list(reversed(STATE["audit_log"])),
    }


def _log(action: str, target: str, item_ids: List[str], details: str) -> None:
    STATE["audit_log"].append({
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "target": target,
        "item_ids": item_ids,
        "details": details,
    })


class SettingsUpdate(BaseModel):
    today: Optional[str] = None
    days_between_reminders: Optional[int] = None
    reminders_before_escalation: Optional[int] = None
    heads_up_window_days: Optional[int] = None


class ApproveDraftRequest(BaseModel):
    owed_by: str
    subject: Optional[str] = None
    body: Optional[str] = None
    action: str = "approve"  # "approve" | "skip" | "save_edit"


class MarkReceivedRequest(BaseModel):
    item_id: str
    date_received: Optional[str] = None
    status: str = "Received"
    notes: Optional[str] = None


class ReplyAnalyzeRequest(BaseModel):
    reply_text: str


class UpdateItemRequest(BaseModel):
    item_id: str
    date_due: Optional[str] = None
    email: Optional[str] = None
    status: Optional[str] = None
    date_received: Optional[str] = None
    notes: Optional[str] = None


@app.get("/", response_class=HTMLResponse)
def serve_home():
    html_path = BASE_DIR / "templates" / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/state")
def get_state():
    return _recompute()


@app.post("/api/load-sample")
def load_sample():
    if not SAMPLE_XLSX.exists():
        raise HTTPException(status_code=404, detail="Sample Excel file not found.")
    items, contacts, settings = load_workbook_data(str(SAMPLE_XLSX))
    STATE["loaded"] = True
    STATE["filename"] = SAMPLE_XLSX.name
    STATE["raw_items"] = items
    STATE["contacts"] = contacts
    STATE["settings"] = settings
    STATE["draft_status"] = {}
    STATE["approved_outbox"] = []
    STATE["audit_log"] = []
    _log("LOAD_FILE", SAMPLE_XLSX.name, [], f"Loaded {len(items)} items and {len(contacts)} contacts from sample workbook.")
    return _recompute()


@app.post("/api/upload")
async def upload_excel(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Please upload an .xlsx Excel file.")
    content = await file.read()
    try:
        items, contacts, settings = load_workbook_data(io.BytesIO(content))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse Excel file: {exc}")
    STATE["loaded"] = True
    STATE["filename"] = file.filename
    STATE["raw_items"] = items
    STATE["contacts"] = contacts
    STATE["settings"] = settings
    STATE["draft_status"] = {}
    STATE["approved_outbox"] = []
    STATE["audit_log"] = []
    _log("UPLOAD_FILE", file.filename, [], f"Uploaded {len(items)} items and {len(contacts)} contacts.")
    return _recompute()


@app.post("/api/settings")
def update_settings(req: SettingsUpdate):
    if not STATE["loaded"]:
        raise HTTPException(status_code=400, detail="Load an Excel file first.")
    changed = []
    if req.today is not None:
        STATE["settings"]["today"] = req.today
        changed.append(f"Today={req.today}")
    if req.days_between_reminders is not None:
        val = max(0, int(req.days_between_reminders))
        STATE["settings"]["days_between_reminders"] = val
        changed.append(f"Days between reminders={val}")
    if req.reminders_before_escalation is not None:
        val = max(1, int(req.reminders_before_escalation))
        STATE["settings"]["reminders_before_escalation"] = val
        changed.append(f"Reminders before escalation={val}")
    if req.heads_up_window_days is not None:
        val = max(0, int(req.heads_up_window_days))
        STATE["settings"]["heads_up_window_days"] = val
        changed.append(f"Heads-up window={val}")
    # Clear cached statuses so stages reflect new rules immediately
    if changed:
        _log("UPDATE_SETTINGS", "Rules", [], "Changed: " + ", ".join(changed))
    return _recompute()


@app.post("/api/draft/action")
def draft_action(req: ApproveDraftRequest):
    if not STATE["loaded"]:
        raise HTTPException(status_code=400, detail="Load an Excel file first.")
    evaluated = evaluate_register(STATE["raw_items"], STATE["contacts"], STATE["settings"])
    person = next((p for p in evaluated["people"] if p["owed_by"] == req.owed_by), None)
    if not person:
        raise HTTPException(status_code=404, detail=f"Person '{req.owed_by}' not found.")

    item_ids = [it["item_id"] for it in person["actionable_items"]]
    today_iso = STATE["settings"]["today"]

    if req.action == "skip":
        STATE["draft_status"][req.owed_by] = {
            "status": "skipped",
            "subject": req.subject,
            "body": req.body,
        }
        _log("SKIP_DRAFT", req.owed_by, item_ids, "PM skipped sending this draft.")
    elif req.action == "save_edit":
        STATE["draft_status"][req.owed_by] = {
            "status": "pending",
            "subject": req.subject,
            "body": req.body,
        }
        _log("EDIT_DRAFT", req.owed_by, item_ids, "PM edited draft text (awaiting approval).")
    else:
        # Approve (simulated send ONLY — never sends real mail!)
        draft_obj = next((d for d in generate_all_drafts(evaluated, False) if d["owed_by"] == req.owed_by), None)
        final_subject = req.subject or (draft_obj["subject"] if draft_obj else "")
        final_body = req.body or (draft_obj["body"] if draft_obj else "")

        STATE["approved_outbox"].insert(0, {
            "approved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "to": person["email"],
            "owed_by": req.owed_by,
            "cc": draft_obj["cc"] if draft_obj else [],
            "stage": person["highest_stage"],
            "subject": final_subject,
            "body": final_body,
            "item_ids": item_ids,
            "simulated_only": True,
        })
        # Update register reminder counts & last_reminder date to today
        for raw in STATE["raw_items"]:
            if raw["item_id"] in item_ids:
                raw["reminders_sent"] = int(raw.get("reminders_sent") or 0) + 1
                raw["last_reminder"] = today_iso
        STATE["draft_status"].pop(req.owed_by, None)
        _log(
            "APPROVE_EMAIL",
            req.owed_by,
            item_ids,
            f"Simulated send ({person['highest_stage']}) to {person['email']}. Incremented Reminders sent & set Last reminder={today_iso}.",
        )
    return _recompute()


@app.post("/api/item/receive")
def mark_received(req: MarkReceivedRequest):
    if not STATE["loaded"]:
        raise HTTPException(status_code=400, detail="Load an Excel file first.")
    target = next((it for it in STATE["raw_items"] if it["item_id"] == req.item_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Item {req.item_id} not found.")
    rec_date = req.date_received or STATE["settings"]["today"]
    target["status"] = req.status
    target["date_received"] = rec_date if req.status == "Received" else None
    if req.notes:
        existing = (target.get("notes") or "").strip()
        target["notes"] = f"{existing} | {req.notes}".strip(" |")
    _log(
        "MARK_RECEIVED" if req.status == "Received" else "UPDATE_STATUS",
        target["owed_by"],
        [target["item_id"]],
        f"Marked {req.status} on {rec_date}. Item removed from overdue chase list.",
    )
    return _recompute()


@app.post("/api/item/update")
def update_item(req: UpdateItemRequest):
    if not STATE["loaded"]:
        raise HTTPException(status_code=400, detail="Load an Excel file first.")
    target = next((it for it in STATE["raw_items"] if it["item_id"] == req.item_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Item {req.item_id} not found.")
    changes = []
    if req.date_due is not None:
        target["date_due"] = req.date_due.strip() or None
        changes.append(f"date_due={target['date_due']}")
    if req.email is not None:
        target["email"] = req.email.strip() or None
        if target["owed_by"].lower() in STATE["contacts"]:
            STATE["contacts"][target["owed_by"].lower()]["email"] = target["email"]
        changes.append(f"email={target['email']}")
    if req.status is not None:
        target["status"] = req.status
        changes.append(f"status={req.status}")
    if req.date_received is not None:
        target["date_received"] = req.date_received
        changes.append(f"date_received={req.date_received}")
    if req.notes is not None:
        target["notes"] = req.notes
        changes.append("notes updated")
    _log("UPDATE_ITEM", target["item_id"], [target["item_id"]], "Updated: " + ", ".join(changes))
    return _recompute()


@app.post("/api/reply/analyze")
def analyze_reply(req: ReplyAnalyzeRequest):
    if not STATE["loaded"]:
        raise HTTPException(status_code=400, detail="Load an Excel file first.")
    evaluated = evaluate_register(STATE["raw_items"], STATE["contacts"], STATE["settings"])
    return parse_reply(req.reply_text, evaluated["items"], STATE["settings"]["today"])


@app.get("/api/export")
def export_excel():
    if not STATE["loaded"]:
        raise HTTPException(status_code=400, detail="Load an Excel file first.")
    evaluated = evaluate_register(STATE["raw_items"], STATE["contacts"], STATE["settings"])
    buf = export_updated_workbook(
        STATE["raw_items"], STATE["contacts"], evaluated, STATE["audit_log"]
    )
    out_name = f"ChaseFlow_Updated_{STATE['settings']['today']}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{out_name}"'},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
