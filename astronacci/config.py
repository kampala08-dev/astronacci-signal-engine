"""Konstanta konfigurasi engine — semua keputusan PRD section 5 dan 6 ada di sini."""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"          # cache ephemeris + harga
OUTPUT_DIR = PROJECT_DIR / "output"      # file Excel hasil generate
WATCHLIST_FILE = PROJECT_DIR / "watchlist.txt"

# --- Modul harga & swing point (PRD 5.1) ---
PRICE_PERIOD = "2y"            # riwayat harga yang ditarik dari yfinance
INDEX_TICKER = "^JKSE"         # IHSG
ZIGZAG_DEVIATION_PCT = 5.0     # reversal minimal (%) — dipakai bila deviasi FIXED

# Deviasi zigzag ADAPTIF per emiten (default CLI): clamp(K x median daily
# range %, MIN, MAX). Kalibrasi 2026-07-06: IHSG/big bank ~5%, saham volatil
# (SSIA) ~10-11%, penny/hiper-volatil (ELTY, COIN) kena clamp 12%.
ZIGZAG_ADAPTIVE_K = 2.5
ZIGZAG_DEVIATION_MIN = 5.0
ZIGZAG_DEVIATION_MAX = 12.0

# --- Modul astrology calendar (PRD 5.2) ---
BODIES = [
    "sun", "moon", "mercury", "venus", "mars",
    "jupiter", "saturn", "uranus", "neptune", "pluto",
]
FAST_BODIES = {"sun", "moon", "mercury", "venus", "mars"}
ASPECTS = {   # sudut exact (derajat) -> nama
    0: "conjunction",
    60: "sextile",
    90: "square",
    120: "trine",
    180: "opposition",
}
ORB_DEG = 1.0                  # orb plus minus 1 derajat (PILIHAN ENGINE:
                               # disertasi tidak menetapkan orb, hanya sudut exact)
TIMEZONE = "Asia/Jakarta"      # tanggal event dikonversi ke tanggal WIB
EPHEMERIS_FILE = "de421.bsp"   # JPL DE421, cakupan 1899-2053

# --- Modul Fibonacci time projection (PRD 5.3) ---
FIB_RATIOS = [0.618, 0.886, 1.0, 1.13, 1.618, 2.618]

# --- Modul matcher (PRD 5.4) ---
MATCH_TOLERANCE_DAYS = 2       # plus minus 2 hari

# --- Modul delivery (PRD 5.5) ---
HORIZON_DAYS = 31              # kalender 1 bulan ke depan
