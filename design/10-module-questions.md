# Life OS — Module Requirements Worksheet

Answer inline. Format: `P1=b`, `P2=a+c`, free text allowed anywhere.
`(rec)` = recommended default; skip questions where you agree.
Anything marked **FLEX** changes the schema, so answer it even if briefly.

---

## 0. Cross-cutting (answer these first)

**C1. Flexibility model** — how should "add/change a field" work?
- a) Fixed columns + a `meta_json` blob on every entity; promote a field to a real column when it proves useful **(rec)**
- b) Configurable vocabulary tables (user-defined statuses, kinds, categories) + `meta_json`
- c) Full custom-fields/EAV engine (any entity, any field, UI editor)
- d) Fixed schema only; schema changes are code changes
Answer:

**C2. Capture** — how do you want to get things in?
- a) One global inbox; triage later **(rec)**
- b) Module-specific quick-add everywhere
- c) Both
Answer:

**C3. Today layout**
- a) Fixed, curated layout **(rec)**
- b) Configurable widgets (drag/on-off)
- c) Minimal (single list of what's next)
Answer:

**C4. Notifications**
- a) In-app only **(rec)**
- b) ntfy (self-hosted push to phone)
- c) Email
- d) Telegram
- e) More than one: ______
Answer:

**C5. Search scope**
- a) Metadata/titles of all records **(rec)**
- b) + journal body text
- c) + every text field (transactions notes, reading notes, etc.)
Answer:

**C6. What must be user-configurable without code?** (pick all)
- [ ] statuses/vocabularies
- [ ] categories & tags
- [ ] measurement kinds
- [ ] custom fields per entity
- [ ] nav order/visibility
- [ ] Today widgets
- [ ] recurrence presets
- [ ] import column mappings
- [ ] dashboards/charts
- [ ] other: ______
Answer:

**C7. What would make you stop using this system?** (the most useful answer in this file)
Answer:

**C8. Devices & UI**
- Phone OS: ______
- Tablet? ______
- Desktop OS: ______
- UI language: a) English b) Czech c) mixed (Czech domain terms)
- Density: a) compact b) spacious
- Theme: a) dark default b) light default c) system
Answer:

---

## 1. Plan

**P1. Core unit** — what lives in this module?
- a) Tasks only
- b) Tasks + habits
- c) Tasks + habits + deadlines + chores + renewals **(rec)**
- d) Also goals/projects as first-class
Answer:

**P2. Hierarchy**
- a) Areas → Goals → Projects → Tasks **(rec)**
- b) Projects → Tasks (no goals)
- c) Flat list + tags
- d) Areas → Projects → Tasks
Answer:

**P3. Priority model**
- a) P0–P3 + optional due **(rec)**
- b) Eisenhower (urgent/important)
- c) No priority, only dates
- d) Custom labels
Answer:

**P4. Time semantics**
- a) Due date only
- b) Scheduled day/time only
- c) Both due and scheduled **(rec)**
- d) + time estimates and capacity per day
Answer:

**P5. Recurrence** (pick all that you need)
- [ ] Simple presets (daily/weekly/monthly)
- [ ] Full RRULE ("every 2nd Monday")
- [ ] Floating: "every N days after last done" (chores/maintenance) **(rec)**
- [ ] Natural language input ("every other Friday")
Answer:

**P6. Habits**
- a) Binary done/not done **(rec)**
- b) Count/quantity (e.g. 3×/week, 8 glasses)
- c) Both
- [ ] Track skip reason
- [ ] Track streaks
- [ ] Allow multiple completions per day
Answer:

**P7. Views**
- a) List/grouped list **(rec)**
- b) Board (kanban)
- c) Calendar
- d) All of the above
Answer:

**P8. Structure**
- a) Subtasks yes, dependencies no **(rec)**
- b) Neither
- c) Both
Answer:

**P9. Workflow states**
- a) inbox / todo / doing / waiting / done **(rec)**
- b) inbox / next / waiting / someday / done (GTD)
- c) todo / done only
- d) Custom statuses
Answer:

**P10. FLEX — what must be changeable later without code?**
Answer:

---

## 2. Time

