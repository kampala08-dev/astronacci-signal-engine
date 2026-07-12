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
    category: str              # "moon_phase", "moon_declination", atau "aspect"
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
class FibCluster:
    """Kumpulan proyeksi Fibonacci yang jatuh berdekatan (time cluster).

    Operasionalisasi kriteria disertasi hal. 302 (faktor Fibonacci = 1
    hanya bila >= 3 proyeksi jatuh pada tanggal yang sama): ambang "sinyal
    penuh" memakai n_pairs >= config.CLUSTER_MIN_PAIRS (pasangan swing
    independen, otomatis menjamin >= 3 proyeksi); cluster di bawah ambang
    tetap dicatat sebagai kandidat lemah.
    """
    date: date                          # pusat cluster (tanggal terpadat)
    projections: tuple[FibProjection, ...]

    @property
    def strength(self) -> int:
        """Jumlah proyeksi anggota cluster."""
        return len(self.projections)

    @property
    def n_pairs(self) -> int:
        """Jumlah pasangan swing (A, B) unik yang menyumbang proyeksi."""
        return len({(p.pivot_a, p.pivot_b) for p in self.projections})

    @property
    def representative(self) -> FibProjection:
        """Proyeksi wakil cluster: terdekat ke pusat, lalu rasio terkecil."""
        return min(
            self.projections,
            key=lambda p: (abs((p.date - self.date).days), p.ratio, p.span_days),
        )


@dataclass(frozen=True)
class Match:
    """Satu baris hasil matcher: event astrologi bertemu cluster Fibonacci."""
    ticker: str                # kode emiten atau "IHSG"
    match_date: date           # tanggal event astrologi (acuan baris kalender)
    astro: AstroEvent
    fib: FibProjection         # proyeksi wakil cluster (basis kolom rasio/swing)
    day_gap: int               # astro.date - tanggal cluster, hari (-1..+1);
                               # positif = event astrologi jatuh setelah fibonacci
    confidence: str            # label confidence dari Lampiran A.5-A.9
    notes: str = ""
    cluster: FibCluster | None = None  # cluster penuh (None = proyeksi tunggal
                                       # sintetis, mis. pada test lama)
    tier: str = ""             # "Tinggi"/"Sedang"/"Rendah" sesuai profil
                               # pasar; "" = pakai fallback signal_tier IDX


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
