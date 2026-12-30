# ChaseFlow AI — Construction Outstanding Items Chaser

A human-in-the-loop AI tool for construction project managers tracking overdue deliverables across multiple projects. Built for the Patry AI Hackathon (Project 1: Outstanding Items Chaser).

> **Safety & Simulation Notice:** All sample contacts use `.example` addresses. This tool **never** sends real emails. Approving a draft records it into the simulated **Outbox & Audit Log** and updates reminder counts for Excel export.

## Quick Start (3 Commands)

```bash
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:8000** in your browser and click **Load Sample Workbook (42 Items)** (or upload any `.xlsx` file with `Register`, `Contacts`, and `Settings` tabs).

**No API key is required.** The tool runs 100% offline using its grounded NLG engine. Optionally, set `GEMINI_API_KEY` as an environment variable to enable live Gemini API phrasing polish—every draft still passes through the automated Fact-Check Guardrail Gate before approval.

## Why ChaseFlow AI Stands Out

- **Deterministic Rules + Grounded AI:** Exact rule logic reads `Today`, `Days between reminders`, `Reminders before escalation`, and `Heads-up window (days)` straight from the `Settings` tab. Change any rule live in the top bar (e.g., `7 → 10` days between reminders) and watch every stage, cooldown, and email draft recalculate instantly.
- **Data Integrity Guardrails (Flags, Never Guesses):**
  - `OI-032` (Bianca Rossi): Flags reversed dates — due date (`2026-12-01`) is earlier than requested date (`2026-12-11`). Held for human verification.
  - `OI-019`, `OI-020` (Felix Arsenault): Flags missing email address (and missing due date on `OI-020`). Suggests phone follow-up rather than crashing or inventing an address.
  - `OI-011` (Omar Haddad), `OI-029` (Wesley Tan): Flags missing escalation contacts on items that have reached the `Escalate` stage.
- **One Consolidated Email per Person:** Owners with items across multiple stages and projects (e.g., **Avery Stone**: `Escalate` + `Reminder 2` + `Reminder 1`) receive **one** combined email written at the highest stage, with each item's individual stage and blocking milestone listed clearly.
- **Internal vs. External Tone Adaptation:** Automatically applies the shorter, less-formal tone rule for `Internal` party types (`Sam Whitlock`, `Tara Nguyen`, `Owen Fitzgerald`).
- **Automated Fact-Check Verification Gate:** Before a PM clicks **Approve**, every draft is audited against the source Excel row to confirm all Item IDs, project names, blocking milestones, escalation CCs, and due dates match—zero hallucinated deadlines.
- **Bonus Workflows:**
  - **3-Day Heads-Up & Due Today Watch** (`OI-008` due today is rightly excluded from overdue; `OI-030`, `OI-038`, `OI-014` surfaced early).
  - **Weekly Executive Summary** by project (copyable text).
  - **AI Reply Triage:** Paste an inbound reply email to detect the Item ID, classify intent (`Mark Received` vs `Update ETA / Note`), extract promised dates, and apply the update in one click.
  - **Updated `.xlsx` Export:** Preserves `Register`, `Contacts`, and `Settings`, plus adds color-coded `Chase Status` and `Audit Log` tabs.

## Verification Tests

Run the automated test suite verifying all 42 sample items and every tricky edge case:

```bash
python -m unittest tests/test_engine.py -v
```

## Project Structure

- `app.py` — FastAPI server & REST API endpoints
- `chase_engine.py` — Deterministic rule engine, project/person aggregators, and data-quality flagger
- `email_drafter.py` — Tone-matched email composer, optional Gemini API hook, and fact-check guardrail verifier
- `reply_parser.py` — Inbound reply analyzer & one-click update suggester
- `excel_io.py` — Excel workbook loader & styled `.xlsx` exporter
- `templates/index.html`, `static/style.css`, `static/app.js` — Responsive single-page UI
- `tests/test_engine.py` — Automated verification tests against the sample dataset

## AI Tools & Ready-Made Libraries Used

- **AI Assistant:** Used to help architect, write, and test the application code and documentation.
- **Optional Runtime AI Hook:** `GEMINI_API_KEY` (Google Gemini 2.0 Flash REST API) when explicitly configured; defaults to offline Grounded NLG Engine with zero external calls.
- **Open-Source Libraries:** `fastapi`, `uvicorn`, `openpyxl`, `python-multipart`, Python standard library (`datetime`, `re`, `unittest`, `io`, `json`, `urllib`).

## Notes for Judges

- **Live Finalist Change Demo:** To change waiting days from `7` to `10`, update **Days between reminders** in the live Rules Bar and click **Apply Rules** (or edit `Settings` in the Excel file and re-upload). `OI-005` (last reminded 8 days ago) immediately shifts from `Escalate` to `Wait`.
- **License:** No open-source license file is included, per hackathon rules.