**T1. Calendar sources**
- a) Google via secret ICS (read-only, zero OAuth) **(rec for v1)**
- b) Google Calendar API
- c) ownCloud CalDAV
- d) Local calendars only
Answer:

**T2. Write access**
- a) Read-only everywhere **(rec)**
- b) Local calendars only; optional one-way push to a dedicated Google calendar
- c) Full two-way sync
Answer:

**T3. Views**
- a) Agenda + month **(rec)**
- b) + week grid
- c) + day timeline
Answer:

**T4. Time blocking** — drag tasks into the calendar?
- a) Yes, local blocks only **(rec)**
- b) Yes, writes to Google
- c) No
Answer:

**T5. Actual time tracking**
- a) Derived from events/tasks/reviews **(rec)**
- b) Manual start/stop timer
- c) Both
- d) None
Answer:

**T6. Event fields you care about** (pick all)
- [ ] title/time/location
- [ ] description
- [ ] attendees
- [ ] conference link
- [ ] reminders
- [ ] color/calendar
- [ ] attachments
Answer:

**T7. Daily plan**
- a) Auto "plan my day" suggestion each morning **(rec)**
- b) Manual only
- c) None
Answer:

**T8. Defaults** — week starts Monday? Working hours? Timezone Europe/Prague?
Answer:

---

## 3. Money

**M1. Accounts**
- a) George checking only
- b) George + cash **(rec)**
- c) + savings
- d) + investments/loans
Answer:

**M2. Currencies**
- a) CZK only **(rec)**
- b) CZK + EUR
- c) Multi-currency with rates
Answer:

**M3. Import priority** (rank 1–3)
- [ ] CSV/statement upload
- [ ] Email notification parsing
- [ ] PSD2 aggregator
Answer:

**M4. Budgeting style**
- a) Monthly per-category budgets **(rec)**
- b) Envelopes (carry over)
- c) Zero-based
- d) Tracking only, no budgets
Answer:

**M5. Net worth** — track assets/liabilities?
- a) No, expenses only **(rec for v1)**
- b) Yes, simple asset/liability list
- c) Later
Answer:

**M6. Categories**
- a) Fixed starter set, editable **(rec)**
- b) Custom tree
- c) Auto-rules + manual override only
Answer:

**M7. Recurring / subscriptions**
- a) List + alert before charge **(rec)**
- b) + cashflow forecast
- c) None
Answer:

**M8. Receipts & documents**
- a) Optional photo/PDF attach **(rec)**
- b) None
- c) Full archive with OCR
Answer:

**M9. Shared expenses** (roommates/family)
- a) No, personal only **(rec)**
- b) Yes, simple split tracking
Answer:

**M10. Reports you actually want**
Answer:

---

## 4. Body

**B1. Metrics** (pick all you will really log)
- [ ] sleep hours
- [ ] mood
- [ ] energy
- [ ] weight
- [ ] body fat / waist
- [ ] steps
- [ ] resting HR
- [ ] HRV
- [ ] blood pressure
- [ ] other: ______
Answer:

**B2. Devices** — what produces data automatically?
Answer:

**B3. Nutrition depth**
- a) Calories only
- b) Calories + macros **(rec)**
- c) Full food log with barcode lookup
- d) Free-text notes only
Answer:

**B4. Workouts**
- a) Log only (type, duration, notes) **(rec)**
- b) + RPE/load
- c) + training plan/periodization
- d) + PRs/records
Answer:

**B5. Body goals** (pick all)
- [ ] weight target
- [ ] strength PRs
- [ ] judo competition prep
- [ ] general health/consistency
- [ ] none
Answer:

**B6. Medical**
- a) Skip for now **(rec)**
- b) Vaccinations + insurance expiry only
- c) + lab results
- d) + documents (requires encryption first)
Answer:

**B7. Manual vs auto** — for each metric you picked, will it come from journal, device, or a form?
Answer:

---

## 5. Mind

**N1. Journal frontmatter fields you'll actually fill** (pick all)
- [ ] mood
- [ ] energy
- [ ] sleep_hours
- [ ] weight_kg
- [ ] gratitude
- [ ] highlight of the day
- [ ] wins
- [ ] weather/place
- [ ] other: ______
Answer:

