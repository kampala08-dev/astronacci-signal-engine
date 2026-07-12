"""Analisis penuh watchlist + render chart PNG per emiten (dan IHSG).

Menjalankan pipeline Astronacci untuk SELURUH watchlist sekaligus:
1. Unduh harga (paralel, dengan cache harian) untuk IHSG + semua emiten.
2. Cek kualitas data (PRD 7): emiten cacat ditandai "belum tercakup".
3. Zigzag pivot -> Fibonacci time projection -> match event astrologi.
4. Render satu chart PNG per emiten (candlestick + pivot + proyeksi + match).
5. Tulis kalender Excel gabungan + ringkasan JSON.

Pemakaian:
    python analyze_watchlist.py [--watchlist PATH] [--horizon HARI]
                                [--deviation PCT] [--workers N] [--no-cache]
"""

from __future__ import annotations

import argparse
import json
import pickle
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from astronacci import astro, charts, config, data, fibtime, matcher, report, zigzag
from astronacci.models import Match, TickerQuality

_CACHE_DIR = config.DATA_DIR / "prices_cache"
_CHART_DIR = config.OUTPUT_DIR / "charts"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="analyze_watchlist",
        description="Analisis Astronacci + chart PNG untuk seluruh watchlist.",
    )
    p.add_argument("--watchlist", type=Path, default=config.WATCHLIST_FILE)
    p.add_argument("--horizon", type=int, default=config.HORIZON_DAYS)
    p.add_argument(
        "--deviation", type=float, default=None,
        help="deviasi zigzag fixed (%%); default: ADAPTIF per emiten dari "
             "volatilitas harian (clamp 5-12%%)",
    )
    p.add_argument("--workers", type=int, default=8, help="thread unduh paralel")
    p.add_argument("--no-cache", action="store_true", help="abaikan cache harga")
    return p.parse_args(argv)


