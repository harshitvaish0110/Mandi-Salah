"""Collector CLI, used by hand and by the Windows scheduled task.

    python -m app.collectors.run master                 # UP mandi list from Agmarknet (no key)
    python -m app.collectors.run datagov                # today's UP prices (DATAGOV_API_KEY)
    python -m app.collectors.run arrivals               # recent arrivals from UP Krishi Vipran and e-NAM
    python -m app.collectors.run ceda --from 2019-01-01 # history for the demo districts (CEDA_API_KEY)
    python -m app.collectors.run roads                  # road km between neighbouring mandis (public OSRM), cached
    python -m app.collectors.run centres                # UP purchase centres (eproc public report) -> data/purchase_centres.csv.gz
"""
import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

from .. import db
from ..config import settings
from ..engine.arrivals import WINDOW_DAYS
from ..engine.decide import today_ist
from . import agmarknet, ceda, centres, datagov, enam, geocode, up_arrivals
from .http import make_client, redact


def cmd_centres(con) -> int:
    with make_client() as client:
        rows = centres.fetch(client, settings.data_dir / "raw" / "eproc")
    centres.write_csv(rows, settings.data_dir / "purchase_centres.csv.gz")
    by = {c: sum(r["crop"] == c for r in rows) for c in centres.CROPS}
    print(f"purchase centres with coordinates: {by}")
    return len(rows)


def cmd_master(con) -> int:
    with make_client() as client:
        rows = agmarknet.up_mandis(client)
    con.executemany(
        "INSERT INTO mandis (name, district, agmarknet_market_id, agmarknet_district_id) VALUES (?,?,?,?) "
        "ON CONFLICT (name) DO UPDATE SET district=excluded.district, "
        "agmarknet_market_id=excluded.agmarknet_market_id, agmarknet_district_id=excluded.agmarknet_district_id",
        [(r["name"], r["district"], r["agmarknet_market_id"], r["agmarknet_district_id"]) for r in rows])
    con.commit()
    print(f"UP mandis on Agmarknet: {len(rows)} across {len({r['district'] for r in rows})} districts")
    return len(rows)


def cmd_geocode(con) -> int:
    with make_client() as client:
        n = geocode.geocode_missing(con, client)
        moved = geocode.fix_far_mandis(con, client)
    left = con.execute("SELECT COUNT(*) FROM mandis WHERE lat IS NULL").fetchone()[0]
    print(f"geocoded {n} mandis; {left} still missing; {moved} moved back inside their district")
    return n + moved


def cmd_datagov(con) -> int:
    raw_dir = settings.data_dir / "raw" / "datagov" / date.today().isoformat()
    with make_client() as client:  # each page is stored as it arrives, so a late 429 keeps what we got
        rows = datagov.fetch(client, settings.datagov_api_key, raw_dir=raw_dir,
                             save=lambda page: db.upsert_prices(con, page))
    n = len(rows)
    days = sorted({r["date"] for r in rows})
    print(f"data.gov.in: {n} UP price rows for {', '.join(days) or 'no date'}; raw pages in {raw_dir}")
    return n


def cmd_enam(con, today: date, path: Path | None = None, end: date | None = None) -> int:
    if path:
        end = min(end or today, today)
        start = end - timedelta(days=WINDOW_DAYS - 1)
        report = json.loads(path.read_text(encoding="utf-8-sig"))
    else:
        # The public trading form offers the last seven completed days.
        start, end = today - timedelta(days=7), today - timedelta(days=1)
        with make_client() as client:
            report = enam.fetch(client, start, end)
    n = enam.store(con, report, start, end)
    print(f"e-NAM: {n} daily arrivals for mapped UP mandis between {start} and {end}")
    return n


def cmd_arrivals(con, today: date, path: Path | None = None, end: date | None = None) -> int:
    if path is not None:
        return cmd_enam(con, today, path, end)
    counts = []
    try:
        with make_client() as client:
            count = up_arrivals.refresh(con, client, today - timedelta(days=1))
        print(f"UP Krishi Vipran: {count} daily arrivals")
        counts.append(count)
    except (ValueError, httpx.HTTPError) as exc:
        print(f"UP Krishi Vipran unavailable: {type(exc).__name__}", file=sys.stderr)
    try:
        counts.append(cmd_enam(con, today))
    except (ValueError, httpx.HTTPError) as exc:
        print(f"e-NAM unavailable: {type(exc).__name__}", file=sys.stderr)
    if not counts:
        raise ValueError("Neither source returned a valid arrival report")
    return sum(counts)


def cmd_history(con, start: date, end: date, crops) -> int:
    """Fill past days from data.gov.in's variety-wise dataset, newest first (the live window and the latest season
    matter most). A finished crop-day leaves a `done` marker under data/raw/datagov-history, so a rerun resumes."""
    names = {ceda.market_key(r["name"]): r["name"] for r in con.execute("SELECT name FROM mandis")}
    root = settings.data_dir / "raw" / "datagov-history"
    total, day = 0, end

    def save(page):  # older rows name mandis without "APMC": store them under Agmarknet's names
        for r in page:
            r["market"] = names.get(ceda.market_key(r["market"]), r["market"])
        db.upsert_prices(con, page)

    with make_client() as client:
        while day >= start:
            for crop in crops:
                d = root / crop / day.isoformat()
                if (d / "done").exists():
                    continue
                for attempt in range(6):  # a long unattended run rides out rate limits instead of dying
                    try:
                        rows = datagov.history_day(client, settings.datagov_api_key, None if crop == "ALL" else crop,
                                                   day, raw_dir=d, save=save)
                        break
                    except httpx.HTTPStatusError as e:
                        if e.response.status_code != 429 or attempt == 5:
                            raise
                        print(f"history {crop} {day}: rate limited, pausing 5 min", flush=True)
                        time.sleep(300)
                (d / "done").write_text(str(len(rows)), encoding="utf-8")
                total += len(rows)
                print(f"history {crop} {day}: {len(rows)} rows", flush=True)
            day -= timedelta(days=1)
    print(f"history: {total} rows stored")
    return total


