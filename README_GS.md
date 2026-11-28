# GRAMSURAKSHA backend (additive: your DISASTERMATRIX files and database are untouched)

Files: `gs_core.py` (database, validation, weather, legacy import), `gs_alerts.py` (trend rules, SMS/WhatsApp),
`gs_api.py` (FastAPI, thin), `fetch_elevation.py`, `streamlit_gs_page.py`, `arduino_uno_gramsuraksha/` (main), `optional_esp32/` (not used), `static/index.html` (the website).

## 1. Install and run
```
pip install -r requirements-gs.txt
set GS_ADMIN_TOKEN=a-long-random-string        (PowerShell: $env:GS_ADMIN_TOKEN="...")
uvicorn gs_api:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000 . The page detects the API and switches from "Simulated" to "Live hardware" by itself.
A new file `data/gramsuraksha.db` is created. Tables are only ever `CREATE IF NOT EXISTS`.

## 2. Register a device (your Arduino Uno via the Bluetooth bridge)
```
curl -X POST localhost:8000/api/devices/register -H "X-Admin-Token: $GS_ADMIN_TOKEN" -H "Content-Type: application/json" -d "{\"id\":\"uno-tank-1\",\"name\":\"Tank station\",\"city\":\"chennai\"}"
```
The token is shown once. Give it to `gs_bt_bridge.py` (`--token`), or set `GS_DEVICE_ID` / `GS_DEVICE_TOKEN` and call `streamlit_gs_page.forward(reading)` from `app.py` for your USB-serial readings.
Ingest rules: JSON per `arduino_lab.py`; `null` for missing values; out-of-range or non-numeric values are rejected with 422; `"source"` may be hardware, manual or simulation.

## 3. Copy your existing history in (read-only)
`python -c "import gs_core;c=gs_core.connect();print(gs_core.legacy_import(c,'data/YOUR_OLD.db'))"`
It finds a table with a `water_level_cm` column and a timestamp column. I have not seen your schema, so check the count it prints.

## 4. Real elevation
`python fetch_elevation.py` (internet needed, about 100 API calls) writes `terrain_data.js`. Copy it to `static/`. The 3D map then uses 48x48 cells of 100 m from Copernicus DEM GLO-90 via Open-Meteo (credit them). Sea is 0 m: there is no bathymetry in this data.

## 5. Alerts (SMS / WhatsApp via Twilio)
Default is DRY-RUN: messages are logged and nothing is sent. To go live set `GS_ALERTS_ENABLED=1` plus the Twilio variables in `.env.gs.example`.
Recipients are added by you only (people must have agreed to receive messages; the page has no public sign-up form so nobody can enrol someone else's number):
```
curl -X POST localhost:8000/api/alerts/recipients -H "X-Admin-Token: $GS_ADMIN_TOKEN" -H "Content-Type: application/json" -d "{\"name\":\"Teacher\",\"channel\":\"sms\",\"phone\":\"+919876543210\",\"consent\":true}"
```
Rule: a warning when the straight-line trend would reach 18 cm within 10 readings; an alert when depth is at or above 18 cm; one message per episode, reminders every 30 minutes while above the level, re-armed when depth falls below 14.4 cm.
Only hardware or manual readings can trigger alerts, never simulation. Twilio WhatsApp needs an approved sender or the sandbox, and a Twilio account incurs charges.

## 6. GRAMSURAKSHA AI (real model, key stays on the server)
Set one provider in the environment (see `.env.gs.example`):
`GS_AI_PROVIDER=anthropic` + `ANTHROPIC_API_KEY=...` (default model `claude-sonnet-5-5`), or `GS_AI_PROVIDER=openai` + `OPENAI_API_KEY=...` (default `gpt-4o-mini`). Override with `GS_AI_MODEL`; check the name against your provider's current model list.
Answers stream to the page (SSE) and to Streamlit (`render_chat()` in `streamlit_gs_page.py`). Four agents (analyst, risk officer, rescue planner, maths tutor) and the council use the same endpoint; history is kept per session in SQLite; "Clear chat" deletes it.
What the model can see: a read-only snapshot built by the server (latest validated reading, recent trend and forecast, device status, last alerts, weather model, reference facts) plus the page's map state, marked as untrusted. It cannot run commands, write data, send alerts or control hardware, and its prompt tells it to treat the data block as data, not instructions.
Protection: 20 questions per minute per IP, 1,500-character questions, 20 kB request bodies, provider errors never echo the key. No key set: a clearly labelled rule-based fallback answers instead.
Cost: every question calls your provider and is billed to your account.

## 7. Live weather
`GET /api/weather/all` fetches all four cities from Open-Meteo in one call (current, next-24 h rain, 7-day rain, GloFAS river discharge) and caches it for 5 minutes. The page uses it automatically; when the page is opened without the server it tries Open-Meteo directly from the browser. This is model data, labelled as such, and never mixed into sensor readings. Open-Meteo is free for non-commercial use with credit.

## 8. No FastAPI? Zero-dependency server
`python gs_stdlib_server.py 8000` serves the same API and website using only the Python standard library. This is the server I tested end to end with a real browser.

## 9. Tests
`python tests/test_gs_backend.py` (16 tests) and `python tests/test_gs_ai.py` (11 tests: Anthropic and OpenAI streaming, history, error handling without key leaks, context building, rate limiter, weather parsing).

## 10. Arduino Uno R3 + HC-05 + Groq (GPT OSS 120B)
The Uno cannot reach the internet or any AI API, so the flow is: **Uno -> Bluetooth -> PC bridge -> server -> Groq**. The key stays on the server.
1. Upload `arduino_uno_gramsuraksha/arduino_uno_gramsuraksha.ino` (wiring is in its header; calibrate `REF_HEIGHT_CM`, `SOIL_DRY/WET`, `WATER_TOUCH`). It prints one JSON line every 5 s to USB and Bluetooth.
2. Pair the HC-05 with the PC (PIN 1234 or 0000). Note the outgoing COM port (Windows: Bluetooth settings > More options > COM Ports) or bind `/dev/rfcomm0` on Linux.
3. Server with Groq: `GS_AI_PROVIDER=groq`, `GROQ_API_KEY=gsk_...` (model defaults to `openai/gpt-oss-120b`; override with `GS_AI_MODEL`). Get a key at console.groq.com. Then `python gs_stdlib_server.py 8000`.
4. Register a device (section 2) with id such as `uno-tank-1`, then:
   `pip install -r requirements-bridge.txt` and `python gs_bt_bridge.py --port COM5 --device uno-tank-1 --token TOKEN`
   Add `--ai-every 300` to print an AI summary every 5 minutes (each call is billed by Groq). The website's AI agents use Groq automatically.
gpt-oss is a reasoning model, so the request uses `reasoning_effort: low` and a 1,500-token limit (reasoning tokens count towards it).
Tests: `python tests/test_gs_bridge.py`. Never run: the Uno sketch on a board, a real Groq call, real Bluetooth.

## 11. Adding API keys to the AI (no restart needed)
Four ways. 0) **Easiest, no server:** open the page, the first box under "GRAMSURAKSHA AI" is "Paste your own AI API key": choose the provider (or "My own / other API" with its base URL), paste the key, press "Use in this browser". The key stays in that tab's memory only and the browser calls the provider directly (needs a provider that allows browser requests). The other three save it on the server: saved keys override environment variables, and keys are never sent back to a browser (only the last 4 characters are shown).
1. **Website**: open the page, scroll to "GRAMSURAKSHA AI" > "Add or change the AI API key (admin)". Enter the admin token (`GS_ADMIN_TOKEN`), choose Groq / Anthropic / OpenAI / Other OpenAI-compatible, paste the key, optionally a model, then "Save and use" and "Test connection". "Other" needs a base URL that includes `/v1` (for example `https://openrouter.ai/api/v1`) and a model name.
2. **Command line** (same machine as the server): `python gs_ai_keys.py add groq` (key is typed hidden), then `list`, `use <provider>`, `remove <provider>`, `test`.
3. **API**: `POST /api/ai/keys` with header `X-Admin-Token`, body `{"provider":"groq","key":"gsk_...","model":"","activate":true}`; also `GET /api/ai/providers`, `POST /api/ai/active`, `POST /api/ai/keys/delete`, `POST /api/ai/test`.
Security notes: keys are stored as plain text in `data/gramsuraksha.db` (Python's standard library has no encryption), so protect that file like a password and do not share it or commit it. Over plain HTTP the key crosses the network unencrypted: use the website panel only on the same computer or behind HTTPS. Rate-limited (20 requests/minute/IP). "Test connection" makes one tiny billed request.
Tests: `python tests/test_gs_keys.py` (3 tests: validation, masking and precedence, and a full run against a fake provider through the real server).

## Not tested
The Uno sketch was compiled on a PC with stub Arduino headers and its output checked against the server's validator (null handling, buffer size, -0.0), but not flashed to a board. The bridge reconnects automatically if Bluetooth drops (tested with a fake port).
The key panel and browser-direct mode were tested in real Chromium against a fake OpenAI-compatible provider (paste key, test, ask, forget, bad key, server save/test/list, wrong admin token). A real Groq/Anthropic/OpenAI call from a browser (CORS) has not been run.
The FastAPI layer (gs_api.py) was not run, because FastAPI could not be installed where I built this; it compiles and mirrors the tested stdlib server. Tested end to end here (real Chromium, stdlib server, fake Anthropic and Open-Meteo servers): device registration, ingest, live badge, weather via server, streaming AI, council, offline fallback. Never run: real Twilio delivery, real Anthropic/OpenAI/Open-Meteo calls, the Streamlit pages, the ESP32 sketch on a board.
Educational prototype: not an official flood forecast or warning service.
