"""CLI entry point Astronacci Signal Engine (PRD 5.5).

Menjalankan seluruh pipeline: kalender astrologi -> data harga -> zigzag ->
Fibonacci time projection -> matcher -> laporan Excel dua sheet.

Catatan soal filter planet: SEMUA match dimasukkan ke kalender, termasuk
aspect antar planet lambat murni — sesuai PRD section 6 ("tetap dicatat kalau
kebetulan terjadi, tidak dibuang"). Tidak ada flag --all-planets; match planet
lambat cukup ditandai lewat kolom Catatan yang diisi oleh matcher.

Pemakaian:
    python generate_calendar.py [--watchlist PATH] [--output PATH]
                                [--horizon HARI] [--deviation PCT]
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

from astronacci import config


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Definisikan dan parse argumen CLI (default diambil dari config)."""
    parser = argparse.ArgumentParser(
        prog="generate_calendar",
        description=(
            "Generate kalender kemungkinan tanggal reversal (moon phase + "
            "planet aspect dikonfirmasi Fibonacci time projection) untuk "
            "watchlist emiten IDX + IHSG, output file Excel."
        ),
    )
    parser.add_argument(
        "--watchlist",
        type=Path,
        default=config.WATCHLIST_FILE,
        help=f"path file watchlist (default: {config.WATCHLIST_FILE})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=(
            "path file Excel output (default: "
            "output/astronacci_calendar_<tanggal-hari-ini>.xlsx)"
        ),
    )
    parser.add_argument(
        "--horizon",
        type=int,
        default=config.HORIZON_DAYS,
        help=f"panjang window kalender ke depan, hari (default: {config.HORIZON_DAYS})",
    )
    parser.add_argument(
        "--deviation",
        type=float,
        default=None,
        help="deviasi minimum zigzag, persen (default: ADAPTIF per emiten "
             "dari volatilitas harian, clamp 5-12%%)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Alur utama: astro -> per ticker (data, zigzag, fibtime, matcher) -> report."""
    args = parse_args(argv)

    today = date.today()
    horizon_end = today + timedelta(days=args.horizon)
    output_path: Path = (
        args.output
        if args.output is not None
        else config.OUTPUT_DIR / f"astronacci_calendar_{today.isoformat()}.xlsx"
    )

    # Import modul pipeline DI SINI supaya `--help` tetap jalan walau modul
    # lain belum tersedia (astro sendiri lazy-load ephemeris, aman diimport).
    from astronacci import astro, data, fibtime, matcher, report, zigzag
    from astronacci.models import Match, TickerQuality

    print(f"Window kalender : {today.isoformat()} s/d {horizon_end.isoformat()}")
    dev_label = (f"{args.deviation}% (fixed)" if args.deviation is not None
                 else "adaptif per emiten (clamp 5-12%)")
    print(f"Deviasi zigzag  : {dev_label}")
    print(f"Watchlist       : {args.watchlist}")

    # Kalender astrologi dengan buffer sebesar toleransi matcher (+-1 hari),
    # supaya event di tepi window tetap bisa match proyeksi di dalam window.
    buffer = timedelta(days=config.MATCH_TOLERANCE_DAYS)
    print("Membangun kalender astrologi ...")
    astro_events = astro.build_calendar(today - buffer, horizon_end + buffer)
    print(f"  {len(astro_events)} event astrologi pada window (termasuk buffer).")

    # IHSG + XAUUSD selalu di depan (dua objek riset disertasi: JCI & Gold),
    # lalu isi watchlist: list pasangan (label, ticker yfinance).
    tickers: list[tuple[str, str]] = [
        ("IHSG", config.INDEX_TICKER),
        ("XAUUSD", config.GOLD_TICKER),
    ]
    try:
        tickers += data.load_watchlist(args.watchlist)
    except FileNotFoundError:
        print(f"ERROR: file watchlist tidak ditemukan: {args.watchlist}")
        print("Buat file berisi satu kode emiten per baris (mis. BBCA), atau "
              "tunjuk file lain lewat --watchlist.")
        return 1

    all_matches: list[Match] = []
    all_quality: list[TickerQuality] = []

    for label, yf_ticker in tickers:
        # Satu ticker error tidak boleh mematikan seluruh run.
        try:
            df = data.fetch_history(yf_ticker)
            q = data.assess_quality(label, df)
            all_quality.append(q)
            if not q.ok:
                print(f"[{label}] BELUM tercakup: {q.reason}")
                continue

            deviation = (args.deviation if args.deviation is not None
                         else zigzag.adaptive_deviation(df))
            pivots = zigzag.find_pivots(df, deviation)
            projections = fibtime.project_multi(pivots, today, horizon_end)
            clusters = fibtime.find_clusters(projections)
            kuat = sum(
                1 for c in clusters
                if c.n_pairs >= config.CLUSTER_MIN_PAIRS
            )
            matches = matcher.match_events(
                label, astro_events, clusters, today,
                market=config.market_for(label),
            )
            all_matches.extend(matches)
            print(
                f"[{label}] pivot={len(pivots)} proyeksi={len(projections)} "
                f"cluster={len(clusters)} (kuat={kuat}) match={len(matches)}"
            )
        except Exception as exc:  # noqa: BLE001 - dicatat sebagai belum tercakup
            all_quality.append(
                TickerQuality(ticker=label, found=False, ok=False, reason=str(exc))
            )
            print(f"[{label}] ERROR: {exc}")

    config.OUTPUT_DIR.mkdir(exist_ok=True)
    try:
        report.write_excel(
            all_matches, all_quality, output_path, datetime.now(), horizon_end
        )
    except PermissionError:
        print(f"ERROR: tidak bisa menulis {output_path} - file kemungkinan "
              "sedang terbuka di Excel. Tutup dulu lalu jalankan ulang.")
        return 1

    belum = [q for q in all_quality if not q.ok]
    print()
    print("=== RINGKASAN ===")
    print(f"Total match : {len(all_matches)}")
    print(f"File output : {output_path}")
    if belum:
        print(f"Emiten belum tercakup ({len(belum)}):")
        for q in belum:
            print(f"  - {q.ticker}: {q.reason}")
    else:
        print("Semua emiten tercakup.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
