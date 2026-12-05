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
- **Claude only does two jobs:**
  - (a) parse the farmer's words into slots and detect the language (hi / awadhi / bhojpuri);
  - (b) render the answer template, which uses `{placeholders}`, in that language.
  **It never computes or writes a number.** The number guard checks every language.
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
  - Potato and paddy are proven end to end; wheat, mustard and onion get prices, take-home and MSP.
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
- **enam.gov.in** — e-NAM trade dashboard (JSF app); only ~125 UP mandis, different (trade) data. Not needed.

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
python -m app.backtest                   # rolling-origin backtest -> data/evidence.json
python -m app.snapshot                   # freeze data/snapshot.db for the Render deploy
python -m uvicorn app.main:app --port 8000
python -m pytest -q
cd ..\frontend && npm run dev           # http://localhost:5173 (proxies /api to :8000)
```
- `frontend/node_modules` is a junction to `C:\Users\harsh\.node_modules\mandi-salah-frontend`, so OneDrive doesn't
  sync it.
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

## Status (updated 5 Dec 2026)
- [x] Plan approved
- [x] Collectors written for data.gov.in, CEDA and Agmarknet master data.
  - 251 UP mandis loaded and geocoded; 63 sit at the district centre (`geocode_source` says so).
- [x] Engine: units, per-trip take-home, MSP rules (official sources), district-name normaliser.
- [x] Language: rule parser (hi / awadhi / bhojpuri / en), Claude parser with fallback, answer templates in 4
      languages, Hindi number words for voice, placeholder guard. **Awadhi and Bhojpuri wording needs native review.**
- [x] Design direction picked: **Panchang Calendar** (Impeccable).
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
      `scripts/collect_daily.cmd`.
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
  - Devanagari names exist for the ~53 mandis within 130 km of Lucknow (team to check). Other mandis use English names
    until Bhashini transliteration is wired in.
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
    - All of this rests on assumed transport costs.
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
    numbers, never operator senders like "VM-AIRTEL". Re-deliveries are answered once (`wa_seen`, id `sms:<_id>`).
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
- [x] (4 Dec) **IVR callback** (`app/ivr.py`, `POST /api/ivr`). Built and tested with signed simulated requests;
  **no real call yet** (the Twilio trial has no balance or number).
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
- [ ] Next steps:
  - IVR (5 Dec): the three `TWILIO_*` keys are on Render (set through the user's Chrome), and Render accepts a
    Twilio-signed step (200, the language menu). Twilio's 2026 trial refuses `Method` on the Calls API (400 "limited
    parameter access"; dropped, POST is the default) but accepts our own `Url`. A call then needs the farmer's
    number added as a **verified tester** (One Console → Make a voice call → To → Add a verified tester; else 422
    code 573002). Each tester gets its own trial number, so our `From` is refused (403 573003) and `call()` retries
    without it. The first real call (5 Dec, 6 s) hung up at once: Render refused Twilio's step with 403, as the trial
    fetches TwiML through its own proxy. So a step that fails the signature is answered only if its CallSid is a call
    live on our account (`ivr.live_call`, Twilio API, once per call), and refusals are logged (header present, user
    agent; no secrets). The trial allows 5 s per step; on Render the answer step takes 2.7 s. Then a real call checks
    the WaveNet voice reading Awadhi/Bhojpuri, the language menu, and hi-IN speech recognition on dialect speech.
  - Measure speech accuracy per language (user requirement) on the team's recordings: Whisper for voice notes, and a
    real call for Twilio's hi-IN recognition.
  - WhatsApp beyond the test number's 5 allowed phones needs Meta business verification and a real number. Rechecked
    5 Dec on the new app: test number VERIFIED, quality GREEN, CONNECTED.
