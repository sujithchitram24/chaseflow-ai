# ChaseFlow AI — Submission Note (Copy into Form)

**Project:** Project 1 — Outstanding Items Chaser

**How to Run:**
1. Install Python 3.10+ and run `pip install -r requirements.txt`
2. Start the app with `python app.py`
3. Open `http://127.0.0.1:8000` in a browser
4. Click **Load Sample Workbook (42 Items)** (or upload any `.xlsx` with `Register`, `Contacts`, and `Settings` tabs).
- **No API key or inbox connection is required.** Emails are simulated only (approved drafts move to the Outbox & Audit Log; nothing sends over SMTP).
- Optional: Run `python -m unittest tests/test_engine.py -v` to verify all 42 rows and edge cases.
- Optional: Set `GEMINI_API_KEY` in your environment to switch from the default offline Grounded NLG Engine to live Gemini phrasing polish (still checked by the automated Fact-Check Guardrail Gate).

**What Makes It Stand Out:**
- Implements every rule from `Settings` deterministically, with a **live Rules Bar** to adjust parameters (e.g., changing `Days between reminders` from `7` to `10` recalculates all stages immediately).
- **Flags anomalies without guessing:** reversed due date (`OI-032`: due Dec 1 vs. requested Dec 11), missing email (`OI-019`, `OI-020`), missing due date (`OI-020`), and missing escalation contacts on `Escalate`-stage items (`OI-011`, `OI-029`).
- **One consolidated email per person** at the highest actionable stage (e.g., Avery Stone combines Escalate + Reminder 2 + Reminder 1 items across 3 projects).
- **Tone adaptation:** Friendly vs. Firm/Escalation, plus shorter/less-formal wording for `Internal` team members.
- **Automated Fact-Check Guardrail Gate:** Verifies every Item ID, project, blocking milestone, escalation CC, and due date against the source Excel before PM approval.
- **Extras:** 3-day Heads-Up Digest, Weekly Project Executive Summary, AI Reply Triage (paste a reply to suggest Received / ETA updates), and styled updated `.xlsx` export with `Chase Status` and `Audit Log` tabs.

**AI Tools & Ready-Made Code Used:**
- AI coding assistant used to help design, write, and verify the application code and tests.
- Open-source Python packages: `fastapi`, `uvicorn`, `openpyxl`, `python-multipart` (plus Python standard library modules).
- Optional live LLM hook: Google Gemini API (`gemini-2.0-flash`) only if `GEMINI_API_KEY` is provided by the user.
