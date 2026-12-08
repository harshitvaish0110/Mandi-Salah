# CLAUDE.md — Mandi Salah (AI Kaushal Hackathon 2026)

Project context for Claude Code. Keep "Status" and "Decisions" current. The full build plan lives at
`~/.claude/plans/spicy-herding-kazoo.md`; the idea deck is in `submission/`.

## What we're building

An advisor that tells a UP farmer **whether to sell today, wait, store, or take the crop to a different mandi**, and why.
- **Asking:** voice or text in **Hindi, Awadhi or Bhojpuri**, all first-class. The reply comes in the same language,
  by text and voice. Hindi is the fallback when the dialect isn't recognised confidently, and the reply says so.
- **Answer contents:** **net take-home per mandi** after transport and charges for the farmer's load, a 7–14 day outlook
  as a **range with odds** (P10/P50/P90, chance that holding loses money), **MSP status from coded rules**, and the
  **data source and date**.
- **Channels:** a mobile web app, WhatsApp, and an IVR callback to a basic phone. After the call the answer is also sent
  by SMS and WhatsApp.
- **Other screens:** an officials' dashboard (arrival surges, price anomalies, distress-sale hotspots) and an evidence
  page (backtest).

**Our edge: real data plus measured proof.** We backtest the advice on real price history and report
"₹ per quintal gained vs selling at the nearest mandi on the same day". We never invent a number.

## Hackathon facts
- **Event:** AI Kaushal Hackathon 2026 (InMobi + Govt of UP).
- **Use case:** Farmer Market Price Intelligence – Mandi Advisory (UP Agriculture Department).
- **Dates:** idea submitted 20 Nov 2026 · shortlist 27 Nov · finals and live demo 8–9 Dec at IIIT Lucknow
  (confirm the format).
- **Judging:** relevance · innovation · technical soundness with AI at the centre · a credible build with realistic data
  assumptions.
- **Jury:** UP IAS Principal Secretary (Planning, IT & Electronics), InMobi CTO and an engineering leader, a policy
  expert, an IIIT Lucknow professor. No agriculture judge is listed.

## Decisions (26 Nov 2026)
- **Demo build only**, not production. Everything real: real data, real channels. Assumed values are tagged as assumptions.
- **All services free except the Claude API**, which the user provides (`ANTHROPIC_API_KEY`).
  Model: `CLAUDE_MODEL` (default `claude-opus-5-5`; `claude-haiku-5-5` is the cheaper option).
- **Claude only does two jobs** (plus a pick, the officials' brief, slip reading and dashboard questions, 8 Dec):
  - (a) parse the farmer's words into slots and detect the language (hi / awadhi / bhojpuri);
  - (b) render the answer template, which uses `{placeholders}`, in that language;
  - (c) for a follow-up about an answer, pick one topic from a fixed list (`language/followup.py`); the reply is the
    answer's own template parts for that topic, filled by code. It never writes the reply.
  - (d) reword the officials' brief (`brief.py`): used only if the number guard passes and a second call
    (`language/meaning.py`) agrees every figure and place still belongs to the same fact;
  - (e) copy a sale slip's printed figures into fixed fields (vision, `slip.py`); the farmer checks them, code sums;
  - (f) for an official's question, pick one dashboard list and the period (`dash_ask.py`); code builds the rows.
  - (g) polish the body of a draft notice to a district officer (`notice.py`), under the same two checks as (d).
  - (h) for a scheme question, pick one quoted passage by id (`schemes.py`); the reply is the passage as written.
  - (i) for a complaint, pick the problem and where it happened from fixed lists (`complaint.py`); the offices and
    numbers come from `data/complaints.yaml`.
  - (j) copy the MSP figures of a new PIB release into fixed fields (`rule_watch.py`, each evening); code keeps
    only figures written in the release and compares them with `msp.yaml`. Nothing changes a rule: a person does.
  **It never computes or writes a number.** The number guard checks every language. The Hindi names of 198 mandis
  were drafted once by the LLM, offline, and reviewed (`data/language/mandi_names_ai.yaml`); never generated live.
- **LLM provider (user, 4 Dec 2026):** until the Claude key is in, **Groq** (free tier, `LLM_API_KEY` = `gsk_…`,
  `LLM_BASE_URL=https://api.groq.com/openai/v1`, `LLM_MODEL=openai/gpt-oss-120b`, low reasoning effort) via its
  OpenAI-compatible chat API (`llm.py`, plain httpx). Claude wins when `ANTHROPIC_API_KEY` is set. Same two jobs, same
  number guard. The parser label is `llm`, and `advice_log` records the model.
  - **Gemini is out: Google refuses Render's Singapore servers** (`400 "User location is not supported for the API
    use."`, read from `/api/health` `llm_error`, 4 Dec). It still works from the laptop in India.
  - Groq measured 4 Dec: 6 of 6 test questions (Hindi, Awadhi, Bhojpuri; Roman and Devanagari) parsed and reworded,
    1.7–3.6 s each with gpt-oss-120b (20b: 1.3–2.4 s, but it reworded one fewer). About 1,500 tokens a question.
  - Free limits: **8,000 tokens a minute (about 5 questions) and 1,000 requests a day (about 500 questions)** per
    model. Past that, or on any error, the rules answer with the same numbers; a rate limit waits at most 2 s.
  - Because the limits are per model, a rate-limited question goes straight to `LLM_FALLBACK_MODEL`
    (`openai/gpt-oss-20b`), which has its own allowance; `advice_log` records the model that answered. Measured 5 Dec:
    13 questions back to back, all parsed by the LLM in about 27 s (before: rate-limited after 4).
  - Both gpt-oss models confused the dialects (one miss each way), so two or more of a dialect's own marker words
    (`rules_parser.MARKERS`) now outvote the model's language call.
  - WhatsApp and Telegram voice notes go to Groq's `whisper-large-v3` on the same key (`app/language/stt.py`, free:
    7,200 audio seconds an hour), with language `hi` so it writes Devanagari.
  - **No OpenAI key (user, 8 Dec): everything stays on Groq's free tier.** Slip photos go to Groq's
    `qwen/qwen3.8-27b` vision model (`VISION_MODEL`) on the same key. The `STT_*` settings and the `sync: false`
    LLM variables in `render.yaml` stay: they let any OpenAI-compatible provider take the text jobs later (re-run
    `eval_language` and `eval_followup` after a switch, rather than presume it is better).
- **Awadhi and Bhojpuri are first-class (user requirement, 26 Nov):** questions in, answers out, text and voice, with
  speech accuracy measured per language.
- **Calls (user, 5 Dec):** the priority is that a caller speaking Bhojpuri is *understood*; the reply may be in
  Hindi or Bhojpuri. No speech service has a Bhojpuri recogniser, so the phone's hi-IN recognition writes it down and
  our parser must read Bhojpuri as written that way.
  - The call opens with a language menu: 1 Hindi, 2 Awadhi, 3 Bhojpuri. The key picks the language of every prompt and
    of the answer, whatever the recogniser hears. No key: Hindi prompts, and the answer in the dialect the words show.
  - Voice: Google's `hi-IN-Wavenet-E` through Twilio (`TWILIO_VOICE`; `Polly.Aditi` is the basic fallback). It is a
    Twilio "Neural" voice at US$0.0032 per 100 characters, about 3 US cents a call from the trial credit. No service has an
    Awadhi or Bhojpuri voice; the Hindi voice reads them.
- **Everything free until 9 Dec 2026, 11 pm (user, 5 Dec).** Free trials are fine (Twilio's trial credit pays for calls
  and the voice).
- **Speech-to-text and text-to-speech (updated 5 Dec):** Bhashini keys never arrived, so nothing depends on them.
  - Web app: the browser's own hi-IN speech, in and out.
  - Calls: Twilio's hi-IN recognition, and Google's WaveNet Hindi voice.
  - WhatsApp and Telegram voice notes: Groq Whisper.
  - Bhashini stays an option for dialect-aware recognition if keys come.
- **Channels:**
  - WhatsApp: Meta Cloud API test number (5 recipients; a 24h window, so the farmer messages first).
  - IVR: Twilio trial, as a callback (no Indian numbers without KYC; there's an English trial notice at the start of
    each call).
  - SMS: TextBee Android gateway on a spare phone with an Indian SIM (avoids DLT registration).
  - Telegram (user asked 5 Dec; added *alongside* WhatsApp, not instead): a @BotFather bot. Anyone can message it,
    so judges can try it on their own phones. WhatsApp stays the farmer channel.
