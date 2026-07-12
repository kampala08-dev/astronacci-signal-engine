"""Sumber data harga dari Yahoo Finance (yfinance).

Modul ini bertanggung jawab atas tiga hal:
1. Membaca watchlist emiten dari file teks (``load_watchlist``).
2. Mengunduh riwayat harga harian lewat yfinance dan menormalkannya
   (``fetch_history``).
3. Menilai kualitas data tiap ticker (``assess_quality``) — sesuai PRD 7,
   emiten dengan data cacat TIDAK boleh dipaksakan masuk proyeksi.

Semua tanggal yang keluar dari modul ini memakai ``datetime.date``
(kalender WIB, tanpa timezone).
"""

from datetime import datetime
from pathlib import Path

import pandas as pd
import yfinance as yf

from astronacci import config
from astronacci.models import TickerQuality

#: Kolom harga yang dipertahankan setelah normalisasi.
_PRICE_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]

#: Ambang kualitas data (PRD 7).
_MIN_ROWS = 30            # minimal jumlah baris data harian
_MAX_STALE_BDAYS = 7      # maksimal umur data terakhir (hari KERJA, tahan libur panjang)
_MAX_GAP_FRACTION = 0.15  # maksimal proporsi hari kerja yang bolong
_MAX_CONTIGUOUS_GAP = 10  # maksimal bolong beruntun (hari kerja); lebih dari ini
                          # dicurigai suspensi — cluster libur terpanjang IDX
                          # (cuti bersama Lebaran) hanya ~5-8 hari kerja


def load_watchlist(path: Path | str = config.WATCHLIST_FILE) -> list[tuple[str, str]]:
    """Baca file watchlist dan kembalikan list pasangan (label, simbol Yahoo).

    Aturan parsing:
    - Baris kosong dan baris komentar (diawali ``#``) dilewati; komentar di
      ujung baris (``BBCA  # bank``) juga dibuang.
    - Setiap kode di-upper-case.
    - Kode biasa (mis. ``BBCA``) diberi akhiran bursa Jakarta ->
      ``("BBCA", "BBCA.JK")``.
    - Kode berawalan ``^`` (indeks) atau sudah berakhiran ``.JK`` dipakai
      apa adanya sebagai label maupun simbol.
    - Duplikat dibuang (kemunculan pertama dipertahankan); entri IHSG
      (``IHSG`` atau ``^JKSE``) dan XAUUSD (``XAUUSD`` atau ``GC=F``)
      dilewati karena keduanya TIDAK ditambahkan di sini — CLI yang
      menambahkan ``("IHSG", config.INDEX_TICKER)`` dan
      ``("XAUUSD", config.GOLD_TICKER)``.
    """
    entries: list[tuple[str, str]] = []
    seen_symbols: set[str] = set()
    text = Path(path).read_text(encoding="utf-8")
    for raw_line in text.splitlines():
        # buang komentar di ujung baris lalu rapikan spasi
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        code = line.upper()
        if code in ("IHSG", config.INDEX_TICKER, "XAUUSD", config.GOLD_TICKER):
            continue  # IHSG & XAUUSD selalu ditambahkan CLI, hindari dobel
        if code.startswith("^") or code.endswith(".JK"):
            symbol = code
        else:
            symbol = f"{code}.JK"
        if symbol in seen_symbols:
            continue  # dedup berdasarkan simbol hasil resolusi
        seen_symbols.add(symbol)
        entries.append((code, symbol))
    return entries