**N2. Journal cadence**
- a) Daily **(rec)**
- b) Most days
- c) Weekly
- d) Free-form
Answer:

**N3. Review structure**
- a) Daily + weekly **(rec)**
- b) Daily only
- c) Daily + weekly + monthly/quarterly
Answer:

**N4. Reading/media** (pick types)
- [ ] books
- [ ] papers
- [ ] films/series
- [ ] courses
- [ ] podcasts
- [ ] articles
- [ ] Track: rating / notes / quotes / progress
Answer:

**N5. Learning** — what do you want spaced repetition for?
- [ ] languages: ______
- [ ] driving theory
- [ ] professional certs: ______
- [ ] university only
- [ ] other: ______
Answer:

**N6. Skills** — beyond the math skill tree, what else?
Answer:

**N7. Ideas/links inbox** — capture links and ideas in the app?
- a) No, Obsidian owns this **(rec)**
- b) Yes, lightweight queue
Answer:

**N8. Weekly review questions** — what should it ask you?
Answer:

---

## 6. Life

**L1. Contacts**
- a) Birthdays only **(rec)**
- b) + "last talked" / cadence reminders
- c) + gift ideas and notes
- d) Full CRM
Answer:

**L2. Documents & expiries** (pick all)
- [ ] ID/passport
- [ ] insurance
- [ ] contracts (rent, phone, gym)
- [ ] warranty receipts
- [ ] other: ______
- [ ] Store files in the app, or only reminders?
Answer:

**L3. Inventory**
- a) Electronics + warranties only **(rec)**
- b) Everything valuable
- c) None
Answer:

**L4. Home**
- [ ] chores
- [ ] bills
- [ ] maintenance schedule
- [ ] none
Answer:

**L5. Vehicles** — bike/car/motorbike? Which maintenance?
Answer:

**L6. Life admin you keep forgetting** (renewals, appointments, taxes, ...)
Answer:

---

## 7. Study (existing domain)

**S1. Integration depth**
- a) Keep separate **(rec)**
- b) Courses become projects; assignments become tasks
- c) Deep integration (grades + tasks + calendar together)
Answer:

**S2. Timetable**
- a) ICS into the calendar module if available **(rec)**
- b) Separate study timetable view
- c) None
Answer:

**S3. Exams**
- a) Deadlines only **(rec)**
- b) Spaced study plan per exam
- c) Both
Answer:

**S4. Keep grades/scholarship/skills views?**
Answer:

---

## 8. Integrations

**I1. Rank by importance for the first 3 months**
1 = ______ 2 = ______ 3 = ______
Google Calendar · Gmail · George · Strava/Fitbit · ownCloud CalDAV · SIS timetable

**I2. Google Calendar write access?**
- a) No, read-only **(rec)**
- b) Yes, one-way push
- c) Yes, two-way
Answer:

**I3. What must Gmail extract?** (pick all)
- [ ] bank transaction notices
- [ ] receipts/invoices
- [ ] deadlines/confirmations
- [ ] package tracking
- [ ] other: ______
Answer:

**I4. George** — does your account export CSV? Are email notifications on? Would you use a PSD2 aggregator?
Answer:

**I5. Health device + app** (e.g. Garmin/Apple/Fitbit/phone-only)
Answer:

**I6. University** — SIS timetable ICS? Moodle? Anything else to pull?
Answer:

**I7. Privacy red lines** — what must never leave the server or go to a third party?
Answer:

---

## 9. Flexibility specifics

**F1. If a domain changes shape in 3 months, what must be possible without a code change?**
Answer:

**F2. `meta_json` per entity — do you want an "extra fields" UI, or is JSON in the DB enough?**
Answer:

**F3. Experimental modules** — flag per module so half-built features can live behind a switch?
- a) Yes **(rec)**
- b) No
Answer:

**F4. Module template** — are you OK with every domain having the same 10-item Definition of Done?
- a) Yes **(rec)**
- b) No, allow lighter domains
Answer:

**F5. What would make you add a whole new module in the future?** (example: travel, pets, car)
Answer:
