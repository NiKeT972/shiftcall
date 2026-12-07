# Deploying ShiftCall

One Docker image (the repo's `Dockerfile`) contains the API and the built web UI. The recommended free
host is a **Hugging Face Space**; **Render** is the fallback. If you want the UI on **Vercel**, point it
at either backend.

The Docker image defaults to manual runs, simulated calls, local Outbox mail, and no stored audio.
The one-command local setup still enables the IST scheduler by default.

The [public demo](https://shiftcall-zhhw.onrender.com) uses the Render fallback below.

---

## A. Hugging Face Space (recommended)

### 1. Create the Space
1. Sign in at huggingface.co (create a free account if needed).
2. Click your avatar → **New Space**.
3. **Space name:** `shiftcall`. **License:** any. **SDK:** choose **Docker** → **Blank**.
4. **Hardware:** *CPU basic · free*. **Visibility:** Public.
5. Click **Create Space**. Leave the page open.

### 2. Add the secrets (optional but recommended)
In the Space: **Settings** → **Variables and secrets** → **New secret**:

| Name | Value |
|---|---|
| `GROQ_API_KEY` | your key from console.groq.com → API Keys (enables speech + LLM) |

Without it the demo still works in text mode with the rule-based extractor. Keep `CALL_MODE=text`,
`MAIL_MODE=local`, and `TWILIO_ENABLED=false` for the public demo.

### 3. Let GitHub deploy it on every push
1. On huggingface.co: avatar → **Settings** → **Access Tokens** → **Create new token** →
   type **Write** → name `github-deploy` → **Create** → copy it.
   Use a fine-grained token with write access to this Space if available.
2. On GitHub, open this repository → **Settings** → **Secrets and variables** → **Actions**.
3. Tab **Secrets** → **New repository secret** → name `HF_TOKEN`, paste the token → **Add secret**.
4. Tab **Variables** → **New repository variable** → name `HF_SPACE`, value `<your-hf-username>/shiftcall` → **Add variable**.
5. **Actions** tab → **Deploy to Hugging Face Space** → **Run workflow** (or just push to `main`).

The workflow commits the Docker runtime files and the Space-specific README to the existing `main`
branch of the Space. Its deploy commits retain the Space's history.

### 4. Watch it build
Back in the Space, the **Logs** tab shows the Docker build (about 3–5 minutes the first time).
When it says *Running*, open `https://<your-hf-username>-shiftcall.hf.space`.

### 5. Point the README badge at it
Edit the **Live demo** badge link at the top of `README.md` to your Space URL and push.

**Notes**
- Free Spaces sleep after a period without visitors. The first visit wakes the service. Use
  **Run roster check now** to seed the current day's attendance and start the demo.
- The SQLite database lives inside the container and is re-seeded when the Space restarts.
- Microphone access in the simulator needs HTTPS, which `*.hf.space` provides.

---

## B. Render (fallback)

1. Sign in at render.com with GitHub.
2. **New** → **Blueprint** → pick this repository → Render reads `render.yaml` → **Apply**.
3. When asked, fill `GROQ_API_KEY` (optional) and leave `CORS_ORIGINS` empty unless you use Vercel.
4. Wait for the build, then open the `https://shiftcall-xxxx.onrender.com` URL.

The free plan sleeps after 15 minutes idle; the first request takes up to a minute to wake it.

---

## C. Frontend on Vercel (optional)

Only needed if you want the UI on its own domain; the backend above already serves the UI.

1. Sign in at vercel.com with GitHub → **Add New…** → **Project** → import this repository.
2. **Root Directory:** `frontend` (Vercel detects Vite; `frontend/vercel.json` adds the SPA rewrite).
3. **Environment Variables:** `VITE_API_BASE` = your backend URL, e.g. `https://<user>-shiftcall.hf.space` (no trailing slash).
4. **Deploy**, and copy the Vercel URL.
5. On the backend (Space secrets or Render env vars) set `CORS_ORIGINS` to that Vercel URL, e.g.
   `https://shiftcall.vercel.app`, and restart it.

Live updates (Server-Sent Events) and the simulator WebSocket go straight to the backend URL.

---

## D. Run the image yourself

```bash
docker build -t shiftcall .
```

```bash
docker run --rm -p 7860:7860 --env-file .env shiftcall
```

Open http://localhost:7860.

---

## Checklist after deploying
- [ ] `/api/health` returns `{"ok": true, ...}`
- [ ] Today page: **Run roster check now** animates the graph and fills the call queue
- [ ] Run it again without resetting. It should place zero duplicate calls. On a working day,
      verify the first run skipped approved leave, weekly offs, and completed check-ins.
- [ ] In Calls and Escalations, match a retry to its first unanswered attempt. If it remains
      unreachable, confirm its Branch Manager received the captured alert in Outbox.
- [ ] About page shows which parts are live and which are simulated
- [ ] Open the hosted Call simulator and confirm that a typed reply produces a structured outcome
      via the deployed WebSocket
- [ ] Build and download a daily, weekly, and monthly report. Open both the Excel and PDF files.
- [ ] With `GROQ_API_KEY`: **Speak** works and the transcript shows an English translation