def cmd_ceda(con, start: date, end: date, crops, districts, quantities: bool) -> int:
    # raw responses double as the resume point: a rerun reuses them instead of spending the 40-an-hour quota
    client = ceda.CedaClient(settings.ceda_api_key, raw_dir=settings.data_dir / "raw" / "ceda")
    # store CEDA history under Agmarknet's mandi names, so it joins to coordinates and to data.gov.in rows
    names = {ceda.market_key(r["name"]): r["name"] for r in con.execute("SELECT name FROM mandis")}
    total = 0
    kinds = ("quantities",) if quantities else ("prices",)
    for kind, rows in ceda.backfill(client, start, end, crops, districts, kinds=kinds):
        for r in rows:
            r["market"] = names.get(ceda.market_key(r["market"]), r["market"])
        if kind == "prices":
            total += db.upsert_prices(con, rows)
        elif rows:
            con.executemany(
                "INSERT OR REPLACE INTO quantities (date, market, market_id, commodity, quantity, unit, source, pulled_at) "
                "VALUES (:date, :market, :market_id, :commodity, :quantity, :unit, :source, :pulled_at)", rows)
            con.commit()
    print(f"CEDA: {total} price rows stored")
    return total


def cmd_roads(con) -> int:
    """Road km from every mandi to its nearest neighbours within the advice radius, cached in road_km, so the mandi
    page answers at once instead of waiting on the public OSRM server. Resumable: cached pairs are skipped."""
    from ..engine import geo
    from ..engine.decide import RADIUS_KM
    mandis = [dict(r) for r in con.execute("SELECT name AS market, lat, lon FROM mandis WHERE lat IS NOT NULL")]
    done = 0
    with make_client(30) as client:
        for i, o in enumerate(mandis, 1):
            near = sorted((geo.haversine_km(o["lat"], o["lon"], m["lat"], m["lon"]), m["market"], m) for m in mandis)
            near = [m for d, _, m in near if d <= RADIUS_KM][:90]      # itself first (0 km); OSRM's demo caps tables
            key = f"{o['lat']:.3f},{o['lon']:.3f}"
            cached = {r[0] for r in con.execute("SELECT market FROM road_km WHERE origin = ?", (key,))}
            if all(m["market"] in cached for m in near):
                continue
            geo.road_km(con, client, o, near, retries=2, timeout=20)
            done += 1
            if i % 25 == 0:
                print(f"roads: {i}/{len(mandis)} mandis", flush=True)
            time.sleep(1)                                              # be polite to the public server
    return done


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.collectors.run")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("master")
    sub.add_parser("geocode")
    sub.add_parser("datagov")
    a = sub.add_parser("arrivals", help="daily arrivals from UP Krishi Vipran pilot mandis and e-NAM")
    a.add_argument("--input", type=Path, help="read a saved JSON response from the same e-NAM report")
    a.add_argument("--to", dest="end", type=date.fromisoformat, help="last reporting date in a saved report (IST)")
    sub.add_parser("roads")
    sub.add_parser("centres")
    h = sub.add_parser("history", help="past days from data.gov.in's variety-wise dataset (fills the gap after CEDA)")
    h.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2025, 10, 15))
    h.add_argument("--to", dest="end", type=date.fromisoformat, default=date.today() - timedelta(days=1))
    h.add_argument("--crops", nargs="*", default=["ALL"],
                   help='commodity names as data.gov.in spells them, or ALL for every commodity (default)')
    c = sub.add_parser("ceda")
    c.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2019, 1, 1))
    # CEDA's data ended 30 Oct 2025 (checked 2 Dec 2026); pass --to if it starts updating again
    c.add_argument("--to", dest="end", type=date.fromisoformat, default=date(2025, 12, 31))
    c.add_argument("--crops", nargs="*", choices=list(ceda.COMMODITIES))
    c.add_argument("--districts", nargs="*")
    c.add_argument("--quantities", action="store_true", help="fetch arrivals instead of prices")
    args = p.parse_args(argv)
    if args.cmd == "arrivals" and args.end and not args.input:
        p.error("--to requires a saved e-NAM report via --input")

    con = db.connect()
    started = db.now_utc()
    try:
        if args.cmd == "master":
            n = cmd_master(con)
        elif args.cmd == "geocode":
            n = cmd_geocode(con)
        elif args.cmd == "history":
            n = cmd_history(con, args.start, args.end, args.crops)
        elif args.cmd == "datagov":
            n = cmd_datagov(con)
        elif args.cmd == "arrivals":
            n = cmd_arrivals(con, today_ist(), args.input, args.end)
        elif args.cmd == "centres":
            n = cmd_centres(con)
        elif args.cmd == "roads":
            n = cmd_roads(con)
        else:
            n = cmd_ceda(con, args.start, args.end, args.crops, args.districts, args.quantities)
    except Exception as e:  # recorded in fetch_log so a failed scheduled run is visible later
        msg = redact(f"{type(e).__name__}: {e}")
        db.log_fetch(con, args.cmd, started, 0, "error", msg[:500])
        print(f"{args.cmd} failed: {msg}", file=sys.stderr)
        return 1
    db.log_fetch(con, args.cmd, started, n, "ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