def fetch_history(symbol: str) -> pd.DataFrame:
    """Unduh riwayat harga harian ``symbol`` dari Yahoo Finance.

    Periode mengikuti ``config.PRICE_PERIOD`` (2 tahun) dengan
    ``auto_adjust=False``. Hasil dinormalisasi:
    - index dijadikan tz-naive (``tz_localize(None)``) dan di-normalize ke
      tengah malam;
    - kolom dibatasi ke Open/High/Low/Close/Volume;
    - baris dengan Close NaN dibuang.

    Ticker yang tidak ada (atau gagal diunduh) menghasilkan DataFrame kosong.
    """
    try:
        df = yf.Ticker(symbol).history(period=config.PRICE_PERIOD, auto_adjust=False)
    except Exception:
        # yfinance kadang melempar exception untuk simbol tak dikenal /
        # gangguan jaringan; perlakukan sebagai "ticker tak ada".
        return pd.DataFrame(columns=_PRICE_COLUMNS)

    if df is None or df.empty:
        return pd.DataFrame(columns=_PRICE_COLUMNS)

    df = df.copy()
    if isinstance(df.index, pd.DatetimeIndex):
        if df.index.tz is not None:
            df.index = df.index.tz_localize(None)
        df.index = df.index.normalize()

    # reindex kolom menjamin bentuk konsisten walau ada kolom yang hilang;
    # High/Low ikut diwajibkan valid karena zigzag membutuhkannya
    df = df.reindex(columns=_PRICE_COLUMNS)
    df = df.dropna(subset=["High", "Low", "Close"])
    return df


def assess_quality(ticker_label: str, df: pd.DataFrame) -> TickerQuality:
    """Nilai kualitas data harga satu ticker.

    Kriteria layak (``ok``):
    - data ditemukan (tidak kosong);
    - jumlah baris >= 30 (bukan IPO yang terlalu baru);
    - data terakhir berumur <= 7 hari KERJA dari sekarang (tidak basi;
      dihitung hari kerja supaya libur panjang seperti Lebaran tidak
      menolak seluruh watchlist);
    - jumlah hari kerja (Sen-Jum) yang bolong <= 15% dari rentang hari kerja
      antara tanggal pertama dan terakhir data;
    - tidak ada bolong BERUNTUN > 10 hari kerja di tengah data (indikasi
      suspensi — libur bursa nasional tidak pernah sepanjang itu, sehingga
      pivot yang mengangkangi gap suspensi tidak dipakai untuk proyeksi).

    ``reason`` diisi penjelasan bahasa Indonesia kalau tidak layak.
    """
    found = not df.empty
    if not found:
        return TickerQuality(ticker=ticker_label, found=False, reason="data kosong")

    rows = len(df)
    first_date = pd.Timestamp(df.index[0]).date()
    latest_date = pd.Timestamp(df.index[-1]).date()

    # jumlah hari kerja Senin-Jumat dalam rentang data (inklusif)
    bdays = len(pd.bdate_range(first_date, latest_date))
    gap_days = max(bdays - rows, 0)

    # bolong beruntun terpanjang antar baris (hari kerja di antaranya)
    index_dates = pd.DatetimeIndex(df.index)
    if rows >= 2:
        gaps_beruntun = [
            max(len(pd.bdate_range(a, b)) - 2, 0)
            for a, b in zip(index_dates[:-1], index_dates[1:])
        ]
        max_contiguous_gap = max(gaps_beruntun)
    else:
        max_contiguous_gap = 0

    # umur data terakhir dalam hari kerja (tahan libur panjang)
    stale_bdays = max(len(pd.bdate_range(latest_date, datetime.now().date())) - 1, 0)

    reasons: list[str] = []
    if rows < _MIN_ROWS:
        reasons.append(f"baris {rows} < {_MIN_ROWS} (IPO terlalu baru)")
    if stale_bdays > _MAX_STALE_BDAYS:
        reasons.append(f"data basi (terakhir {stale_bdays} hari kerja lalu)")
    if gap_days > _MAX_GAP_FRACTION * bdays:
        reasons.append(
            f"bolong {gap_days} hari kerja (>{_MAX_GAP_FRACTION:.0%} dari rentang)"
        )
    if max_contiguous_gap > _MAX_CONTIGUOUS_GAP:
        reasons.append(
            f"data terhenti beruntun {max_contiguous_gap} hari kerja "
            "(kemungkinan suspensi)"
        )

    ok = not reasons
    return TickerQuality(
        ticker=ticker_label,
        found=True,
        rows=rows,
        gap_days=gap_days,
        latest_date=latest_date,
        ok=ok,
        reason="; ".join(reasons),
    )
