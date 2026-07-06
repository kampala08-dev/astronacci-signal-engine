"""Struktur data bersama antar-modul. Semua tanggal memakai datetime.date
(tanggal kalender WIB, tanpa timezone) supaya tidak ada ambiguitas tz."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Pivot:
    """Satu titik swing hasil zigzag."""
    date: date
    price: float
    kind: str                  # "H" (swing high) atau "L" (swing low)


@dataclass(frozen=True)
class AstroEvent:
    """Satu kejadian astrologi pada tanggal tertentu (WIB)."""
    date: date
    category: str              # "moon_phase" atau "aspect"
    name: str                  # misal "Full moon", "Moon-Jupiter trine"
    orb: float | None          # selisih derajat dari exact (None untuk moon phase)
    bodies: tuple[str, ...]    # planet yang terlibat, lowercase
    is_fast: bool              # True kalau semua bodies termasuk planet cepat


@dataclass(frozen=True)
class FibProjection:
    """Satu tanggal proyeksi Fibonacci time projection dari pasangan pivot A-B."""
    date: date                 # tanggal proyeksi = B.date + ratio * span_days
    ratio: float
    pivot_a: Pivot
    pivot_b: Pivot
    span_days: int             # jarak hari kalender A ke B


@dataclass(frozen=True)
class Match:
    """Satu baris hasil matcher: event astrologi bertemu proyeksi Fibonacci."""
    ticker: str                # kode emiten atau "IHSG"
    match_date: date           # tanggal event astrologi (acuan baris kalender)
    astro: AstroEvent
    fib: FibProjection
    day_gap: int               # astro.date - fib.date, hari (-2..+2); positif =
                               # event astrologi jatuh setelah tanggal fibonacci
    confidence: str            # label confidence dari Lampiran A.5-A.9
    notes: str = ""


@dataclass
class TickerQuality:
    """Hasil cek kualitas data satu ticker — dasar keputusan tercakup/tidak."""
    ticker: str
    found: bool
    rows: int = 0
    gap_days: int = 0
    latest_date: date | None = None
    ok: bool = False           # layak dipakai untuk proyeksi
    reason: str = ""           # alasan kalau tidak layak
