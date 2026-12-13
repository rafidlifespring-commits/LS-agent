# SETUP — going live on LifeSpring's Meta Business Suite

The agent code is ready. What remains is Meta's official access process.
**Never give anyone the Facebook/Business Suite password** — Meta only
allows this through a developer app + tokens + app review. Anyone asking
for the password is doing it wrong.

## Step 0 — Put the agent on a public HTTPS address

Meta webhooks must reach the agent over public HTTPS.

Options (pick one):
- Small VPS (DigitalOcean / Hetzner / Vultr, ~$5–12/month): install Python 3,
  copy this folder, run behind Caddy or nginx for automatic HTTPS.
- Cloud app host (Render / Railway / Fly.io): deploy the folder, set the
  start command to `python3 app.py`, set env vars from `.env.example`.
  Note: SQLite file must be on a persistent disk, or move to hosted Postgres
  later if volume grows.

Set in `.env` on the server: `ADMIN_PASSWORD` (strong, changed from default),
a model API key for MODEL mode, and the Meta variables below as you get them.
Your webhook URLs will be:

- Messenger + Instagram: `https://YOUR-DOMAIN/webhook/meta`
- WhatsApp: `https://YOUR-DOMAIN/webhook/whatsapp`

## Step 1 — Meta developer app (LifeSpring Business Manager)

1. Go to https://developers.facebook.com → My Apps → Create App.
   Type: **Business**. Attach it to LifeSpring's Business Manager.
2. In the app, add products: **Messenger**, **Instagram** (Instagram Graph
   API / messaging), **WhatsApp**.
3. App Settings → Basic: note the **App Secret** → `.env` `META_APP_SECRET`.
4. Invent a verify token string → `.env` `META_VERIFY_TOKEN`
   (you paste the same string into Meta's webhook form).

## Step 2 — Business verification

Business Settings → Security Centre → **Business Verification** for
LifeSpring (trade licence / utility bill / bank statement as Meta asks).
Messaging permissions at scale require a verified business. This can take
days — start it first, in parallel with everything else.

## Step 3 — Messenger (Facebook Page)

1. App → Messenger → Settings: connect LifeSpring's Facebook Page,
   generate a **Page Access Token** → `.env` `PAGE_ACCESS_TOKEN`.
2. Webhooks: callback URL `https://YOUR-DOMAIN/webhook/meta`, verify token
   = your `META_VERIFY_TOKEN`, subscribe to `messages` (and
   `messaging_postbacks` if wanted). Subscribe the Page to the app.
3. Test with a personal account that has a role on the app (works before
   app review for app-role users only).

## Step 4 — Instagram

1. LifeSpring's Instagram must be a Professional (Business/Creator) account
   linked to the Facebook Page.
2. App → Instagram → connect the account; messaging uses the same webhook
   URL (`/webhook/meta`) and usually the same Page token
   (`INSTAGRAM_ACCESS_TOKEN` in `.env` only if Meta issues a separate one).
3. Subscribe to Instagram `messages` webhook field.

## Step 5 — WhatsApp Cloud API

1. App → WhatsApp → API Setup: add/verify LifeSpring's WhatsApp business
   number (a number not already on the WhatsApp consumer app, or migrate it).
2. Note the **Phone Number ID** → `.env` `WHATSAPP_PHONE_NUMBER_ID`.
3. Create a **System User** in Business Settings with WhatsApp permissions
   and generate a permanent token → `.env` `WHATSAPP_TOKEN`
   (the temporary 24-hour token is only for first tests).
4. WhatsApp → Configuration: webhook callback
   `https://YOUR-DOMAIN/webhook/whatsapp`, same verify token, subscribe to
   `messages`.
5. WhatsApp pricing: per-conversation charges apply (Meta rate card).
   Replies inside the 24-hour customer-service window are service
   conversations; marketing/utility templates outside it cost more.

## Step 6 — App review (the gate to real customers)

Before review, only people with a role on the app can message the agent.
For the public, submit App Review requesting:

- `pages_messaging` — Messenger replies
- `instagram_manage_messages` — Instagram replies
- `whatsapp_business_messaging` — WhatsApp replies
- (`pages_manage_metadata`, `business_management` if Meta asks during setup)

Prepare for review:
- A screen recording showing a customer messaging the Page and the agent
  replying, plus the human-handover behaviour.
- Clear use-case text: mental-health appointment assistance following the
  LifeSpring SOP, human handover for emergencies/complaints, no diagnosis.
- Privacy policy URL (LifeSpring website) covering chat data storage.
- Test credentials/instructions so Meta's reviewer can try it.

Review typically takes days to a few weeks and may come back with questions.
Nobody — not us, not an agency — can skip or guarantee it.

## Step 7 — Go-live checklist

- [ ] `.env` on server: strong `ADMIN_PASSWORD`, model key, all Meta tokens
- [ ] `META_ALLOW_UNSIGNED` **removed** (signature verification enforced)
- [ ] HTTPS working; webhook verify handshake passes in Meta dashboard
- [ ] Test each channel end-to-end; confirm chats + leads appear in /admin
- [ ] Confirm emergency message flags handover in admin; team knows the
      handover routine (who watches /admin, how fast they reply)
- [ ] Daily backup of `agent.db`; CSV export routine for the team
- [ ] Knowledge base owner assigned: fees/professionals change → update
      `knowledge_base.md`, restart, spot-check replies

## Honest costs summary

| Item | Cost |
|---|---|
| This agent code | Built; no licence fee |
| Hosting | ~$5–15/month |
| AI model (MODEL mode) | Fraction of a cent to ~1–2¢ per reply with a small model; check provider pricing |
| Messenger / Instagram API | Free |
| WhatsApp Cloud API | Per-conversation (Meta rate card, by country/category) |
| Meta app review + business verification | Free, but time (days–weeks) |

## What still needs a human decision

- Which model/provider and monthly budget cap.
- Who on the communication team owns handovers and the admin panel.
- Whether WhatsApp number is new or migrated from the current one
  (migration removes it from the consumer app — plan the switch).
- Privacy policy + data-retention period for stored chats/leads.