def _fetch_cached(symbol: str, use_cache: bool):
    """Unduh (atau ambil dari cache pkl harian) riwayat harga satu simbol."""
    stamp = date.today().isoformat()
    cache_file = _CACHE_DIR / f"{symbol.replace('^', '_idx_')}_{stamp}.pkl"
    if use_cache and cache_file.exists():
        try:
            with open(cache_file, "rb") as f:
                return pickle.load(f)
        except Exception:
            pass
    df = data.fetch_history(symbol)
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "wb") as f:
            pickle.dump(df, f)
    except Exception:
        pass
    return df


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    today = date.today()
    horizon_end = today + timedelta(days=args.horizon)

    # IHSG + XAUUSD selalu di depan (dua objek riset disertasi: JCI & Gold).
    tickers: list[tuple[str, str]] = [
        ("IHSG", config.INDEX_TICKER),
        ("XAUUSD", config.GOLD_TICKER),
    ]
    try:
        tickers += data.load_watchlist(args.watchlist)
    except FileNotFoundError:
        print(f"ERROR: watchlist tidak ditemukan: {args.watchlist}")
        return 1

    print(f"Emiten dianalisis : {len(tickers)} (termasuk IHSG)")
    print(f"Window proyeksi   : {today.isoformat()} s/d {horizon_end.isoformat()}")
    dev_label = (f"{args.deviation}% (fixed)" if args.deviation is not None
                 else "adaptif per emiten (clamp "
                      f"{config.ZIGZAG_DEVIATION_MIN}-{config.ZIGZAG_DEVIATION_MAX}%)")
    print(f"Deviasi zigzag    : {dev_label}")

    # 1. Kalender astrologi (sekali) dengan buffer toleransi matcher.
    print("Membangun kalender astrologi (Skyfield DE421) ...")
    buffer = timedelta(days=config.MATCH_TOLERANCE_DAYS)
    astro_events = astro.build_calendar(today - buffer, horizon_end + buffer)
    print(f"  {len(astro_events)} event astrologi pada window (termasuk buffer).")

    # 2. Unduh harga paralel.
    print(f"Mengunduh harga ({args.workers} thread, cache harian) ...")
    use_cache = not args.no_cache
    frames: dict[str, object] = {}
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futures = {
            ex.submit(_fetch_cached, sym, use_cache): (label, sym)
            for label, sym in tickers
        }
        for i, fut in enumerate(futures, start=1):
            label, sym = futures[fut]
            try:
                frames[label] = fut.result()
            except Exception as exc:
                frames[label] = None
                print(f"  [unduh gagal] {label} ({sym}): {exc}")
            if i % 25 == 0:
                print(f"  ... {i}/{len(tickers)} selesai diunduh")

    # 3-4. Analisis + render chart per ticker.
    _CHART_DIR.mkdir(parents=True, exist_ok=True)
    all_matches: list[Match] = []
    all_quality: list[TickerQuality] = []
    ringkasan: list[dict] = []

    for idx, (label, sym) in enumerate(tickers, start=1):
        chart_path = _CHART_DIR / f"{label}.png"
        rec = {"emiten": label, "simbol": sym, "chart": str(chart_path)}
        try:
            df = frames.get(label)
            q = data.assess_quality(label, df if df is not None else _empty())
            all_quality.append(q)

            pivots = projections = clusters = []
            matches: list[Match] = []
            deviation = (args.deviation if args.deviation is not None
                         else zigzag.adaptive_deviation(df))
            rec["deviation"] = deviation
            if df is not None and not df.empty:
                pivots = zigzag.find_pivots(df, deviation)
                if q.ok:
                    projections = fibtime.project_multi(pivots, today, horizon_end)
                    clusters = fibtime.find_clusters(projections)
                    matches = matcher.match_events(
                        label, astro_events, clusters, today,
                        market=config.market_for(label),
                    )
                    all_matches.extend(matches)
                charts.render_signal_chart(
                    label, df, matches, q, today, horizon_end, chart_path,
                )
            else:
                charts.render_placeholder(label, q.reason, chart_path)

            cluster_kuat = sum(
                1 for c in clusters
                if c.n_pairs >= config.CLUSTER_MIN_PAIRS
            )
            rec.update(found=q.found, ok=q.ok, rows=q.rows,
                       latest=q.latest_date.isoformat() if q.latest_date else None,
                       pivots=len(pivots), proyeksi=len(projections),
                       cluster=len(clusters), cluster_kuat=cluster_kuat,
                       match=len(matches), reason=q.reason)
        except Exception as exc:  # satu ticker error tidak menghentikan run
            all_quality.append(
                TickerQuality(ticker=label, found=False, ok=False, reason=str(exc))
            )
            rec.update(found=False, ok=False, error=str(exc))
            try:
                charts.render_placeholder(label, f"error: {exc}", chart_path)
            except Exception:
                pass

        ringkasan.append(rec)
        if idx % 25 == 0 or idx == len(tickers):
            print(f"  ... {idx}/{len(tickers)} dianalisis + chart")

    # 5. Ringkasan JSON dulu (selalu ditulis), lalu kalender Excel.
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    summary_path = config.OUTPUT_DIR / f"analysis_summary_{today.isoformat()}.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(ringkasan, f, indent=2, default=str)

    xlsx = config.OUTPUT_DIR / f"astronacci_calendar_{today.isoformat()}.xlsx"
    try:
        report.write_excel(all_matches, all_quality, xlsx, datetime.now(), horizon_end)
    except PermissionError:
        # file utama terkunci (mis. sedang dibuka di Excel) -> nama alternatif
        xlsx = config.OUTPUT_DIR / (
            f"astronacci_calendar_{today.isoformat()}"
            f"_{datetime.now():%H%M%S}.xlsx"
        )
        report.write_excel(all_matches, all_quality, xlsx, datetime.now(), horizon_end)
        print(f"CATATAN: file kalender utama terkunci, ditulis ke: {xlsx}")

    tercakup = [q for q in all_quality if q.ok]
    belum = [q for q in all_quality if not q.ok]
    dengan_match = sum(1 for r in ringkasan if r.get("match"))
    print("\n=== RINGKASAN ===")
    print(f"Total emiten        : {len(tickers)}")
    print(f"Tercakup (data OK)  : {len(tercakup)}")
    print(f"Belum tercakup      : {len(belum)}")
    print(f"Emiten dgn >=1 match: {dengan_match}")
    print(f"Total match         : {len(all_matches)}")
    print(f"Chart PNG           : {_CHART_DIR}  ({len(tickers)} file)")
    print(f"Kalender Excel      : {xlsx}")
    print(f"Ringkasan JSON      : {summary_path}")
    if belum:
        print(f"\nBelum tercakup ({len(belum)}):")
        for q in belum:
            print(f"  - {q.ticker}: {q.reason}")
    return 0


def _empty():
    import pandas as pd
    return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])


if __name__ == "__main__":
    raise SystemExit(main())