- **Hosting (decided 2 Dec 2026, simplified 3 Dec; replaces laptop + ngrok):**
  - **One Render free web service** (Docker, Singapore region) serves the web app *and* the API: the `Dockerfile`
    builds the frontend, and FastAPI serves `frontend/dist` after the `/api` routes. Vercel is dropped.
  - So the site, the answer links sent to farmers (`FRONTEND_URL` defaults to Render's `RENDER_EXTERNAL_URL`) and the
    WhatsApp/Twilio webhooks share one permanent address, `https://<service>.onrender.com`. The Meta callback is
    `<that>/api/whatsapp/webhook`; Render generates `WA_VERIFY_TOKEN` (copy it from the dashboard into Meta).
    - It sleeps after 15 min idle and takes about a minute to wake, while Twilio times out after about 15 s. A free
      UptimeRobot ping every 5 min keeps it awake (750 free hours a month cover one always-on service).
    - The filesystem is wiped on restart and free plans get no disk. The price DB ships as a dated **snapshot** with
      each deploy, gzipped (`backend/data/snapshot.db.gz`, ~7 MB; 50 MB unpacked) and unpacked by the Docker build. Move to free Postgres only if live updates without a redeploy are needed (about half a day).
  - **The daily collector stays on the team laptop.** It needs an Indian IP: Agmarknet blocks foreign IPs, and
    data.gov.in from abroad is untested. Each evening `scripts/collect_daily.cmd` collects, builds the snapshot and
    pushes `snapshot.db.gz` to main (Render redeploys on every push to main), all by itself (user OK, 4 Dec).
  - Keys go in Render's environment settings, never in the repo. ngrok is no longer needed.
  - The Python venv is outside OneDrive at `C:\Users\harsh\.venvs\mandi-salah`.
- **Scope:**
  - Potato and paddy are proven end to end (backtest); wheat, mustard and onion get prices, take-home and MSP.
  - **22 crops since 6 Dec** (user: more crops and varieties will follow), all from one catalogue,
    `backend/data/crops.yaml`. Adding a crop or a variety means editing that file only (plus its MSP rule in
    `data/rules/msp.yaml`). Sugarcane can't be added: the feed has no UP rows for it.
  - The demo region is about 15 mandis around Lucknow, Barabanki and Sitapur. The collector stores all UP data.
- **UI:** explore 3 design directions (ledger / bhav board / civic clarity) as previews, then the user picks one.
  Impeccable (`.agent/skills/impeccable`) owns visual quality.
- **Keep in scope (user, 3 Dec 2026). Do not drop these:**
  - **Map on the officials' dashboard.** Built: MapLibre with OpenFreeMap tiles, square markers.
    - Red marks paddy sold below MSP while buying is open; marker size is the shortfall.
    - Marigold marks a price to check.
    - An ink outline marks any other mandi that reported.
    - It loads lazily; `setWorkerUrl` is required with Vite.
  - **Hold/store advice.** The engine keeps it and calibration decides whether it fires: the hold share
    (6–9 in 10, or never) × the horizon (14/30/60 days; potato storage is a months-long decision), tuned on 2020-21.
    The outlook calendar and odds always show.
  - **Arrival surges.** No free live arrival source exists: data.gov.in is prices only, Agmarknet arrivals are
    captcha-gated, and APIs are paid. So the dashboard shows an **arrival season from CEDA history** (2019 to Oct 2025):
    - A 52-week strip relative to a typical week, because CEDA's unit is unpublished.
    - Mandis that usually surge at this time of year.
    - It is labelled as history. Live arrivals would need a paid source or an official API.

## Data sources (checked 26 Nov 2026)

**Live daily prices: data.gov.in OGD resource `9ef84268-d588-465a-a308-a864a43d0070`** (key `DATAGOV_API_KEY`)
- Today only, no arrivals, ~16k rows/day nationally.
- The page size may be capped, so paginate by `offset += len(records)` until a page comes back empty.
- The shared sample key is rate-limited (HTTP 429), so use your own key.
- **Verified live 27 Nov 2026** (feed `updated_date` 2026-11-26 20:00Z): this is the live source of mandi prices.
  It re-publishes the same Agmarknet daily data **without the captcha** that gates agmarknet.gov.in.
  - Fields are clean lowercase: `state, district, market, commodity, variety, grade, arrival_date (dd/mm/yyyy),
    min_price, max_price, modal_price`. `normalize()` already matches these. Rows are **per mandi**.
  - **Filter on `filters[state.keyword]`, NOT `filters[state]`.** The analyzed `filters[state]=Uttar Pradesh`
    returns 3111 because it pools every "*Pradesh" state (Madhya/Andhra/Himachal). `.keyword` is the exact match.
    The collector already uses `.keyword` — do not "fix" it.
  - **Coverage is thin per day:** 26 Nov had **371 UP rows total** (Potato 22 mandis, Paddy(Common) 80, Wheat 27,
    Mustard 5, Onion 13; Barabanki 17, Lucknow 5, Hardoi 7, Sitapur 4). Not every mandi reports every day, and recent
    days keep filling in. So: **run the daily collector from now on** to accumulate coverage, and the price lookup must
    take the most recent price per mandi within a window (e.g. 7 days), not require same-day data.
  - The sample key caps responses at 10 rows/call; the user's own key lifts that so pagination works.

**History from the same feed: data.gov.in "Variety-wise Daily Market Prices Data of Commodity"**
(resource `35985678-0d79-46b4-9ed6-6f13308a1d24`, checked 2 Dec 2026)
- Agmarknet history from 2010 to yesterday, one row per mandi, variety and grade. Fields are capitalised:
  `State, District, Market, Commodity, Commodity_Code, Variety, Grade, Arrival_Date, Min/Max/Modal_Price`.
- **Filter on `filters[State]` here, NOT `.keyword`.** On this resource `.keyword` matches nothing. `_pages` also
  drops any row whose state isn't UP. `filters[Arrival_Date]` takes an exact `dd/mm/yyyy` day; there is no range.
- **The personal key returns up to 1,000 rows per request; the public sample key returns 10.** A full UP day across
  all commodities is about 1,700 rows, so 2 requests.
- `python -m app.collectors.run history --from 2025-10-15 --to 2026-12-01 --crops ALL` filled every day from
  15 Oct 2025 to 2 Dec 2026: 607k rows, 165 commodities, in about 30 minutes.
  - It runs newest day first.
  - Done markers sit under `data/raw/datagov-history/<crop>/<date>/done`, so it resumes.
  - It pauses 5 minutes when rate-limited.

**Not usable for live prices:**
- **agmarknet.gov.in** — every price/trend/dashboard call needs a captcha (`captcha`, `captcha_key`, `report_ticket`).
  Do not bypass it. A teammate may solve it by hand to download a few reports.
- **upmandiparishad.in** — the `.in` domain is **compromised** (serves a gambling page). Not a source.
- **upag.gov.in** (Govt of India Unified Portal for Agricultural Statistics) — real, but a heavy login-oriented React
  SPA that ultimately draws on the same Agmarknet data; data.gov.in already gives us the mandi rows. Backup only.
- **enam.gov.in** — e-NAM trade dashboard (JSF app); only ~125 UP mandis, different (trade) data. Not needed for prices; its public trade report gives platform arrivals (9 Dec, `collectors/enam.py`).

**History for the backtest and forecast: Ashoka CEDA Agri Market Data API**
- Base: `https://api.ceda.ashoka.edu.in/v1/agmarknet`. Auth: `Authorization: Bearer <CEDA_API_KEY>`.
- Endpoints:
  - `GET /commodities`, `GET /geographies`
  - `POST /markets` {commodity_id, state_id, district_id, indicator: price|quantity}
  - `POST /prices` and `POST /quantities` {commodity_id, state_id, district_id[], market_id[], from_date, to_date}
- UP is `census_state_id` 9.
- Free for non-commercial use. **The UI must show "Data: CEDA Agri Market Data, Ashoka University".**
- The quantity unit is unverified (Agmarknet reports arrivals in tonnes). Verify it against real data.
- **Checked 27 Nov 2026 via the public dashboard (agmarknet.ceda.ashoka.edu.in, same-origin `/api/prices`):**
  - **Data ends 30 Oct 2025.** A query for Oct–Nov 2026 returns `200 {"data": []}`, so there is no history for
    Nov 2025 to today. data.gov.in collection fills it from now on.
  - Data came back for potato (2019 and Oct 2025), paddy common, mustard, and onion (state-level yearly).
  - Wheat failed 3 out of 3 times with `500 "Error accessing the prices from the database"`, each after 25 s.
  - The server is slow: 10–60 s per query, and windows longer than about a week often give nginx 504.
  - The dashboard returns **district-level** rows (`t, p_min, p_max, p_modal`), not one row per mandi.
  - Commodity IDs match Agmarknet (Potato 24, Paddy common 2, Wheat 1, Mustard 12, Onion 23). There is no Paddy
    Grade A. Census spells the district "Bara Banki".
  - Don't bulk-pull through the dashboard. Use the keyed API, and verify that it gives mandi-level rows.

**Agmarknet 2.0** (`api.agmarknet.gov.in/v1`)
- The price reports return `TOKEN_OR_CAPTCHA_REQUIRED` (captcha-gated). **Do not try to bypass it.**
  - The 27 Nov bundle check found every report, price-trend and dashboard call sends `captcha`, `captcha_key` and
    `report_ticket`.
  - Probing the homepage's default-data endpoint was blocked as unauthorized access. Don't retry it.
- `GET /v1/daily-price-arrival/filters` is open; we use it only for master data (UP state_id 34, market and district
  lists, commodity ids: Potato 24, Paddy(Common) 2, Paddy(Fine/Grade A) 620, Wheat 1, Mustard 12, Onion 23).

**Other data**
- **UP purchase centres: eproc.up.gov.in public report** (`CentreCountReport_Agency.aspx`, no login or captcha;
  checked 7 Dec 2026). A district list per crop (`CenterCountRepeat_District.aspx?Dcode=base64("0_15_<crop>")`, crop
  1 paddy, 3 bajra, 4 maize, 5 jowar, year 15 = 2026-27), then one page per district listing every centre with agency,
  block, location type and lat/lon. 4,973 paddy centres (the official count), 288 bajra, 120 maize, 97 jowar.
  **We never store the in-charge's name or mobile**: the toll-free 1800-1800-150 is the contact we give.
- mandi-api.vercel.app: unofficial and its endpoints have changed. Last resort only; never a demo dependency.
- Geography: LGD has codes but no coordinates. Demo villages are hand-geocoded. Road distance comes from OSRM (cached);
  haversine×1.3 is the flagged fallback.

## Coding rules
1. **The LLM never computes prices, distances, costs, forecasts or eligibility.** Deterministic Python does.
2. Every user-facing answer includes the **source and date** of the price, and a **range or probability** for forecasts.
3. Separate **real** data from **assumed** data (tariffs, fees, rents). Each value in `backend/data/rules/*.yaml` carries
   `source`, `date` and `assumption: true|false`.
4. Collectors:
   - paginate until exhausted
   - retry with backoff
   - deduplicate on (date, market, commodity, variety, grade, source)
   - keep raw responses under `backend/data/raw/`
5. Sources fall back from live to cache. **Snapshot mode** freezes one real day so the demo survives an outage.
6. Tests cover:
   - the take-home math, including per-trip costing: `ceil(qty / capacity) × trip cost`
   - unit conversions (kg / quintal / tonne / bori)
   - MSP rules
   - pagination
   - **no look-ahead** in the backtest
   - the number guard
   - slot parsing
7. Secrets live only in `backend/.env` (ignored by git). Never print them or put them in logs.
8. Log every piece of advice (`advice_log`) for the audit trail and the backtest.
9. One excellent working path beats many half-built features.

## Layout
```
backend/   FastAPI app (app/), collectors, engine, language, channels, backtest; data/rules/*.yaml; tests/
frontend/  Vite + React + TS + Tailwind v4 (after the design direction is picked)
```

## Run (Windows)
```
C:\Users\harsh\.venvs\mandi-salah\Scripts\activate
cd backend
python -m app.collectors.run master      # Agmarknet master data: UP mandis (no key)
python -m app.collectors.run datagov     # today's UP prices (needs DATAGOV_API_KEY)
python -m app.collectors.run ceda --from 2019-01-01 --crops Potato Paddy   # history; 40 calls/hour, resumable
python -m app.collectors.run roads       # road km between neighbouring mandis (public OSRM), cached
python -m app.collectors.run centres    # UP purchase centres (eproc public report) -> data/purchase_centres.csv.gz
python -m app.backtest                   # rolling-origin backtest -> data/evidence.json
python -m pip install -r requirements-offline.txt  # includes the offline ML dependency
python -m app.ml_compare                 # full data/mandi.db -> data/ml_compare.json
python -m app.snapshot                   # freeze data/snapshot.db for the Render deploy
python -m app.crops                      # feed labels and commodities the crop catalogue doesn't map yet
python -m app.eval_language              # how well questions are understood, per language -> data/language_eval.json
python -m app.eval_followup              # how well follow-ups are understood -> data/followup_eval.json
python -m app.name_mandis                # LLM-drafted Hindi names for mandis without one (offline; review after)
python -m uvicorn app.main:app --port 8000
python -m pytest -q
cd ..\frontend && npm run dev           # http://localhost:5173 (proxies /api to :8000)
```
- **Android app** (`android/`, a Trusted Web Activity of the live site; built 7 Dec):
  ```
  set JAVA_HOME=C:\Program Files\Android\Android Studio\jbr
  set ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk
  cd android && gradlew assembleRelease     # -> app\build\outputs\apk\release\app-release.apk (signed)
  ```
  The release key is **outside the repo**: `C:\Users\harsh\.mandi-salah-android\` (`release.keystore`, passwords in
  `signing.properties`). Back that folder up: an update to the installed app must be signed with the same key, and
  the key's SHA-256 is in `frontend/public/.well-known/assetlinks.json`. Raise `versionCode` in
  `android/app/build.gradle` for each new APK.
- `frontend/node_modules` is a real folder in the main checkout (checked 6 Dec; no longer a junction). The work
  worktree `C:\Users\harsh\.mandi-salah-work` links its own `frontend/node_modules` to it with a junction.
- Deploy:
  - `render.yaml` (Blueprint) + `Dockerfile`: the web app and API as one service on Render's free plan, Singapore.
  - Check locally first: `docker build -t mandi-salah .` then
    `docker run --memory 512m -p 10000:10000 -e PORT=10000 mandi-salah` (512 MB is the free plan's limit).
  - **Memory (measured 4 Dec, Docker at 512 MB, no swap):**
    - Idle: 143 MB. The heaviest single request (31-day dashboard) peaks at 197 MB.
    - Uncapped, 10 requests at once reached 455 MB, because each request in flight holds 20–50 MB.
    - So `main.py` caps compute at 4 requests at a time (anyio thread limiter), and the image sets
      `MALLOC_ARENA_MAX=2`. Under 30 clients at once the peak is now 335 MB with no failures; a burst queues
      instead (slowest 74 s locally).
    - Don't run local speech models (faster-whisper) on Render: they need 150 MB to 1.5 GB. Use Bhashini there.

## Status (updated 8 Dec 2026)
- [x] Plan approved
- [x] Collectors written for data.gov.in, CEDA and Agmarknet master data.
  - 251 UP mandis loaded and geocoded; 63 sit at the district centre (`geocode_source` says so).
- [x] Engine: units, per-trip take-home, MSP rules (official sources), district-name normaliser.
- [x] Language: rule parser (hi / awadhi / bhojpuri / en), Claude parser with fallback, answer templates in 4
      languages, Hindi number words for voice, placeholder guard. Awadhi and Bhojpuri wording reviewed by a native
      speaker (user, 7 Dec); `templates.yaml` marks both `reviewed: true`, so the page no longer shows the review note.
- [x] Design direction picked: **Panchang Calendar** (Impeccable). **Replaced by Highway on 8 Dec** (see the 8 Dec entry).
  - Contract: `.impeccable/surfaces/frontend-src-pages-answer-tsx.md`
  - Chosen sketch: `.impeccable/mocks/decision/assigned.html`
- [x] 50 tests passing (`python -m pytest -q`)
- [x] data.gov.in key in; first real day stored (26 Nov 2026: 332 UP rows, 136 mandis). Collector stores each page as it
      arrives, honours Retry-After, and redacts keys from errors (52 tests).
- [ ] User keys: Claude, CEDA, Bhashini (requested 2 Dec: ASR, TTS, ITN, Denoiser, VAD, ALD, Transliteration)
- [x] (4 Dec) **Live on Render: https://mandi-salah.onrender.com** (Blueprint, Docker, free, Singapore).
  - Checked there: health with 3 Dec prices; the site and its deep links; a question answered in 1 s; mandi pages
    1.3–2.7 s; the dashboard 5 s; the webhook rejects a wrong verify token and unsigned posts.
  - The memory cap (above) is deployed (PR #4).
- [x] (5 Dec) **WhatsApp moved to the user's own Meta app** and checked end to end: a real "hi" was answered, delivered
  and read in 3 s. Test number **+1 555 180 1773** (phone number ID 1465266353343436), app "HELLO" 29213799614927875,
  WABA 1491243862961409 ("Test Messaging Account"). The same four `WA_*` keys are in `.env` and on Render.
  - The webhook was set in the new dashboard: **Use cases → Connect on WhatsApp → Step 2. Production setup →
    Configure Webhooks**, with **messages** subscribed. The app still had to be subscribed to the WABA by API
    (`POST /{waba}/subscribed_apps`); the dashboard doesn't do it. The token can't list its WABA (it lacks
    `business_management`), so the WABA ID comes from the dashboard.
  - The system-user token **expires 2 Feb 2027** (not "Never"): regenerate it with no expiry after the finals.
  - The old app below no longer gets replies: Render now checks the new app's secret.
- [x] (4 Dec) **WhatsApp live on the Meta test number +1 555 188 4695** (superseded 5 Dec, above; app MandiSalah
  2156755354981309, WABA 1133208349325893, business 1153690711017117; the Meta account is a teammate's, Render is ours).
  - `WA_ACCESS_TOKEN` is now a **permanent system-user token** (never expires); the first one was the 24 h token and had
    lapsed. Same value in `.env` and Render.
  - The app had to be subscribed to the WABA (`POST /{waba}/subscribed_apps`): until then Meta delivered nothing to us.
  - Webhook: active, `messages` subscribed (Meta shows field version v27.0; we send with v26.0, still supported).
  - 3 phones are on the test number's allowed list. A real "hi" reached Render (`POST /api/whatsapp/webhook 200`) without
    publishing the app. Changing app settings through the API is disabled for this app; use the dashboard.
- [ ] UptimeRobot monitor on `/api/health` every 5 min (user account needed).
- [x] (4 Dec) **Daily collector and publish, unattended:** Task Scheduler "MandiSalah Collector", 18:30 IST, runs
      `scripts/collect_daily.cmd`. (8 Dec, user OK) A second daily trigger at 21:30 catches a day whose prices were
      not out at 18:30 (8 Dec: 0 rows at 18:30); an unchanged snapshot is not pushed.
  - It pulls data.gov.in (3 tries, 10 min apart), builds the snapshot and pushes it to main, so Render redeploys
    with the day's prices.
  - The push goes through a separate worktree, `C:\Users\harsh\.mandi-salah-publish`, detached at origin/main and
    outside OneDrive: the branch checked out in the repo and any uncommitted work are never touched. Only
    `snapshot.db.gz` is committed; if main moves meanwhile, it retries once from the new main.
  - `collect_daily.cmd --dry-run` tests the publish half with `git push --dry-run` (passed 4 Dec, 25 s).
    `collect_daily.cmd --publish` publishes without pulling (to recover a run that pulled but was cut off).
  - The task runs when the laptop wakes if 18:30 was missed, also on battery, with a 1 h limit.
  - **It runs windowless** (`conhost.exe --headless cmd.exe /c ...collect_daily.cmd`, set 5 Dec). On 4 Dec it ran as a
    visible console: Modern Standby paused it from 18:55 to 19:13, the pull then worked, and the window was closed
    during the snapshot build (exit `0xC000013A`), so Render kept 3 Dec prices. `snapshot.py` now also deletes the
    `-journal` such a cut-off run leaves. 4 Dec was published by hand on 5 Dec with `--publish`.
  - Log: `backend/data/collector.log`, no longer tracked by git.
- [x] Question -> answer works end to end on real data (2 Dec 2026), via `uvicorn app.main:app` (from `backend/`).
  - `engine/lookup.py`: each mandi's latest price within 7 days, as the median across that day's rows.
  - `engine/geo.py`: locate (Nominatim, cached; works offline from the district's mandis), road km via public OSRM
    (cached). Straight line x1.3 is the flagged fallback.
  - `engine/decide.py`: take-home per mandi; "move" only if the gain is at least `decision.min_move_gain_rs_per_qtl`.
    Prices more than 40% off the nearby median get `unusual_price` / `price_check` (flagged, not dropped).
  - `main.py`: `POST /api/ask` {text | slots, lat/lon, lang}, `GET /api/answer/{id}`, `GET /api/health`.
    Every answer is written to `advice_log`.
  - Geocode check: 11 mandis had matched same-named places elsewhere (Sirsa -> Haryana, 4 Maharajganj mandis 246 km
    off). `geocode` now checks every mandi against its district centre.
  - Devanagari names exist for the ~53 mandis within 130 km of Lucknow (team to check). (8 Dec) The other 198 have
    LLM-drafted, reviewed names in `data/language/mandi_names_ai.yaml` (see the 8 Dec entry).
  - 62 tests.
- [x] (2 Dec) The CEDA key works.
  - Responses come wrapped in an `output` object.
  - Mandi names lack "APMC"; they are mapped to the Agmarknet names.
  - The quota is **40 requests an hour**. The collector batches districts, caches raw responses under data/raw/ceda
    (so a rerun costs no quota), paces itself and waits out 429s.
- [x] Outlook (`engine/forecast.py`): empirical P10/P50/P90 of same-season price moves, day by day for the calendar.
  - Hold/store is advised when waiting won in at least `min_hold_win_share` of past cases.
  - A no-look-ahead test is included.
- [x] Backtest (`app/backtest.py`) runs the real `decide()` week by week. It decides with prices up to t-1 and values
      the sale at t.
  - Two bugs were caught and fixed:
    1. Deciding on the sale day's own prices inflated the gains.
    2. A fallback sent farmers to mandis 330 km away.
  - That partial-history run (3 nearby mandis) showed no gain. With the full history it does show one.
  - **Calibrated on 2020-21 only** (`--calibrate`; recalibrated 4 Dec on the complete CEDA history, grid hold share
    6/7.5/9 in 10 or never × horizon 14/30/60 days × move 20/50/never): move if the gain is at least Rs 20/qtl, and
    **wait only when waiting paid in 9 of 10 past cases over 30 days** (+68.6 vs never wait +62.8 on 2020-21; 60-day
    horizons lost). Frozen in `costs.yaml` with provenance. In 2022-26 the waiting rule fired 3 times in 2,757.
  - **Like for like:** mandis are compared on one variety and grade (`price_class`). data.gov.in files Basmati and
    Sarvati under "Paddy(Common)", and that inflated gains. A test covers this.
  - **Final backtest (4 Dec), Jan 2022 to 31 Oct 2026 (2,757 weekly decisions, potato + paddy, 6 districts), against
    selling at the nearest mandi:**
    - The advice differed 1,309 times. In those cases the median was **+Rs 91/qtl** (mean +136), and it won 86%.
    - Mean across all decisions **+Rs 64.6/qtl** (about Rs 2,600 on a 40-quintal load).
    - Jan 2022 to Oct 2025 (CEDA): mean +64.0, median when differed +91.7, won 87%.
    - Oct 2025 onward (data.gov.in, variety level): mean +67.3, median when differed +88, won 82%. The two periods agree.
    - Paddy: mean +91.2, median when differed +156, won 87%. Potato: mean +39.2, median when differed +60, won 85%.
    - **Why lower than the 2 Dec figures** (+130 median, 88% won, 2,714 decisions): those were computed before the
      3 Dec change that stops recommending a mandi whose price is >40% off its neighbours' (a likely entry slip). The
      old run credited the advice with trips to such prices. The live engine already had the change; the evidence now
      matches it. The waiting rule is not the cause (3 decisions).
    - The end date is now computed: the latest price minus the waiting horizon and the 3-day sale window.
    - All of this rests on assumed transport costs. (7 Dec) The evidence now includes a stress test on them and is
      re-run on 7 Dec data: 2,759 decisions, mean +65.4, median when differed +91.7, won 86% (see "Gaps closed").
- [x] Frontend (Vite + React 19 + Tailwind 4, Panchang world), checked in Playwright at 390 and 1440 px.
  - `/`: ask.
  - `/answer/:id`: verdict, dialect switch, 14-day panchang calendar, odds strip, take-home table.
  - `/dashboard`: paddy sold below MSP while buying is open, prices out of line with nearby mandis, reporting
    coverage.
  - `/evidence`: backtest histogram, tables, caveats.
  - WCAG AA contrast checked. 72 tests.
- [x] (3 Dec) Dashboard covers 5 crops (`/dashboard?crop=paddy|wheat|mustard|potato|onion`).
  - Below-MSP is listed only while buying is open (paddy now). Wheat and mustard have only next season's (RMS 2027-28)
    MSP and no purchase dates, so they get a context line, not a distress list.
  - **Low-price hotspots** for every crop: 20–40% below the median of at least 3 mandis within 100 km the same day,
    same commodity, variety and grade. "Prices to check" (>40% off) is like-for-like too now.
  - Last 7 days: paddy 69 hotspots, potato 31, onion 19, mustard 6, wheat 0 (its prices sit tightly together).
  - `scripts/collect_daily.cmd` now retries twice, 10 min apart. The 2 Dec 19:05 run failed on a 429 while the history
    backfill shared the key; a manual pull saved the day.
- [x] (3 Dec) Map: hovering a mandi shows a card (latest price, why it is marked); clicking opens `/mandi/:name?crop=&qty=`.
  - The page shows the take-home for the farmer's load sold there, what nearby mandis pay after transport (the engine
    with that mandi as the baseline: `decide(..., baseline=)`), the 14-day outlook and odds there, 14 days of prices
    and this week's flags. Mandi names in the dashboard tables link to it too.
  - It never calls OSRM live: `python -m app.collectors.run roads` caches road km from every mandi to its nearest 90
    within 100 km (done for all 251; about 6,100 pairs). `snapshot.py` keeps road_km and now keeps arrivals too.
  - The forecast is vectorised (one daily-median table for all mandis, each horizon in one operation) and loads its
    history once per answer: outputs checked identical on 5 real cases, and a mandi page takes 0.4-2.6 s instead of up to 55 s.
- [x] (3 Dec) WhatsApp channel (`app/whatsapp.py`, `GET/POST /api/whatsapp/webhook`, Graph API v26.0).
  - GET answers Meta's verify-token check. Every POST must carry a valid `X-Hub-Signature-256` (HMAC of the body with
    the app secret), otherwise 403.
  - It replies in a background task after the 200, and answers each message id once (`wa_seen`): Meta re-delivers on
    slow replies.
  - Conversation memory for 30 min (`wa_sessions`), keyed by an HMAC of the phone number; the number is never stored.
    Slots merge across messages; the dialect is kept when a later message is just a place name.
  - The same `advise()` as `/api/ask` (decide, compose, `advice_log` with channel `whatsapp`), plus a link to
    `FRONTEND_URL/answer/<id>`. Voice notes: see the 5 Dec entry below.
  - Checked on real data (a copy of the DB): Bhojpuri in pieces, then a follow-up for paddy reusing the place. 86 tests (with the web-app route).
  - Still needed: the WA_* keys in `.env` / Render, and the callback URL set in Meta once deployed.
- [x] (4 Dec) **SMS channel** (`app/sms.py`, `POST /api/sms/webhook`), via TextBee on the spare phone.
  - Shares the WhatsApp conversation code (`whatsapp.reply(..., sms=True)`): same 30-min memory, same advice, logged
    with channel `sms`. It asks for a typed place (no location pin by SMS).
  - Signed posts only: TextBee signature version 2, `X-Textbee-Signature: t=<unix>,v1=<HMAC of "t.body">` with
    `TEXTBEE_WEBHOOK_SECRET` (read from its `webhook.service.ts`; the docs show only the old form); older than 5 min
    is refused. The webhook is registered with `deliveryUrl` (`url` is refused). It replies only to phone
    numbers, never operator senders like "VM-AIRTEL". Re-deliveries are answered once (`wa_seen`, id `sms:<smsId>`).
  - (6 Dec) **The first real SMS showed the payload is flat** (`webhookEvent`, `smsId`, `sender`, `message`,
    `receivedAt`), not nested under `data` as first guessed: every real SMS had been ignored with a 200. Fixed.
    Because the gateway phone can also be the test phone, an SMS matching (part of) a reply we sent in the last
    15 min is ignored, so the gateway never answers its own answer in a loop.
  - Testing between two smartphones: turn off **RCS chats** in Google Messages, or the text goes as an RCS chat
    that TextBee never sees (seen 6 Dec). Basic phones always send real SMS. On realme, TextBee needs unrestricted
    battery and "Receive SMS" on, or it stops catching SMS.
  - A Hindi SMS part holds about 67 characters, and a full answer was 7–9 parts. So "sell here" and "move" answers
    leave out the outlook sentence by SMS; the link has the calendar. Hold and store keep it.
  - `GET /api/channels/recent` lists WhatsApp and SMS events (no numbers, no text). 90 tests.
- [x] (4 Dec) **Impeccable finish review** on the live site (answer, ask, dashboard, evidence, mandi; 390 and 1440 px):
  **16/20, Good**, no P0/P1 (report in `.impeccable/audit/`). Fixed: a flagged mandi ranked above the verdict now says
  "not advised: price far out of line"; visible keyboard focus on the evidence histogram; `text-wrap: pretty` on
  paragraphs; transitions off under reduced motion; "as sent on WhatsApp and SMS". The detector's one warning
  (MapLibre's attribution button) is a false positive.
- [x] (4 Dec) **Voice in the web app, without Bhashini** (the browser's own speech; `frontend/src/lib/speech.ts`).
  - Ask page: "Speak your question" dictates hi-IN into the box (Chrome and Edge; hidden where unsupported). Awadhi
    and Bhojpuri arrive as Devanagari Hindi words and the parser picks the dialect. Logged with channel `web_voice`.
  - Answer page: "Listen" reads `answer.voice_text` in a hi-IN voice, one utterance per sentence (Chrome cuts long
    ones off). Hidden when the device has no Hindi voice.
  - `compose.render` now returns `voice_text` with every answer: the same text with numbers and dates as words.
    A test checks it has no digits in any dialect. Older log entries get it on read.
  - Checked in Playwright with a fake recogniser and a fake voice (headless has neither), at 390 and 1440 px.
- [x] (4 Dec) **IVR callback** (`app/ivr.py`, `POST /api/ivr`). Built and tested with signed simulated requests.
  **Real calls work since 6 Dec** (PRs #17-#20): a 74 s Bhojpuri call answered with the SMS copy delivered; then a
  farmer-style SMS "call" to the TextBee phone reached Render in 2 s, Twilio rang the phone 1 s later, and the 80 s
  call ended with the SMS copy handed to the gateway.
  - Starts when the farmer texts "call" / "कॉल" to the SMS number (on failure they get `ivr_call_failed` by SMS), or
    `python -m app.ivr call +91...` for the demo.
  - The farmer speaks (Twilio's `<Gather input="speech" language="hi-IN">`) or uses the keypad: crop 1-5,
    quantity + #, district 1-9 (the demo region). After three failed asks for the same thing it says goodbye.
  - The answer is `voice_text` in the Hindi voice (`TWILIO_VOICE`), in the language picked from the opening menu (else
    the farmer's dialect). "Press 1 to hear it again",
    and an SMS copy via TextBee (`whatsapp.answer_text`, shortened as for SMS). Logged with channel `ivr`.
  - State between steps rides in the action URL, which Twilio signs, so no number or call state is stored.
    `X-Twilio-Signature` is checked against `PUBLIC_BASE_URL` (or `RENDER_EXTERNAL_URL`) + path + query. It was
    cross-checked against Twilio's own `RequestValidator`.
  - Real data, simulated call: a spoken Bhojpuri question answered in one step, 6.1 s locally (Twilio waits 15 s).
- [x] (5 Dec) Dialect rule (see Decisions, PR #12): a test now pins the ask page's own Bhojpuri example
  ("हमरा लगे ... बा ... बानी"), which gpt-oss had called Awadhi. 8 of 8 live sample sentences right.
- [x] (5 Dec) **Telegram channel** (`app/telegram.py`, `POST /api/telegram/webhook`): bot **@mandisalahbot**
  (t.me/mandisalahbot). `TELEGRAM_BOT_TOKEN` is in `.env` and in Render's Environment (set 5 Dec through the user's own
  Chrome over its remote-debugging port; the other 11 variables were left untouched). **Live since PR #13 (merged
  5 Dec):** the service set its own webhook on start, and the first two real messages were answered within about 1 s each.
  - Same conversation code as WhatsApp and SMS (`whatsapp.reply`): memory, location pins, "voice soon", the answer
    link. Logged with channel `telegram`. Private chats only. Re-deliveries are answered once (`wa_seen`, id `tg:<update_id>`).
  - Only `TELEGRAM_BOT_TOKEN` to set. The webhook secret is derived from it and checked against
    `X-Telegram-Bot-Api-Secret-Token`. On Render (only there, so a laptop run never steals the webhook) the service
    calls `setWebhook` on itself at start.
  - httpx's INFO logging is off in `main.py`: it printed full URLs, and Telegram's URL holds the bot token.
  - 100 tests.
- [x] (5 Dec) **Bhojpuri callers understood.** Measured on 13 sentences written the way a phone recogniser writes
  Bhojpuri (dialect kept, turned into Hindi, half and half; my approximations, not native-checked, so real recordings
  must confirm):
  - Rules alone: **5 → 11 of 13** understood (crop, quantity, unit, place). Fixed: the spelling कुंटल; the Bhojpuri
    numbers पनरह, सोरह, पचीस; Bhojpuri "का करीं" no longer counts as Awadhi "का करी" (phrases match whole words);
    हमार no longer counts as Awadhi (Bhojpuri uses it too). The 2 misses are places outside the rules' list; the call
    then asks for the place.
  - With Groq in front: **13 of 13**. Groq's free 8,000 tokens a minute ran out after 4 quick questions, so on a busy
    demo the rules carry the load.
  - The answer comes in Bhojpuri when two or more Bhojpuri words survive the recogniser, otherwise in Hindi.
  - Twilio's `<Gather>` now gets our crop, unit and district words as `hints` (untested until a real call).
  - Live place and road lookups try once (4 s) and then fall back (district centre, straight line x1.3). A stalled
    Nominatim had taken 223 s with the collector's retries, which would have dropped the call. The overnight roads
    collector keeps its retries.
- [x] (5 Dec) **Language menu on calls**: "1 Hindi, 2 Awadhi, 3 Bhojpuri" (each line in its own language), then every
  prompt and the answer in that language. All 10 call prompts now exist in Awadhi and Bhojpuri (`ivr_*` in
  `data/language/templates.yaml`, `reviewed: false`: **a native speaker must check them**). Voice switched to Google's
  WaveNet Hindi. Tested with simulated signed Twilio steps (106 tests); no real call yet.
- [x] (5 Dec) **Voice notes on WhatsApp and Telegram** (`app/language/stt.py`, `main.wa_reply`).
  - The audio is fetched (Meta's media URL; Telegram's `getFile`), and Groq Whisper's transcript is answered as if
    typed. Logged with channel `whatsapp_voice` / `telegram_voice`. `/api/health` shows `stt_error`.
  - The reply starts with what was heard and what was understood, e.g. `🎤 “…”` then `→ आलू · 25 क्विंटल · लखनऊ`.
    A test clip turned पचीस into "पाचस", which the model read as 55, so the farmer must see the quantity before
    relying on the answer.
  - Checked live with Groq on two synthetic clips (an English voice reading romanized Hindi): about 1 s each. Not yet on
    real dialect speech: the team's 10 recordings per language will measure that.
  - A note that can't be heard gets "please send it again, or type" in the farmer's language.
- [x] (6 Dec) **Road to the advised mandi on the answer page** (`components/RouteMap.tsx`): under the advice on a phone,
  under the odds on desktop. OSRM's public router draws the road in the browser (the same router as the engine's road
  km; a dashed straight line, labelled, if it fails in 8 s). "Directions in Google Maps" opens
  `google.com/maps/dir/?api=1` from the located origin (the farmer's pin, or the place typed or said) to the mandi's
  point; a mandi placed only at its district centre (`geocode_source` district-centre / district-fallback) is looked up
  by name instead, with a note. Checked at 390 and 1440 px in both UI languages: Google gave 32.1 km for a 32 km row.
  The shared MapLibre setup moved to `lib/map.ts`.
- [x] (6 Dec) **Crop catalogue and varieties** (`data/crops.yaml`, `app/crops.py`; `GET /api/crops` feeds the web app).
  - 22 crops: the first 5 plus basmati paddy, maize, bajra, jowar, barley, gram, masur, arhar, urad, soybean,
    groundnut, sesame, cotton, tomato, green chilli, garlic and ginger.
  - Each crop lists the words farmers use (Roman and Devanagari), the feed's commodity names and its varieties. Each
    variety lists its words and the feed's labels for it; an empty `feed: []` means no mandi reports it separately.
  - `only_feed` lets two crops share a commodity: basmati takes the Basmati/1121/1509/Sugandha labels filed under
    "Paddy(Common)", and paddy leaves them out (SQL `COALESCE(variety,'') NOT IN`, so CEDA's blank labels stay).
  - The crop is chosen by whose words cover the most of the text, so "pusa 1121 dhan" is basmati, not paddy. A
    variety said before the crop ("chipsona" as a follow-up) is kept as said and mapped once the crop is known.
  - The engine compares on the farmer's variety wherever mandis within reach report it (`variety_found: true`).
    Where none do (`false`), it compares on the usual class, and the answer says so plainly and suggests asking the
    arhtiya. With no variety named, it lists the varieties reported nearby (`variety_hint`; left out of the SMS).
  - The answer page shows "Prices compared on: Desi · FAQ" and a variety menu that asks again for the variety
    chosen. On the dashboard and mandi pages, the first 5 crops are buttons and the rest are in a menu.
  - Fixed along the way: grade A paddy pointed at "Paddy(Fine/Superfine/Grade A)", a commodity with no rows. It now
    uses the Fine and Paddy fine labels in Paddy(Common).
  - MSP for the new crops (`msp.yaml`, checked 6 Dec):
    - Kharif crops from PIB release 2260618: maize 2410, bajra 2900, jowar 4023 (maldandi 4073), arhar 8450, urad
      8200, groundnut 7517, soybean 5708, sesame 10346, cotton 8267 (long staple 8667).
    - Rabi RMS 2027-28 = the 2026-27 MSP (PIB 2173566) plus All India Radio's increase: barley 2286, gram 5958, masur
      7390. The same sum gives the wheat and mustard figures already in the file. Marked `verify: true`.
    - No MSP: basmati, tomato, green chilli, garlic, ginger.
    - When we have no purchase dates, the answer now says so (`msp_no_dates`) instead of "buying is closed".
  - **Limits:**
    - The new crops have data.gov.in history only from 15 Oct 2025, so most get "not enough history" instead of an
      outlook. A data.gov.in history backfill for them was skipped before the finals because of the snapshot size and
      Render's 512 MB.
    - The daily snapshot is built by the main checkout's code. Until that checkout runs this code, Render keeps only
      the new crops' last 31 days. A test snapshot with this code was the same size (6.9 MB gzipped, 49 MB unpacked).
      **(7 Dec) The main checkout is on `main` now** (it sat on `fix/daily-publish`, 31 commits behind; the 6 Dec
      snapshot had no arhar history and 41 maize rows). Keep it on main: the 18:30 job runs whatever it holds.
    - The IVR keypad still offers the first 5 crops; speech accepts every crop.
  - 127 tests.
- [x] (7 Dec) **MSP and government buying, covered properly** (the challenge asks for "the MSP scheme that applies,
  weighing his volume and transport cost" and names "poor awareness of MSP schemes and procurement windows").
  - **The engine weighs the purchase centre against the mandi** (`decide.msp_centre`): while UP's agencies are buying
    in the farmer's district, MSP + the state allowance − the trip to the **nearest centre on the state's list**
    (straight line × 1.3, flagged) against the mandi sale's take-home. At least Rs 50/qtl more
    (`costs.yaml msp_centre`, an assumption) makes the advice `sell_msp`: "sell at a government purchase centre". The
    answer names the centre and its distance, and the page maps the road to it. With no centre within 60 km the
    nearest mandi stands in. The backtest passes `weigh_msp=False` (its evidence is mandi against mandi).
  - Real data, 7 Dec: paddy in Sitapur → `sell_msp`, +Rs 441/qtl (mandis at Rs 2,100 against MSP 2,441), centre 2 km.
    Paddy in Lucknow → the mandi wins by Rs 6/qtl, and the answer says so.
  - **Purchase windows by division** (`places.DIVISIONS`, UP's 18 divisions and 75 districts; every spelling in the
    data maps). Paddy KMS 2026-27: west 12 Oct 2026–15 Feb 2027 (Meerut, Saharanpur, Moradabad, Bareilly, Agra,
    Aligarh, Jhansi divisions + Hardoi, Sitapur, Lakhimpur Kheri; UNI 9 Oct); east 1 Nov 2026–28 Feb 2027 (the other
    divisions + Lucknow, Rae Bareli, Unnao; Amrit Vichar 30 Oct). A test checks every district has one.
    Maize, bajra and jowar: bought at centres until 31 Dec 2026 **only in listed districts** (UP Tak, 9 Oct); elsewhere
    the status is `not_here` and the answer says the farmer's district isn't one of them.
  - **How to sell there**, in all four languages and on the page: Farmer ID (AgriStack) or registration on
    fcs.up.gov.in (eproc), documents, biometric e-POP at the centre, moisture limit (paddy 17%, maize/bajra 14%; the
    page lists the other DFPD limits), Rs 20/qtl unloading and cleaning on top of MSP (paddy), payment within 48 h,
    the toll-free helpline (read digit by digit by voice). SMS leaves the quality limits out (the link has them).
  - **Every other kind of crop:** pulses and oilseeds under PM-AASHA's PSS (NAFED/NCCF on the state's request; last
    season's UP window for gram, masur and mustard; tur approved for UP on 30 Sep 2026), the pulses mission's 100%
    buying of tur, urad and masur (register on esamyukti.in), no buyer in UP (barley, cotton: CCI's states leave UP
    out), wheat (RMS 2027-28 MSP 2610, the usual late-March-to-June window until dates are out), and no MSP at all
    (potato: UP's potato price stabilisation scheme, news-sourced, shown with a "government order not yet seen" tag).
  - Rabi RMS 2027-28 MSPs confirmed by DD News and All India Radio; their `verify` flags are gone.
  - 137 tests at first (`tests/test_msp.py`: windows, the centre against the mandi, the nearest centre, closed windows,
    PSS, templates alike in four languages, the helpline by voice, the centre page parser dropping personal details).
  - **On WhatsApp, Telegram and SMS** (one shared reply path, `whatsapp.reply_with_pin`):
    - An MSP question that names a load ("40 quintal dhan, sitapur, msp pe bechu ya mandi me?") gets the full answer
      that weighs the centre against the mandi, also when the load comes in a later message (`Slots.missing`,
      `decide`). Only an MSP question without a load gets the MSP-only answer.
    - The MSP-only answer uses the farmer's place: a typed place or a shared location (district from the nearest
      mandi, `geo.district_at`) picks the district's window and names the nearest centre. With no place, the answer
      says the dates go by district and asks for it (`by_district`), instead of quoting one region's dates.
    - WhatsApp and Telegram send a map pin after the text (`whatsapp.pin_for`, `send_location`,
      `telegram.send_venue`): the named centre, else (7 Dec, user asked) the mandi a "move" or "sell here" answer
      names. No pin for wait/store, or for the 64 mandis placed only at their district's centre. SMS stays text and
      leaves out the quality limits and the allowance (on the link).
    - The welcome message says MSP can be asked too; the rules parser knows "क्रय केंद्र", "kharid kendra" and the like.
    - 139 tests (an end-to-end Telegram conversation: no place → asks; a Lucknow pin → 28 Feb and the centre pin;
      then a load → `sell_msp`).
  - **Limits:** the centre trip uses an estimated road distance; with only a district named, "nearest" is measured
    from the district's centre point; the allowance and some dates are from news reports
    of official announcements; centre names are in Hindi
    only (the state's list), so English answers show them in Devanagari.
- [x] (7 Dec) **Backup parser knows all 75 districts** (`rules_parser.DISTRICTS`, Roman and Devanagari, common
  spellings such as Faizabad, Allahabad, Banaras, Noida; nukta and chandrabindu ignored). Before, it knew 14, so with the
  LLM down "40 quintal aloo varanasi" asked for the place. Names that are also common words (basti, banda, mau,
  rampur) come last, so a district named with them wins. The IVR hints grew to 141 (Twilio allows 500). A test parses
  every district of `places.DIVISIONS` in both scripts.
- [x] (7 Dec) **Gross price slips caught even when neighbours carry slips too** (`lookup.slip_test`). Mustard near
  Lucknow: Barabanki Rs 18,000 (4 Dec, after two weeks at 6,800-7,330), Banthara 17,987, Lucknow 15,108, while UP's
  median was about 8,000. Three of five nearby mandis were slips, so the nearby median was itself a slip: the engine
  told farmers in Lucknow and Sitapur to take mustard to Barabanki at 18,000, and flagged the real 7,500-8,100 prices.
  - For crops with an MSP, a price over twice or under half the UP-wide median for the same variety and grade is a
    slip. The answer flags it and leaves it out of the nearby median, which then judges the rest as before.
    Never for potato and onion: east UP potato is genuinely 2-3x the west's (Jaunpur 1,400 against UP's 605).
    Measured over a year: 0.1% of wheat and 5% of mustard sat more than 40% off the UP median.
  - Dashboard: its nearby rule is unchanged; a slip is also listed "to check" against the week's UP median (marked
    "UP"), even with no neighbours reporting that day (Barabanki 4 Dec: 3 mandis in UP reported mustard). Paddy
    gains 8 such rows, western UP "common" paddy at about Rs 5,000 (likely basmati filed as common).
  - A mandi that is itself the nearest stays the baseline (as before): Lucknow mustard → "sell here", flagged
    "check this price".
  - Backtest check (same data, same period, old code against new): 1 of 2,759 decisions changes (Unnao paddy,
    6 Jun 2026: Purwa instead of Banthara; Purwa had been flagged only because Lucknow's Rs 990 slip dragged the nearby
    median down). Mean +65.0 → +65.4/qtl; median when differed and the 86% won are unchanged. `evidence.json` was
    re-run on 7 Dec data with this code (see "Gaps closed for the finals"): +65.4, +91.7, 86%.
- [x] (7 Dec) **Android app** (user asked; `android/`, APK at `C:\Users\harsh\.mandi-salah-android\MandiSalah-1.0.apk`,
  432 KB, Android 5.0+). A Trusted Web Activity (Google's `androidbrowserhelper` 2.5.0): the app opens
  https://mandi-salah.onrender.com in Chrome, so voice, maps and every page work as on the web and each deploy updates
  the app too. Answer links sent by WhatsApp, Telegram or SMS open in the app when it is installed.
  - The site gained `manifest.json`, icons (drawn from `favicon.svg`) and `/.well-known/assetlinks.json` (package
    `com.onrender.mandisalah`, the release key's SHA-256). Chrome hides the address bar only once the live site serves
    that file. The site can also be installed from Chrome's menu now.
  - Checked: signature matches assetlinks; installed and opened on an Android 15 emulator (live site, voice button,
    brand-red bar; the address bar showed because the file wasn't live yet). The API, pages and tests are unchanged.
  - Not on the Play Store (needs a $25 developer account and review). Share the APK file; phones ask to allow
    "install unknown apps" once.
- [x] (7 Dec) **Map fixes for phones and the Android app** (found on a touch screen at 393 px):
  - Dashboard map: a tap opened a mandi page at once, so on a phone the card never showed and a tap in a dense cluster
    opened whichever mandi was under the finger. Now (on `(hover: none)` screens) the first tap shows the card with an
    "Open prices and a selling plan" button; the button or a second tap opens the page; a tap on empty map closes it.
    A tap picks the nearest marker within 16 px. One click handler for the whole map, so overlapping markers open one
    page. Mouse behaviour is unchanged (hover card, click opens).
  - Route map: it was rebuilt (style and OSRM fetched again) on every re-render of the answer page, e.g. 10 rebuilds
    for 4 dialect switches. It now rebuilds only when a point moves.
  - A 0 km trip ("40 quintal aloo lucknow": the farmer's place is the mandi's town) zoomed to street level with the
    mandi's square hidden under the farmer's. The fit is capped at zoom 12 and the mandi is drawn on top.
  - (7 Dec, from a real phone in the app) **A slow connection left the map a blank grey box** (the base map's tiles
    took ~20 s at the phone's 90 KB/s; reproduced by throttling to that speed). Our markers and the road now go on at
    `style.load`, before the tiles; a "Loading the map…" label sits in the corner until they arrive; if a tile or the
    style fails, a line under the map says so and points to the Google Maps button (answer) or the tables (dashboard).
    Also fixed: the variety menu ran off the screen at 360 px in English.
  - (7 Dec) **Page links on phones:** the masthead hid Ask / Mandi watch / Evidence below 640 px (`hidden sm:flex`), and
    the Android app has no address bar, so the dashboard and evidence pages could not be reached in the app. Phones now
    get a second header row with the three links (44 px tap targets); the desktop header is unchanged.
- [x] (7 Dec) **Gaps closed for the finals** (after checking the project against the six judging criteria):
  - **Answer links survive a restart.** Render keeps no disk, so a redeploy or wake-up wiped `advice_log` and every
    link sent to a farmer gave "not found". Each link now carries its question (`?q=`: base64url compact JSON of the
    slots, the language and a pin rounded to ~100 m; `main.ask_code` / `from_code`, at most 800 characters, ~48
    typical). A link whose answer is gone is worked out again under the same id with the latest prices
    (`rebuilt: true`, channel `rebuilt`), and the page says so. WhatsApp, Telegram, SMS and IVR copies carry it too.
  - **Keep-awake from inside:** on Render the service HEADs its own `/api/health` every 10 min (`main.keep_awake`,
    started in the lifespan). GitHub's cron had run the keep-awake workflow only 1-3 times a day. UptimeRobot is still
    a good second line (it also wakes the service after a redeploy).
  - **CI:** `.github/workflows/tests.yml` runs pytest (Python 3.13) and the frontend build (Node 22) on every pull
    request and push to main.
  - **Transport stress test** (`backtest.stress`, in `evidence.json` as `transport_stress`): the same decisions,
    valued as if transport (base and per km, both sides) cost more. As assumed: won 86%, median when differed +91.7,
    mean +65.4. 1.5×: 81%, +73.8, +57.1. 2×: 73%, +55.0, +48.7. The advice still pays at double the assumed cost.
  - **Language check per language** (`python -m app.eval_language` → `data/language_eval.json`; questions in
    `data/eval/questions.yaml`: 12 typed questions per language, Roman and Devanagari, districts across UP; crop,
    quantity, place and language each scored). **First run, held out:** with the LLM (Groq gpt-oss) Hindi 12, Awadhi
    12, Bhojpuri 10 of 12; rules only 10, 9, 8. Fixed after: Roman number words (`numbers._ROMAN`: das, pachis,
    chalis...; "bara" and "no" left out), the spellings aalu and piyaj, महराजगंज, Bhojpuri चाहीं; and a district the
    model gives that the words never name now loses to the dictionary's (`rules_parser.names`; gpt-oss-20b heard
    बलिया as Balrampur, 120b read "rae bareli" as Bareilly). Now 36 of 36 both ways, no longer held out. Typed, not
    recorded speech: speech accuracy still needs the team's recordings.
  - **The Hindi fallback now says so** (spec: "Hindi is the fallback ... and the reply says so"). The sentence was in
    the templates but nothing switched it on. When dialect words are heard but the answer settles on Hindi (too few,
    or both dialects alike) and no language was picked, the answer starts with it and the page shows a note.
  - **Evidence page:** the stress table, the language table (with the first run), "How the advice is kept honest"
    (safeguards), "What is different", and "From demo to a state service" (each part's replacement; DPDP Act, TRAI
    DLT, CEDA's non-commercial licence; LLM cost under US$1 per 1,000 questions on Claude Haiku 5.5). Checked at 360
    and 1440 px in both languages.
  - 153 tests.
- [x] (7 Dec) **Load and vehicle switcher on the answer page** (user asked): "Try another load or vehicle", a quintals
  box and a vehicle menu (cheapest for the load, or each vehicle with its quintals a trip from `costs.yaml`, sent as
  `facts.fleet`) above the take-home table. It asks the same question again, like the variety menu, so the engine
  does the sums and the new answer gets its own link. Real demo case on the 7 Dec snapshot: **potato, Bahraich, by
  tractor: 40 qtl → go to Sitapur (+Rs 27/qtl); 45 qtl → two trips each, Sitapur only Rs 8 ahead, so sell at
  Balrampur.** Paddy in Barabanki flips from Bachranwa mandi to the purchase centre the same way. 154 tests.
- [x] (8 Dec) **Three AI parts, none of which writes a number or a fact** (user asked for "a b c"):
  - **A. "How this answer was made"** under every answer: the words read by the LLM (named, from
    `advice_log.model_version`, now returned by `/api/answer` as `model`) or by the backup rules; voice turned to text
    by the browser, Whisper or Twilio when it came by voice; the wording smoothed by AI and checked by code
    (`rephrased_by_llm`) or straight from the checked templates; every number from code and official data.
  - **B. Hindi names for all 251 mandis.** The team had 53. `python -m app.name_mandis` asked gpt-oss-120b for the
    other 198 (numbered lines with the district for context, Devanagari only, digits refused) and saved them to
    `data/language/mandi_names_ai.yaml` marked `checked: false`. On review 105 stood as written and 93 were corrected
    by hand (listed under `corrected`; e.g. पिलिबहिट → पीलीभीत, दीओबंद → देवबंद). Higher reasoning effort did worse
    (7/20 low, 4/20 medium on hard names). `compose.mandi_name` uses the team's names first. **The team should check
    the file.**
  - **C. Follow-up questions** (`language/followup.py`; web `POST /api/followup`, and WhatsApp, Telegram and SMS
    through `whatsapp._about_answer`):
    - A change of one thing ("60 quintal ho to?", "gehun ka?", a place, a vehicle) is merged into the old question
      and decided again; the web page opens the new answer. Repeating the crop or place is not a change, and naming
      the mandi the answer talks about ("बरेली ही काहे?") asks about it, not for advice from there.
    - A question about the answer: the LLM only picks one of 8 topics (why this mandi, outlook, MSP and dates, how to
      sell at a centre, quality rules, nearest centre, data source, schemes) or none, by a fixed enum; keyword rules
      when it can't. The reply is that answer's own template parts for the topic, filled by code from the same facts.
      Nothing fits: `followup_unknown` (new in all four languages; **Awadhi and Bhojpuri wording not yet checked by
      a native speaker**) says so and gives 1800-1800-150. A reply naming the centre also sends its map pin in chat.
    - In chat, a short text that fits no topic still takes the usual path (maybe a village name), and so does the
      question asked again.
    - The answer page has a follow-up box with example questions (by crop: documents and moisture where centres buy,
      else the outlook) and the mic. IVR has no follow-ups.
    - **Measured** (`python -m app.eval_followup`, `data/eval/followups.yaml`: 20 per language after one paddy
      answer, 14 questions about it incl. 2 that nothing answers, 4 changes; on the evidence page):
      - **First run, held out:** with the LLM Hindi 18, Awadhi 20, Bhojpuri 19, English 18 of 20 (75/80, mostly
        gpt-oss-120b); rules only 16, 14, 15, 15 (60/80).
      - Fixed after: "ruk jau" (wait) was read as jau = barley (`crops._JAU_VERB`); the payment question is now in
        the topic's description; an LLM's "null" as a place is dropped (`Slots`); the scorer counts a village that
        names the district (either script) as that one place.
      - **Now:** 20, 19, 20, 20 (79/80; 75 of 80 answered by gpt-oss-20b as the free limit ran out for 120b);
        rules unchanged at 60/80. The miss left: "dhan sukhai ke lawe ka padi?" → none.
  - 172 tests.
- [x] (8 Dec) **Fixes from an outside audit** (user pasted it):
  - A reworded (LLM) answer had no template parts, so the page hid the full answer and SMS skipped its shortening.
    The parts now always come back in the checked wording.
  - A bare village name now answers the MSP-only answer's "which district?" (it got the welcome).
  - "Namaste!" with punctuation is a greeting, not a village.
  - When the purchase centre beats a hold, the wait date is cleared and the calendar marks this week.
  - A mandi page's log row (no answer in it) gives 404 at `/api/answer`, not a crash.
  - The answer page names the price's own source (CEDA or data.gov.in), not always data.gov.in.
  - Not changed: with no menu key, call prompts stay Hindi (the 5 Dec decision); the answer still follows the dialect.
  - 175 tests.
- [x] (8 Dec) **Dashboard CSV and the farmer's own transport cost** (user asked for both):
  - Each dashboard table (below MSP, low-price hotspots, prices to check) has a "Download CSV" button. The file holds
    every row, not just the 15 shown, in the page's language. A UTF-8 BOM lets Excel read Hindi names. A text cell that
    starts like a formula is quoted, so a spreadsheet never runs it.
  - On the answer page, "Your own transport cost": what the farmer pays to take this load to the nearest mandi. The
    page sends it as a multiple of our estimate (`Slots.transport_x`, 0.1–10). The engine scales every trip by it:
    base and per km, every mandi and the purchase centre. Nothing else in the sum changes. The answer then says
    "transport is costed at the figure you gave; mandi charges are estimates" (`assumed_note_own`; the Awadhi and
    Bhojpuri wording is not native-checked). Links carry it: ask code version 2, and version 1 links still read.
  - Real case (7 Dec prices): 40 qtl potato from Unnao. On our estimate, take it to Fatehpur (+Rs 95/qtl); at 0.4x,
    Fatehpur gains +126; at 2.5x (Rs 4,920 instead of our Rs 1,968 to Kanpur), sell at Kanpur.
  - Web page only. A chat message such as "bhada 1500" is not read yet.
  - 176 tests.
- [x] (8 Dec) **Three more AI parts, for officials and farmers** (user asked; Groq only):
  - **Officials' brief** on the dashboard (`brief.py`, `GET /api/dashboard/brief?crop=&lang=hi|en`): this week for one
    crop in 3-5 fixed sentences filled from `dashboard.build` (below MSP while buying is open, low-price hotspots by
    district, prices to check, the district to look at first, reporting). The LLM rewords them for senior officers.
    The rewording is used only if the number guard passes and a second LLM call (`language/meaning.py`) says every
    figure and place still belongs to the same fact; otherwise the fixed sentences show. Cached per day, crop and
    language (a failed rewording is not cached). Found while building: one rewording kept every number but tied
    Hardoi's 16 cases to the slips sentence, another was garbled ("Mandis in 2..."). The meaning check catches both.
  - **Sale slip check** (`/slip`, linked from Ask; `slip.py`, `POST /api/slip`): the farmer photographs the slip after
    selling. Qwen (`VISION_MODEL`) copies the printed figures into fixed fields and never calculates; the farmer sees
    and corrects them, or types them. Code checks weight x rate against the total, total minus deductions against the
    amount paid (Rs 10 leeway), commission, labour and weighing against the `costs.yaml` charges (assumptions, and the
    page says so), the rate against that mandi's report for the crop within 3 days of the sale, and MSP while buying
    is open (with the helpline). The browser shrinks the photo to 1600 px; it is never stored, and no name or phone
    is read. Mock Barabanki slip: every figure read right in about 1.2 s; the planted Rs 1,000 shortfall and a high
    weighing charge were flagged. `/api/health` shows `vision_error`.
  - **Ask the dashboard** (`dash_ask.py`, `POST /api/dashboard/ask`; a box under the brief, typed or spoken): the LLM
    only picks the list (below MSP, low against nearby mandis, prices to check, latest prices, reporting, or none) and
    the period. Crop and district come from the farmer parser's dictionaries; keyword rules stand in when the LLM is
    down. Code builds the list with `dashboard.build` and keeps the district's rows. The page shows what was
    understood and who picked it, the rows (mandi names link to their pages) and a CSV (`saveCsv` moved to
    `lib/csv.ts`). On the 7 Dec snapshot, 7 of 7 real questions understood in 0.4-1.5 s, "barish kab hogi" as none;
    Sitapur paddy below MSP over 10 days gave 12 sales, the lowest Sidhauli at Rs 1,827.
  - **Limits:** neither new reader is measured on a question set like `eval_language`; the slip reader was tried on
    two mock slips only (real slips vary: handwriting, J-form layouts); the usual charges are still placeholders.
  - A dev server started before a new component file was added did not generate its Tailwind classes (the build
    did); restart `npm run dev` after adding a file.
  - 188 tests.
- [x] (8 Dec) **Draft notices to district officers** (`notice.py`, `GET /api/dashboard/notice`, page `/notice`): a
  "Notice" link on each row of the dashboard's below-MSP and low-price tables. Code fills a fixed letter (Hindi or
  English) from the dashboard's own row: the address to the District Agriculture Officer, the subject, the price,
  the shortfall against MSP (and the buying deadline) or against nearby mandis, the purchase centre nearest the mandi
  (straight line x 1.3), the request to check and report, the source and date, and a blank signature. The LLM may
  polish only the body paragraph, under the number guard and the meaning check. The official edits it, then copies
  or prints it (print shows the letter only); nothing is sent. A sale no longer on the lists (or older than 31 days)
  gives 404. Real drafts on the 7 Dec snapshot: 1-3 s each. 191 tests.
- [x] (8 Dec) **"My Mandi", the farmer's own page** (`/my`, `pages/My.tsx`, `lib/mine.ts`; in the masthead): the
  farmer's crop, load and place, saved on the phone only (localStorage), from a short form (which asks the usual
  parser) or "Save as My Mandi" on any answer. Each visit asks the engine again with today's prices (channel
  `my_mandi`) and shows the verdict and take-home (for a purchase-centre answer, the centre's take-home and its gain
  over the mandi), the last 14 days at the advised mandi as a small line, the days left in the MSP buying window,
  and the answers opened on this phone (20 kept; the same question on the same day keeps the latest). A link to the
  full answer. Google sign-in (below) copies it across phones.
- [x] (8 Dec) **Scheme answers in the government's own words** (`schemes.py`, `data/schemes.yaml`,
  `POST /api/schemes`, `GET /api/schemes`, page `/schemes` linked from Ask): 19 passages quoted word for word, 7 from
  government releases (PIB Kharif MSP 2026-27, PIB's PM-AASHA and pulses-mission backgrounders, All India Radio on
  UP's PSS buying) and 12 from news reports of UP's announcements (paddy dates and 48-hour payment, coarse grains,
  wheat registration and helpline, the potato schemes, marked "government order not yet seen"). Each has its
  publisher, date, link and an official/news flag. They were cut out of the downloaded pages by a script that
  fails unless every quote is an exact substring (DD News refused the download; All India Radio's Rabi MSP page had
  no article text, so neither is quoted). The LLM only picks a passage id (or none) from short descriptions we
  wrote; keyword rules (whole words, crop breaks ties) stand in. The reply is the quote with its source and link;
  none gives the helpline 1800-1800-150. Real questions: the LLM 10 of 10 sensible ("tractor subsidy" and "onion MSP"
  get the helpline); rules 10 of 11. Web page only for now; chat channels don't route to it yet. 195 tests.
- [x] (8 Dec) **My Mandi on every phone: Google sign-in** (`account.py`; `GET /api/me/config`, `POST/GET/PUT/DELETE
  /api/me`; the "On every phone" box on `/my`; `/privacy`).
  - Google's own button (Identity Services script, popup) gives an ID token; Google's tokeninfo endpoint checks it,
    and we check audience = our client and the issuer. The phone then holds our own HMAC token for 30 days, keyed
    by `DATABASE_URL` itself, so there is no extra secret (a new database address signs everyone out).
  - The database is Neon's free Postgres (project `mandi-salah`, Singapore, pooled address; `psycopg[binary]`, one
    connection per request). It holds one table, `my_mandi(uid, data jsonb, updated)`: uid = SHA-256 of the
    Google `sub`, data = the My Mandi copy (32 KB cap). No name or email; the first name is only shown, from Google's
    reply, and kept on the phone.
  - Sync (`lib/mine.ts`):
    - Signing in merges the phone's copy with the server's and saves the result on both.
    - Opening `/my` pulls what other phones saved; nothing is copied back until something changes on this phone.
    - Every save, removal or newly opened answer is copied up.
    - The newest crop, load and place wins (`mineAt`; a removal counts as a save); past answers are merged, 20
      newest.
  - "Delete my copy on the server" erases the row and signs out; other phones keep their own copies.
  - Without `DATABASE_URL` the box stays hidden.
  - The Google client ID is public (in `config.py`). `DATABASE_URL` goes in `.env` and on Render (`render.yaml`
    lists it).
  - Checked in Playwright with `/api/me` stubbed: another phone's save arrives, the lists merge, a removal copies up
    as removed, and Delete erases and signs out.
  - The `/privacy` page (English and Hindi, linked from Google's sign-in screen) lists what each channel keeps and
    which services see what.
  - 199 tests.
- [x] (8 Dec) **Complaints, routed** (`complaint.py`, `data/complaints.yaml`, `POST /api/complaint`,
  `GET /api/complaints/summary`, page `/complaint` linked from Ask, a box on the dashboard; on WhatsApp, Telegram and
  SMS for any message naming शिकायत / shikayat / complaint).
  - The LLM picks one of 5 problems (late payment, weighed short, centre closed or refused, extra fee or bribe,
    other) and where it happened (purchase centre, mandi, unknown). Keyword rules stand in, Roman and Devanagari
    plus English.
  - The district comes from the parser's dictionary of 75 districts.
  - The reply is the offices in order, each with its source and date, plus what to keep ready:
    - purchase centre: 1800-1800-150, then the District Food Marketing Officer;
    - mandi: the Mandi Samiti office (`assumption: true`; no Mandi Parishad complaint line was found);
    - short weighing: Legal Metrology, Lucknow (0522-2628063) and the National Consumer Helpline 1915;
    - always last: CM Helpline 1076 / Jansunwai.
  - Nothing is forwarded (that needs IGRS). Postgres keeps a count only (`complaints`: day, problem, place,
    district, channel), never the words, saved after the reply. The first connection after Neon's idle sleep timed
    out once at 8 s, so it now waits 15 s and tries twice.
  - The Postgres connection moved to `pg.py`, shared with sign-in.
  - Real run (Groq gpt-oss-120b): 10 of 10 sensible, in Hindi, Bhojpuri, Hinglish and English, 1.1-1.5 s warm. The
    test rows were removed from Neon.
  - Checked at 390 and 1440 px in both languages.
  - 204 tests.
- [x] (8 Dec) **What farmers are asking** (`questions.py`, `GET /api/questions/summary`, a box on the dashboard above
  the complaints).
  - Every answer from `advise()` (web, WhatsApp, Telegram, SMS, IVR; not a rebuilt link) adds a count row to Postgres
    (`questions`: day, crop, district, kind advice/msp, channel, language). Never the words or who asked. The district is
    the farmer's own, else the nearest mandi's. Saved by a background thread, so no answer or call step waits on Neon.
  - The box: weekly totals for 8 weeks, and the last 7 days by crop, district and channel (voice notes and follow-ups
    count with their channel).
  - One line sums up the week: fixed sentences filled by code ("most" only for a clear leader, never a tie), reworded
    by the LLM only under the brief's two checks (number guard and `meaning.kept`), once per day, language and count.
  - Checked locally against Neon and Groq (4 questions counted; the reworded line passed both checks) at 390 and
    1440 px in both languages; the test rows were removed.
  - 207 tests.
- [x] (8 Dec) **Rule watcher** (`rule_watch.py`, run by `scripts/collect_daily.cmd` before the price pull; its
  failure never stops the pull). It only reports: `data/rule_watch.json` (not in git) and lines in the collector
  log, `CHECK:` first.
  - Code only: every PIB release `msp.yaml` cites (PRID 2260618 Kharif, 2316941 Rabi) is read again, and each figure
    we take from it must still be written there. First run: 18 of 18 found.
  - New releases: PIB Delhi's month so far (`AllRelease.aspx`, English and Hindi; about 560 by 8 Dec) plus its RSS
    feeds (the latest 20, for the month's first evening). Titles are matched on MSP words, or buying words with a
    crop word; each word must start a word (धान sits inside प्रधानमंत्री). A matching release is read once; one
    the LLM couldn't read is tried again the next evening.
  - The LLM copies `{name, msp_rs, season}`; code drops any figure not written in the text, maps the printed name
    with the crop catalogue's words ("sesamum" added to sesame) and gives a verdict per figure: match (any of the
    crop's MSPs, so no variety is needed), differs, newer season (time to update), older season, not in our rules.
  - Measured on the two real releases: the first prompt copied last season's column (paddy 2369 for 2441), because
    the flattened table hid the headers. Rows and cells are now kept apart, and the prompt says the announced MSP
    comes first in a row. Then gpt-oss-20b: 6 of 6 runs right (Kharif 13 of 13 of our figures, Rabi 5 of 5; Ragi,
    Moong, Sunflower, Nigerseed, Safflower "not in our rules"; no false alarm), about 1.4 s each. 120b was over its
    daily token cap that afternoon, so it is unmeasured on the final prompt.
  - The scheduled task runs the main checkout's code: it takes effect once this is merged and pulled there.
  - 210 tests.
- [x] (8 Dec) **Does machine learning beat our method?** (`python -m app.ml_compare`, `data/ml_compare.json`, and
  `/evidence` in English and Hindi). Replayed weekly potato and paddy outlooks from 3 Jan 2022 to 16 Nov 2026
  across the six backtest districts. Every method got the same cases. Quantile gradient boosting used all available
  UP history through each quarterly cutoff, with fixed settings and only targets already known by then.
  - **14 days (7,697 cases):** quantile loss was 1.830 for ML, 2.040 for our seasonal method and 2.206 for all
    seasons. The paired 90% interval for ML minus our method was −0.263 to −0.153, resampling whole weeks. Band
    coverage was 72.7%, 75.9% and 76.8% respectively, against an 80% target.
  - **30 days (7,533 cases):** loss was 2.935 for ML, 3.030 for our method and 3.445 for all seasons. The shared
    waiting rule averaged +Rs 5.07/qtl for ML (417 waits, 62.6% paid), +Rs 0.83/qtl for our method (47 waits,
    61.7% paid) and zero for all seasons (no waits). Costs are assumed. This tests the price outlook and waiting at
    the same mandi. The headline backtest gain mostly comes from choosing the mandi.
  - **Limits:** the price series uses daily crop medians across the change from CEDA to data.gov.in, with a short
    overlap. The replay uses trading dates as availability dates, and adjacent forecast windows can overlap.
    Quarterly run on the full local database took 355.6 s. The live app still uses the seasonal method. Calibrate
    the ML bands and validate waiting on fresh data before considering a switch.
  - 216 tests. Frontend production build and evidence tables checked at 390 and 1440 px in both languages.
- [x] (8 Dec) **New frontend: "Highway"** (user asked for a full revamp with no ideas taken from Panchang; built on
  branch `ui/highway`, merged into main 8 Dec). Night-asphalt ground, NHAI green sign panels, milestone yellow for the
  advised route and the main action, facility blue for government information, amber for odds and "assumed".
  Overpass + Anek Devanagari. The signature is the gantry sign: mandis ranked by take-home, the advised one on the
  yellow lane; the 14-day outlook is a row of kilometre stones. A canvas night road moves behind the pages (GSAP,
  30 fps, off under reduced motion). Contract: `.impeccable/surfaces/frontend-src-pages-answer-tsx.md`. Every route
  and both UI languages checked at 360 px (no sideways scroll). A second direction, Chikankari, was stopped by the
  user. `DESIGN.md` still describes Panchang until it is rewritten from the shipped build. The Android app's status
  bar colour is compiled into the APK (brand red); rebuild it to match the dark site.
- [x] (8 Dec) **Charges on farmers' slips, for officials** (user asked for more features; the idea list's "farmer
  reports feed the dashboard"). After the slip check, "Share these charges with officials" (`POST /api/slip/share`):
  code checks the figures again and keeps, by mandi and district, only rates (commission %, labour and weighing per
  quintal, the gap to the mandi's own report) and which checks failed (`slip.report`; Postgres `slip_reports`). Never
  the photo, a name, a phone, the weight or an amount; the slip page and `/privacy` say so. The dashboard's box
  (`GET /api/charges/summary`) puts mandis whose slips charged more or paid under the mandi's report first, and sets
  farmers' median charges (with the count) against the `costs.yaml` rates. Nothing changes those rates by itself: a
  person does. Farmer-shared, not verified; anyone can share (no rate limit, demo scale). Checked against Neon end to
  end (slip → share → dashboard, both languages, 360 and 1440 px); the test rows were removed.
- [x] (8 Dec) **Backtest for wheat, mustard and onion** (`python -m app.backtest --more-only` updates only this
  section of `evidence.json`; a full run writes it too; `/evidence` shows it under the crop and district table). Same
  engine, load, districts and assumed costs, on data.gov.in history only (15 Oct 2025 to 4 Nov 2026), so no outlook and
  never "wait". Kept apart from the potato and paddy headline, which is unchanged (+65.4, +91.7, 86%).
  - A first run valued some mustard sales at feed typos (Banthara Rs 17,100 while UP sat near 6,000: one decision at
    +11,512/qtl, another at -10,705). So this section leaves out a decision when either realized price is over twice or
    under half the UP-wide median for the same class that day (`backtest.typo`, the engine's own `slip_test`; MSP crops
    only, so not onion): 11 left out. The headline does not apply this filter (the page says so).
  - **Result, 687 decisions:** the advice differed 305 times, won 79%, mean +152/qtl when it differed. Mustard 93 of
    191, won 72%, +172 (median +173). Onion 97 of 203, won 84%, +239 (median +174). Wheat 115 of 293, won 82%, +62
    (median +50). About 10 minutes on the full database.
- [x] (8 Dec) **Looks: night or day, and a crop's field** (user asked; `lib/theme.ts`, the sun/moon button in the
  header). Night is the default (the shipped Highway look); Day is a light ground for phones in sunlight (type
  15.8:1, muted 6.5:1; signs keep their night colours, so green, blue and yellow mean the same). The road's verges can
  show paddy, wheat, mustard or potato fields, a plain road, or "Match my crop", which follows the crop of the answer,
  mandi, My Mandi or dashboard page in view (pulses and cotton keep the plain road). Maps use OpenFreeMap's positron
  style by day. Saved on the phone (`ui-mode`, `ui-field`) and set before the first paint by a script in
  `index.html`. Below 400 px the wordmark shows one name, so the look and language buttons fit (checked 320-1440 px,
  every route at 360 px by day). `DESIGN.md` doesn't describe the looks yet.
- [x] (8 Dec) **Farmer planning tools** (PR #51 by a teammate, reviewed and fixed before merging):
  - **Mandi finder** (`/dashboard?view=markets`, `POST /api/market-plan`): mandis by distance, price, transport or
    take-home from a typed place or GPS, with filters and a map. With a load it is `decide()` itself, logged to
    `advice_log` as channel `market_plan`, like the mandi page.
  - **On the answer page:** a trader offer or confirmed price weighed against the advice, the price to ask for, and a
    trip summary to download or share (it names the price's source and leaves out the farmer's location).
  - **Saved crops** (`/dashboard/saved`, `POST /api/crop-updates`): follow a crop by district and variety, with alerts
    for a new report, buying opening or a watched price, shown while the app is open. Synced through sign-in, with
    sales and removals merged under a row lock (`account.merge_account_data`).
  - **Scheme questionnaire** on `/schemes` (`/api/schemes/discover`): rule-based cards (purchase centre, PSS, potato
    support, PM-KISAN, PMFBY), each "check eligibility" with its official link. No AI.
  - **Ask:** a crop-details form alongside the text box.
  - **Fixed in review:**
    - Prices shown without a load (the finder, saved-crop reports, the dashboard's map points) now carry the
      engine's slip test (`lookup.class_slips`), plus the nearby check in the finder. Barabanki mustard at Rs 18,000
      (UP median ~8,000) had topped the price list unflagged. A slip is sorted last, marked "check this price", and
      never sets off a price alert.
    - The finder names its source.
    - Hindi "take-home" is "हाथ में", not "बचत" (savings).
    - Saved-crop reports carry Hindi mandi names.
    - A browser alert is kept only if a test notification shows: Android's Chrome (and the app) refuse page
      notifications without a service worker, so there it falls back to the page.
  - **Behaviour change:** answers asked from fields alone (no words) are not reworded by the LLM, which saves Groq's
    quota.
  - 224 backend tests and 11 frontend tests; CI now runs lint and the frontend tests too.
- [x] (8 Dec) **Several crops in one question** (user asked): "40 quintal aloo aur 20 quintal tamatar" was answered
  as 40 quintals of tomato. The parser kept one crop (the longest name) and the first quantity.
  - Code finds every crop named (`crops.mentions`) and gives each its own quantity (`rules_parser.loads`): a quantity
    belongs to the nearest crop not cut off from it by "aur"/"and"/a comma. When several crops are named, this
    pairing outranks the LLM's one crop field. A crop with no quantity of its own is asked for, never guessed.
  - The first crop with a quantity is answered first; the others ride in `Slots.also` (3 at most).
  - **Web:** `/api/ask` returns `also`: each other crop's own answer (id, link, first sentence), or none when it
    has no quantity. The answer page lists them under "You also asked about", with a quantity box for those
    without one. The extra answers are asked from fields, so the LLM doesn't reword them (Groq's quota).
  - **WhatsApp, Telegram, SMS:** every answer in one reply, separated by a rule, plus "send the crop with its
    quantity" (`also_need_qty`) for one without. The other crops wait while a place is asked for; once
    answered they are cleared, so "60 quintal ho to?" concerns the first crop.
  - **IVR:** answers the first crop and says to ask about the others separately (`ivr_also`).
  - **All the crops together, on the web page** (`engine/combine.py`, `record["combined"]`, `components/AllCrops.tsx`;
    user asked):
    - Each crop's own answer pays for its own trip. Crops sent to one place can share a vehicle
      (trips = ceil(total load / capacity)), so every assignment of the crops to the places each can be sold today
      is costed with the same formula. The places are the mandis its answer compared (never a likely slip) and the
      purchase centre while buying is open.
    - The page shows the best plan's total and its trips, each crop's sum (sale − charges − its share of the trip,
      by load = in hand), and each crop alone on its own trip, with their total.
    - The plan leaves a crop's own advice only for at least Rs 20/qtl over the whole load. A crop whose answer says
      wait or has no price stays out.
    - A trip calling at two mandis is not considered.
    - Real cases on the 7 Dec snapshot: Kanpur potato 30 + onion 8 qtl, both to Fatehpur in one tractor trip, Rs 2,070
      more than two trips. Unnao wheat + mustard to Barabanki, +Rs 1,993. In 36 more questions no plan sent a crop
      elsewhere than its own answer: price gaps between mandis outweigh a trip.
  - **The Awadhi and Bhojpuri wording of both new sentences is not native-checked.**
  - Checked: none of the 184 eval questions now reads as two crops. On the 7 Dec snapshot, three questions took
    about 3 s each. 239 backend tests.
- [x] (9 Dec) **Complaints: a ready application, two more problems, the rule that settles them** (user pasted another
  AI's list of six ideas; four were taken):
  - **Two new problems**, listed before "centre closed" so ties go to them: rejected or cut for moisture or quality
    (`quality_cut`) and registration, token or Farmer ID (`token_issue`). Both are routed to the helpline, then
    the District Food Marketing Officer, then CM 1076; a quality cut at a mandi goes to the Mandi Samiti, then
    CM 1076. Keyword rules know them in Roman and Devanagari (nami, rijekt, token, panjikaran, अंगूठा...).
  - **The rule, with its source** (`complaint.note`, from `msp.yaml`): the official moisture and quality limits
    for a quality cut (the crop's own when one is named, else every crop's moisture limit), or the Farmer ID rule
    with the eproc registration link for a token problem. Chat replies carry it too.
  - **A ready application and a call script** on `/complaint`, editable, with Copy, Share (the share sheet, else
    `wa.me`) and Listen. **Written by code, not the LLM**:
    - fixed sentences, the farmer's own words quoted as typed, the reply's `ask` line (new for every problem in
      `complaints.yaml`) and the keep-ready list in the first person;
    - [blanks] for the name, village and mobile;
    - addressed to the first office that isn't a phone line (`fcs` and `nch` take calls).
  - **From a slip check**, the slip's figures and the checks that caused the complaint (`ComplaintPick.because`)
    ride along in the browser (router state, gone on reload) and appear as first-person facts ("I was paid
    Rs 24,600: Rs 1,000 short"). Never our assumed rates or the MSP check: private trade isn't bound by MSP.
  - **A district picker** in the reply. It is filled from the words, else from My Mandi, and fills the district
    into the offices' names and the application. A picked district is not counted again.
  - **Hours** are shown only where a source states them: the National Consumer Helpline, 8 am to 8 pm.
  - **Not taken:**
    - a personal complaint tracker (it would change the sign-in sync);
    - the district complaint badge;
    - a Mandi Parishad line (no number could be checked);
    - `below_msp` as a complaint (selling below MSP at a mandi breaks no rule).
  - Checked at 360 and 390 px in both languages, slip to complaint through the real slip page. 241 backend tests.
- [x] (9 Dec) **Price alerts on Telegram and SMS** (`alerts.py`; user asked). After an answer the farmer sends
  ALERT (अलर्ट); STOP deletes everything kept. Each new snapshot redeploys Render, and a minute after start the
  service works out every saved question again, once per price day (`alert_runs` in Postgres). A message goes out only
  when the advice turned from wait or store to sell, or the take-home rose ≥ Rs 50/qtl since sign-up or the last
  alert (`costs.yaml alerts`, an assumption); never on a price flagged as a slip, at most once a crop in 3 days, 40 SMS
  a run. It is the headline (code-filled template, four languages) plus the full answer and link; Telegram also gets
  the voice note. WhatsApp answers point to Telegram and SMS (Meta needs an approved template to message first).
  - Kept only while on: the chat id or number **encrypted** (Fernet, key derived from `WA_APP_SECRET`, which is not
    in the database), a keyed code to find it, the question (a pin rounded to ~100 m), 30 days at most. `/privacy`
    says so. Checked against Neon with a fake chat (sign-up, a forced check that sent once and moved the baseline, a
    second check that sent nothing, STOP) and cleaned up. `python -m app.alerts run --dry-run` shows what would go.
  - Awadhi and Bhojpuri alert wording is not native-checked. `/api/health` shows `alerts`.
  - Found on the way: test runs wrote question counts into the real Neon database (189 rows dated the tests' 2 Dec).
    `tests/conftest.py` now blanks `DATABASE_URL` for every test.
  - 246 tests.
- [x] (9 Dec) **The farmer's selling deadline is respected** (from a pasted outside review; checked in the code
  first). `sell_within_days` was parsed but never used, so "aaj hi bechna hai" could still get a 30-day hold. And the
  parser set it for "Aaj bechi ki ruki?" too, the Ask page's own sell-or-wait question, so wiring it as it was would
  have dropped the comparison that question asks for.
  - `rules_parser.deadline`: only must-sell phrases set it ("aaj hi", "bechna hai", "paise chahiye", Awadhi बेचै का
    है, Bhojpuri बेचे के बा); any wait word ("ruku", "रुकूँ", "cold store") means a comparison and no deadline.
    The rules alone decide this field (`parse.parse_query`), as they already outvote the model on dialect.
  - `decide.outlook_at`: waiting that would pay past the deadline is not advised (`hold_ruled_out`); the outlook
    and odds still show, and the answer says why (`deadline_today/tomorrow/week`, four languages; Awadhi and
    Bhojpuri not native-checked). The backtest sets no deadline, so the evidence is unchanged.
  - 249 tests.
- [x] (9 Dec) **English questions answered in English** (found by the full live check). gpt-oss labels plain English
  "hi" ("I have 30 quintals of wheat in Hardoi, where should I sell it?" got a Hindi answer on every channel; the web
  page sends no language with typed text). The rules' English call now outvotes the model, and the rules call English
  only with two English words and no Roman Hindi ones (`rules_parser.HINGLISH`), so "mera gehun hai, sell karu ya
  wait?" stays Hindi. None of the 184 eval texts in Hindi or a dialect reads as English. 250 tests.
- [x] (9 Dec) **Weather before a hold, arrivals beside the load, buyer agreements** (PR #60 by a teammate, reviewed
  and fixed before merging):
  - **Rain check** (`engine/weather.py`): only when the engine advises hold or store, Open-Meteo's 3-day rain at the
    farmer's point rounded to 0.1° (2 s timeout, cached an hour). Any day ≥ 10 mm (a product threshold, not an official
    one): a load said to be in the open (`Slots.storage_exposure`, from the words or a button on the page) is sold
    instead, a covered one keeps the hold, unknown cover gets "wait only if you can keep it dry". The backtest never
    checks the weather (`check_weather=False`), so the evidence is unchanged.
  - **Arrivals** (`engine/arrivals.py`): each mandi row compares the load with the median of at least 3 reported days
    of the last 14 (latest at most 7 days old) from one source. A load above it adds "confirm a buyer for the whole
    load" (`large_load`). Sources: UP Krishi Vipran's public centre report (Barabanki, Lucknow, Safdarganj only;
    `collectors/up_arrivals.py`) and e-NAM's public trade report (`collectors/enam.py`), both pulled by
    `collect_daily.cmd` after the prices (a failure never stops the publish). The dashboard's arrival season stays
    CEDA only. Figures are as the portal publishes them (Safdarganj reports a flat 100 quintals most days).
  - **Buyer agreements** on the answer page ("Agreed with a buyer? Plan the rest"): each buyer's quantity, price and
    costs, kept in the browser only; the rest of the load is priced at every mandi (`POST
    /api/answer/{id}/remaining-mandis`, `decide(mandis_only=True)`), against the whole load at the best mandi.
  - Answers with a weather or large-load sentence are never reworded by the LLM and show "wording not yet reviewed":
    the new Awadhi and Bhojpuri sentences are not native-checked.
  - **Fixed in review:** the buyer panel opened in full (₹0 totals and an empty form) on every answer; it is now a
    collapsed section like the others, and the arrivals warning's link opens it. Amounts with paise showed one
    decimal (₹85,859.2). The mandi table no longer repeats "arrivals unavailable" on every row (most mandis report
    none). In chat, a rain word skipped the topic picker even when the answer had no forecast, so "why this mandi?"
    with "barish" in it got the helpline.
  - 310 backend tests (1 skipped) and 28 frontend tests.
- [ ] Next steps:
  - IVR history (5 Dec; all fixed and verified by real calls on 6 Dec, see the IVR item): the three `TWILIO_*` keys are on Render (set through the user's Chrome), and Render accepts a
    Twilio-signed step (200, the language menu). Twilio's 2026 trial refuses `Method` on the Calls API (400 "limited
    parameter access"; dropped, POST is the default) but accepts our own `Url`. A call then needs the farmer's
    number added as a **verified tester** (One Console → Make a voice call → To → Add a verified tester; else 422
    code 573002). Each tester gets its own trial number, so our `From` is refused (403 573003) and `call()` retries
    without it. The first real call (5 Dec, 6 s) hung up at once: Render refused Twilio's step with 403, as the trial
    fetches TwiML through its own proxy. So a step that fails the signature is answered only if its CallSid is a call
    live on our account (`ivr.live_call`, Twilio API, once per call), and refusals are logged (header present, user
    agent; no secrets). The trial allows 5 s per step; on Render the answer step takes 2.7 s. The second real call
    (19 s) got the menu (200) but its next step never reached Render: relative action URLs resolve against the
    trial's proxy, so every action and redirect URL is now absolute (`_url`). The WaveNet voice reading Awadhi
    and hi-IN recognition of dialect speech were checked on a real call (user, 7 Dec). On the trial only verified testers (5 at
    most) get the call-back, so add a judge's phone first; about 70 free minutes remain.
  - Measure speech accuracy per language (user requirement) on the team's recordings: Whisper for voice notes, and a
    real call for Twilio's hi-IN recognition.
  - WhatsApp beyond the test number's 5 allowed phones needs Meta business verification and a real number. Rechecked
    5 Dec on the new app: test number VERIFIED, quality GREEN, CONNECTED.
