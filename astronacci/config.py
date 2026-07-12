"""Konstanta konfigurasi engine — semua keputusan PRD section 5 dan 6 ada di sini."""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"          # cache ephemeris + harga
OUTPUT_DIR = PROJECT_DIR / "output"      # file Excel hasil generate
WATCHLIST_FILE = PROJECT_DIR / "watchlist.txt"

# --- Modul harga & swing point (PRD 5.1) ---
PRICE_PERIOD = "2y"            # riwayat harga yang ditarik dari yfinance
INDEX_TICKER = "^JKSE"         # IHSG
GOLD_TICKER = "GC=F"           # proxy XAUUSD: gold futures COMEX — disertasi
                               # juga memakai harga gold futures, dan XAUUSD=X
                               # sudah tidak tersedia di yfinance (dicek
                               # 2026-07-12); spot vs futures berkorelasi
                               # sangat tinggi (Uludag & Lkhamazhapov 2016,
                               # dikutip disertasi)
ZIGZAG_DEVIATION_PCT = 5.0     # reversal minimal (%) — dipakai bila deviasi FIXED

# Deviasi zigzag ADAPTIF per emiten (default CLI): clamp(K x median daily
# range %, MIN, MAX). Kalibrasi 2026-07-06: IHSG/big bank ~5%, saham volatil
# (SSIA) ~10-11%, penny/hiper-volatil (ELTY, COIN) kena clamp 12%.
ZIGZAG_ADAPTIVE_K = 2.5
ZIGZAG_DEVIATION_MIN = 5.0
ZIGZAG_DEVIATION_MAX = 12.0

# --- Modul astrology calendar (PRD 5.2) ---
# Benda untuk deteksi ASPEK: 9 planet geosentris TANPA Moon, mengikuti
# hitungan disertasi hal. 298 "180 possible planetary aspects" =
# C(9,2) pasangan x 5 sudut = 36 x 5. Moon dicakup kategori moon phase
# tersendiri (dengan Moon ikut, aspek Sun-Moon menduplikasi fase bulan dan
# aspek Moon ~3x/hari membanjiri kalender).
ASPECT_BODIES = [
    "sun", "mercury", "venus", "mars",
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

# Cluster Fibonacci multi-swing — operasionalisasi kriteria disertasi
# hal. 302 (faktor Fibonacci = 1 hanya bila >= 3 proyeksi time jatuh pada
# tanggal sama). Proyeksi dihitung dari SEMUA pasangan pivot di antara N
# pivot terakhir, lalu tanggal berdekatan digabung jadi satu cluster.
# Ambang "sinyal penuh" dihitung dari jumlah pasangan swing INDEPENDEN
# (bukan hitungan proyeksi mentah): rasio bertetangga satu pasangan
# (0.886/1.0/1.13) selalu jatuh berdempetan untuk span <= 11 hari sehingga
# proyeksi mentah trivially >= 3 dari satu pengukuran saja; >= 3 pasangan
# independen otomatis menjamin >= 3 proyeksi DAN membawa informasi
# konfluensi nyata. Window +-1 hari adalah PILIHAN ENGINE (disertasi
# menyebut "tanggal sama" tanpa mendefinisikan penggabungan window).
FIB_PIVOT_LOOKBACK = 6         # N pivot terakhir untuk pasangan proyeksi
CLUSTER_WINDOW_DAYS = 1        # anggota cluster: plus minus 1 hari dari pusat
CLUSTER_MIN_PAIRS = 3          # ambang sinyal penuh: pasangan swing independen

# --- Modul matcher (PRD 5.4) ---
MATCH_TOLERANCE_DAYS = 1       # plus minus 1 hari — disertasi hal. 302:
                               # "a maximum of one day before or after"

# Profil pasar: kategori event astrologi yang SIGNIFIKAN per objek riset
# disertasi (uji chi-square Astronacci), berikut tier + label confidence.
# - JCI (Table 7/9): moon phase 64% p=0.0267, planet aspect 53% p=0.0146;
#   moon declination TIDAK signifikan untuk JCI (p=0.4386) sehingga tidak
#   masuk profil IDX.
# - Gold (Table 8/10): moon phase 54% p=0.0336, moon declination 52%
#   p=0.0076, planet aspect 44% p=0.0022 — ketiganya signifikan.
# Tier mengikuti peringkat kategori disertasi per pasar: kategori bulan
# (moon phase / moon declination) selalu terkuat -> "Tinggi"; planet
# aspect di bawahnya -> "Sedang" (termasuk JCI aspect 53% yang meski > 50%
# tetap kategori terlemah kedua di profilnya).
MARKET_PROFILES: dict[str, dict[str, tuple[str, str]]] = {
    "IDX": {
        "moon_phase": (
            "Tinggi",
            "Tinggi - Astronacci moon phase (64% reversal JCI, p=0.0267)",
        ),
        "aspect": (
            "Sedang",
            "Sedang - Astronacci planet aspect (53% reversal JCI, p=0.0146)",
        ),
    },
    "GOLD": {
        "moon_phase": (
            "Tinggi",
            "Tinggi - Astronacci moon phase (54% reversal Gold, p=0.0336)",
        ),
        "moon_declination": (
            "Tinggi",
            "Tinggi - Astronacci moon declination (52% reversal Gold, p=0.0076)",
        ),
        "aspect": (
            "Sedang",
            "Sedang - Astronacci planet aspect (44% reversal Gold, p=0.0022)",
        ),
    },
}


def market_for(label: str) -> str:
    """Profil pasar untuk sebuah label ticker ("XAUUSD" -> GOLD, lainnya IDX)."""
    return "GOLD" if label.upper() == "XAUUSD" else "IDX"

# --- Modul delivery (PRD 5.5) ---
HORIZON_DAYS = 31              # kalender 1 bulan ke depan
