# 2:35 Demo Video Script (Hard Limit: 3:00 Max — Camera OFF!)

**Recording Checklist Before Hitting Record:**
- Turn camera **OFF**. Use a clean browser window at `1280×720` or `1080p`.
- Hide bookmarks bar, desktop notifications, and any tab showing your name/school/email.
- Keep **no personal info** in voiceover or screen.
- Target total length: **2:30 – 2:45** (anything after 3:00 is NOT scored).

---

### [0:00 – 0:25] Step 1: Load the Excel File
- **Screen:** Start on `http://127.0.0.1:8000` welcome screen. Click **Load Sample Workbook (42 Items)**.
- **Say:** *"This is ChaseFlow AI, a human-in-the-loop overdue items chaser for construction project managers. I'll load the official 42-item Excel workbook. It reads the Register, Contacts, and Settings tabs—treating today as December 29, 2026—and instantly calculates every stage while flagging data anomalies instead of guessing."*

### [0:25 – 0:55] Step 2: Overdue by Project & by Person (+ Tricky Cases!)
- **Screen:** Briefly point to the KPI row & indigo Data Flag banner. Scroll **By Project** (`Project Alder` expanded). Click **By Person** tab and point out **Avery Stone** (`Mixed Stages: Escalate + Reminder 2 + Reminder 1`), **Omar Haddad** (`No Escalation Contact`), and **Felix Arsenault** (`No Email`).
- **Say:** *"Under By Project, Project Alder leads with the most escalations and blocked milestones like Site Plan Resubmission and Foundation Permit. Under By Person, notice how ChaseFlow handles tricky cases: Avery Stone has items at three different stages across three projects, so he gets ONE consolidated email at the highest stage—Escalate—copying Renee Okafor. Omar Haddad and Wesley Tan are flagged because they reached Escalate with no escalation contact on file."*

### [0:55 – 1:25] Step 3: Friendly vs. Firm Emails Side-by-Side (+ Guardrail Check)
- **Screen:** Click **Friendly vs Firm** tab. Show a `Reminder 1` draft on the left next to an `Escalate` draft (e.g., `Avery Stone` or `Tomas Lindqvist`) on the right. Then switch briefly to **Email Studio** and hover over the green **Fact-Check Gate** chips (`Grounded 6/6`).
- **Say:** *"Here is a friendly Reminder 1 side-by-side with a firm Escalation email. Notice the tone shift, escalation CC, and blocking impact statement—and internal team members automatically get shorter, less formal wording. Before a PM can approve, our Fact-Check Gate verifies every Item ID, project, and due date against the Excel source so nothing is hallucinated."*

### [1:25 – 1:55] Step 4: Approve an Email & Mark an Item Received
- **Screen:** In **Email Studio**, click **Approve & Queue (Simulated)** on one draft (e.g. `Tomas Lindqvist` or `Daniel Cho`). Point out the toast & Outbox badge incrementing (`1`). Switch to **By Project**, click **Mark Received** on an overdue item (e.g. `OI-002`). Show the KPI count drop and the item leave the overdue list.
- **Say:** *"No email sends automatically. When I approve this draft, it enters our simulated Outbox—remember, all addresses end in .example—and updates Reminders sent and Last reminder. When an item arrives, I click Mark Received and it immediately leaves the overdue list and updates project totals."*

### [1:55 – 2:35] Bonus Standouts (Live Rule Change + Data Flags + Reply AI + Export)
- **Screen:**
  1. Click **Data Flags** tab (show `OI-032` reversed dates: due Dec 1 before requested Dec 11, and `OI-020` missing email + due date).
  2. In the **Rules Bar**, change **Days between reminders** from `7` to `10` and click **Apply Rules** (show Wait count update instantly!).
  3. Open **Heads-Up & Reply AI** tab -> click **Sample: Received** -> **Analyze Reply** -> **Apply Update**.
  4. Click **Export Updated .xlsx** and briefly mention the `Chase Status` and `Audit Log` tabs.
- **Say:** *"Three extras that make this immediately usable: First, Data Flags catches OI-032's reversed due date and OI-020's missing date without guessing. Second, changing Days between reminders from 7 to 10 recalculates every Wait cooldown live. Third, pasting an inbound reply suggests a one-click Register update, and Export Updated .xlsx downloads the updated workbook with full Chase Status and Audit Log tabs. Thank you!"*
