# LifeSpring AI Agent

A standalone AI agent for LifeSpring's communication team. It is fed by the
corrected LifeSpring knowledge base (`knowledge_base.md` — the 8 Shrobon
sections with the updated 9 Dec 2026 professionals list, red-marked /
unavailable professionals excluded, plus the full Communication Team SOP),
replies like a human executive following that SOP, stores every conversation
and lead in a backend database you can extract data from, and is code-ready
to connect to LifeSpring's Meta Business Suite (Messenger / Instagram /
WhatsApp) through Meta's official APIs.

> This is **not** Muse embedded in Business Suite. It is a separate agent
> app. Nothing is connected to any live LifeSpring account yet, and no
> password is used anywhere — Meta access is official API tokens only
> (see `SETUP.md`).

## Run it now (zero cost, no installs)

Requires Python 3.9+ only — no packages to install.

```bash
cd ~/workspace/lifespring-ai-agent
python3 app.py
```

Then open:

- **Test chat** — http://localhost:8765/ — talk to the agent as a customer
- **Admin backend** — http://localhost:8765/admin — password `lifespring-admin`
  (change it in `.env` before any real use)

Try in the chat: `আসসালামু আলাইকুম` · `fees koto?` ·
`Panthapath branch e psychiatrist ke ke ache?` ·
`Dr. Kushal er appointment nite chai` · `human er sathe kotha bolbo`

## Two modes — read this

| Mode | When | What replies |
|---|---|---|
| **DEMO** (default) | No model API key in `.env` | Built-in rule engine answering from the knowledge base: greeting, services, branches, fees, professionals by branch/role, booking flow, emergency, handover. Free, works offline. It is **not** the full AI model — free-form conversation is limited. |
| **MODEL** | `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` set in `.env` | An AI model composes replies from retrieved knowledge-base sections + the SOP system prompt. Much more natural, handles free-form Bangla/English. Costs a small amount per message (see Costs). |

The active mode is shown on the test-chat page and in the admin header.
Guardrails (emergency protocol, unavailable-professional block, fee rule,
human handover) run in **both** modes, before/after any model call.

### Turn on MODEL mode

```bash
cp .env.example .env
# edit .env and add ONE of:
#   OPENAI_API_KEY=sk-...        (https://platform.openai.com/api-keys)
#   ANTHROPIC_API_KEY=sk-ant-... (https://console.anthropic.com/settings/keys)
python3 app.py
```

## What the agent does

- Replies in Bangla script when the customer writes Bangla or Banglish
  (roman Bangla) — never in roman Bangla; English input gets English.
- SOP greeting, empathy and information-collection scripts.
- Triage: problem type → psychiatrist vs counselling vs child care;
  branch suggestion by location; online option.
- Professionals: **only** the 71 available professionals in the knowledge
  base are ever named. Dr. Kushal, Dr. Touhida Ferdousi and every other
  unavailable professional are blocked by name and can never appear in a
  reply — if a customer asks for one, the agent says they are not on the
  current available list and offers available alternatives.
- Fees: a specific fee is quoted only when the knowledge base lists it for
  that professional (always "+ 5% VAT"). Otherwise the agent asks for the
  customer's contact number so the communication team can follow up —
  it never invents a fee.
- Booking flow: name + mobile capture, 50% advance via bKash, confirmation
  SMS carries the refund policy (the agent never quotes refund terms).
- Lead capture: name/phone shared in chat is saved automatically as a lead
  (name, phone, branch, concern, suggested professional, status).
- Human handover: customer asks for a human, complaint/refund, emergency,
  or two unclear messages → conversation flagged, auto-reply stops,
  executive takes over from the admin panel.
- Emergency / self-harm: SOP section 7 protocol — empathy, nearest
  hospital / mental health hospital guidance, immediate human handover,
  no booking flow. Never diagnoses, never advises medication.

## Admin backend (data extraction)

http://localhost:8765/admin — login with `ADMIN_PASSWORD` from `.env`
(default `lifespring-admin`, change it).

- Dashboard counts: chats today/total, leads today/total, open handovers.
- Leads table + **Export leads CSV** (name, phone, branch, concern,
  suggested professional, status, channel, timestamps).
- Conversations list, read any full conversation, **Export conversations
  CSV** (every message with channel, intent, handover flag).
- Data lives in `agent.db` (SQLite) beside the code — back it up like any
  business database. CSVs include a BOM so Bangla opens correctly in Excel.

## Project layout

```
app.py            web server: test chat, admin panel, APIs, webhook routes
agent.py          chat engine: guardrails, demo rules, model mode, SOP prompt
kb.py             knowledge-base parser (sections, professionals, retrieval)
meta.py           Messenger / Instagram / WhatsApp webhooks + sending
db.py             SQLite: conversations, messages, leads
knowledge_base.md the agent's knowledge base (corrected LifeSpring KB + SOP)
static/           chat.html (test chat), admin.html (backend panel)
tests/            scripted verification (python3 tests/test_agent.py)
.env.example      every configuration variable, explained
SETUP.md          exact Meta go-live steps, hosting, honest costs
```

## Updating the knowledge base

Edit `knowledge_base.md` (keep the same heading structure — especially
section 5's `## Branch` / `### Role` / one-entry-per-block format) and
restart the server. If a professional becomes unavailable, remove their
entry **and** add their name to `BLOCKED_NAMES` in `kb.py` so they can
never be named again. When the Shrobon knowledge base or SOP changes,
regenerate the corrected markdown the same way it was made on 13 Dec 2026
and replace the file.

## Safety rules (built in, do not remove)

1. Emergency/self-harm → SOP emergency script + human handover, always.
2. Unavailable professionals are never named or offered.
3. No diagnosis, no medication advice, no promise of cure or emergency help.
4. No invented professional, fee, or schedule.
5. Minimum personal data; one client's information is never shared with another.

## Costs (honest)

- **Demo mode:** free.
- **Model mode:** pay-per-message to OpenAI/Anthropic. A typical reply with
  knowledge-base context is a fraction of a US cent to ~1–2 cents with a
  small model (e.g. gpt-4o-mini class); a few hundred chats/day is a few
  dollars a month. Check current pricing before budgeting.
- **Hosting:** any small VPS / cloud app host, roughly $5–15/month.
- **Meta:** Messenger/Instagram messaging API is free. WhatsApp Cloud API
  charges per conversation (Meta's rate card, varies by country/category;
  service conversations inside the 24-hour window are the cheapest).
- **Meta app review:** free, but takes time — see `SETUP.md`.

## Verify it yourself

```bash
python3 tests/test_agent.py
```

Runs the required scenarios through the real HTTP API (Bangla greeting, fee
question, Panthapath psychiatrists, asking for Dr. Kushal, emergency,
lead capture, human handover, admin + CSV, webhook verification) and
prints the actual replies.
