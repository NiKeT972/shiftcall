# Real phone calls with a Twilio trial (optional)

ShiftCall works fully without this. Twilio only lets you hear the agent on a real phone.

## What a trial account allows

- Calls only to numbers you have verified in the Twilio console.
- A short "trial account" message plays before every call; press a key to continue.
- A small free credit; each test call costs a few cents of it.

ShiftCall therefore never dials a staff member's number. Every real call goes to
`TWILIO_TEST_TO_NUMBER` (your own verified phone) and you play the staff member.

## Steps

1. Sign up at twilio.com, verify your mobile number, and claim the free trial phone number.
2. Copy the **Account SID** and **Auth Token** from the console dashboard.
3. Make the backend reachable from the internet so Twilio can call its webhooks:
   - deployed: use your Hugging Face Space URL, or
   - local: `cloudflared tunnel --url http://localhost:8000` and copy the `https://…trycloudflare.com` URL.
4. In `.env`:

   ```
   TWILIO_ENABLED=true
   TWILIO_ACCOUNT_SID=AC...
   TWILIO_AUTH_TOKEN=...
   TWILIO_FROM_NUMBER=+1...        # the Twilio number
   TWILIO_TEST_TO_NUMBER=+91...    # your verified phone
   PUBLIC_BASE_URL=https://...     # from step 3
   GROQ_API_KEY=...                # needed to transcribe what you say
   ```

5. Restart ShiftCall. The **Call simulator** page now shows **Call my phone**. Pick a staff member and a
   language, press it, answer your phone and reply as that person. The transcript and outcome appear
   on the page and in the Calls log.

Optional: `CALL_MODE=twilio` makes scheduled runs ring your phone for the first
`TWILIO_MAX_CALLS_PER_RUN` people (default 1); everyone else in that run stays in text mode.

## How it works

`backend/app/voice/twilio_calls.py` uses the plain REST API (no SDK):

| Step | Endpoint |
| --- | --- |
| Start the call with answering-machine detection | `POST /Calls.json` |
| Call answered (or voicemail detected) | `POST /twilio/voice/{key}` |
| Agent speaks (`<Play>` of the edge-tts audio, or `<Say>`), then `<Record>` | `POST /twilio/next/{key}` |
| Reply recorded: download, transcribe with Whisper, **delete the recording** | `POST /twilio/recorded/{key}` |
| No answer / busy / hung up | `POST /twilio/status/{key}` |

Every webhook is checked against the `X-Twilio-Signature` header using your auth token, so a request
that did not come from Twilio is rejected. `PUBLIC_BASE_URL` must be exactly the URL Twilio calls.

Latency on a phone is higher than in the browser simulator (Twilio records until you pause, then the
reply is downloaded and transcribed), typically 2–4 seconds per turn.
