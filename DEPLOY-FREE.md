# Deploy the LifeSpring AI Agent for FREE (public test link)

The agent uses only the Python standard library and reads its port from the
environment, so it runs on free hosting with no changes.

## Option A — Render (recommended, easiest)

Render's free web service gives you a public link like
`https://lifespring-ai-agent.onrender.com`. Free services sleep after
~15 minutes without visitors; the first visit after sleep takes about
30–60 seconds to wake up. Fine for team/management testing.

Steps:
1. Create a free account at https://render.com (sign in with GitHub or email).
2. Put this agent folder in a GitHub repository (private is fine):
   - Create a free GitHub account if needed, create a new repository,
     upload all files from this folder.
3. In Render: **New + → Web Service → connect your GitHub repo**.
4. Settings: Runtime **Python 3**, Build Command: leave empty or
   `echo ok`, Start Command: `python app.py`, Instance type: **Free**.
   (The included `render.yaml` sets this up automatically if you choose
   "Blueprint" instead.)
5. In **Environment**, set `ADMIN_PASSWORD` to a strong password of your
   choice (do not keep the default). Add `OPENAI_API_KEY` or
   `ANTHROPIC_API_KEY` later if you want full AI mode.
6. Click **Create Web Service**. After a minute you get your public link.
   - Test chat: `https://your-link.onrender.com/`
   - Admin: `https://your-link.onrender.com/admin`

Note: on the free plan the database file resets when the service restarts
or redeploys, so treat stored leads as test data until you move to paid
hosting with a persistent disk/database.

## Option B — Hugging Face Spaces (also free)

Create a free account at https://huggingface.co, create a **Docker** Space,
upload this folder with a small Dockerfile that runs `python app.py` on
port 7860. Spaces also sleep when idle on the free tier.

## Option C — Your own PC + tunnel (free, temporary)

Run `python app.py` on your PC and expose it with a free tunnel
(e.g. Cloudflare Tunnel). The link works only while your PC stays on.
Good for a one-day demo, not for real use.

## Before sharing the link

- Change `ADMIN_PASSWORD` from the default.
- Demo mode answers from rules; add a model API key for natural replies.
- This public link is for testing. Connecting the real Facebook Page
  still needs Meta app review (see SETUP.md).
