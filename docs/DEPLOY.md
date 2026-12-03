# Deploying ShiftCall

One Docker image (the repo's `Dockerfile`) contains the API and the built web UI. The recommended free
host is a **Hugging Face Space**; **Render** is the fallback. If you want the UI on **Vercel**, point it
at either backend.

Total time: about 15 minutes, all free tiers.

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

Without it the demo still works in text mode with the rule-based extractor. Do **not** add SMTP or
Twilio secrets to a public demo unless you set `MAIL_REDIRECT_TO` to your own address.

### 3. Let GitHub deploy it on every push
1. On huggingface.co: avatar → **Settings** → **Access Tokens** → **Create new token** →
   type **Write** → name `github-deploy` → **Create** → copy it.
2. On GitHub, open this repository → **Settings** → **Secrets and variables** → **Actions**.
3. Tab **Secrets** → **New repository secret** → name `HF_TOKEN`, paste the token → **Add secret**.
4. Tab **Variables** → **New repository variable** → name `HF_SPACE`, value `<your-hf-username>/shiftcall` → **Add variable**.
5. **Actions** tab → **Deploy to Hugging Face Space** → **Run workflow** (or just push to `main`).

The workflow pushes the repo to the Space with a Space-specific README
(`deploy/huggingface/README.md`, which declares `sdk: docker` and `app_port: 7860`).

### 4. Watch it build
Back in the Space, the **Logs** tab shows the Docker build (about 3–5 minutes the first time).
When it says *Running*, open `https://<your-hf-username>-shiftcall.hf.space`.

### 5. Point the README badge at it
Edit the **Live demo** badge link at the top of `README.md` to your Space URL and push.

**Notes**
- Free Spaces sleep after a period without visitors; the first visit wakes it (about 30 s). The
  11:00 IST schedule only fires while the Space is awake, so use **Run roster check now** for demos.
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
- [ ] About page shows which parts are live and which are simulated
- [ ] Call simulator: a typed reply produces a structured outcome
- [ ] With `GROQ_API_KEY`: **Speak** works and the transcript shows an English translation
