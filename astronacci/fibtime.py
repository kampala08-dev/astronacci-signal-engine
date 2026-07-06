"""Fibonacci time projection (PRD 5.3, Lampiran B.2).

Metode dua-titik-swing: ambil dua pivot terkonfirmasi terakhir (A lebih tua,
B paling baru), hitung rentang hari kalender T = B - A, lalu proyeksikan
tanggal-tanggal ke depan dari B sebesar ratio * T untuk tiap rasio Fibonacci
di config.FIB_RATIOS. Hanya proyeksi yang jatuh di dalam jendela
[today, horizon_end] yang dikembalikan.

Modul ini murni logika tanggal — tanpa network, tanpa I/O.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from astronacci import config
from astronacci.models import FibProjection, Pivot

__all__ = ["project"]


def project(
    pivots: list[Pivot],
    today: date,
    horizon_end: date,
) -> list[FibProjection]:
    """Proyeksikan tanggal-tanggal Fibonacci dari dua pivot terakhir.

    Args:
        pivots: daftar pivot terkonfirmasi, terurut kronologis
            (elemen terakhir adalah pivot paling baru).
        today: tanggal hari ini (WIB); proyeksi sebelum tanggal ini dibuang.
        horizon_end: batas akhir jendela proyeksi (inklusif).

    Returns:
        Daftar FibProjection terurut tanggal menaik. Kosong bila pivot
        kurang dari dua, rentang A-B tidak positif, atau tidak ada proyeksi
        yang jatuh di dalam jendela.
    """
    if len(pivots) < 2:
        return []

    pivot_b = pivots[-1]  # pivot paling baru
    # Pivot A = pivot terakhir yang tanggalnya LEBIH TUA dari B. Bar rentang
    # lebar bisa menghasilkan pivot H dan L pada tanggal yang sama (span 0,
    # proyeksi degenerate) — kasus itu dilewati, mundur ke pivot bertanggal
    # berbeda terdekat.
    pivot_a = next((p for p in reversed(pivots[:-1]) if p.date < pivot_b.date), None)
    if pivot_a is None:
        return []
    span_days = (pivot_b.date - pivot_a.date).days  # T, hari kalender

    projections: list[FibProjection] = []
    for ratio in config.FIB_RATIOS:
        # Pembulatan half-up via Decimal (konvensi chart pada umumnya):
        # round() Python memakai banker's rounding sehingga kasus tepat .5
        # bisa turun 1 hari, dan float 1.13*50 sudah bukan 56.5 persis.
        hari = int(
            (Decimal(str(ratio)) * span_days).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        proj_date = pivot_b.date + timedelta(days=hari)
        if today <= proj_date <= horizon_end:
            projections.append(
                FibProjection(
                    date=proj_date,
                    ratio=ratio,
                    pivot_a=pivot_a,
                    pivot_b=pivot_b,
                    span_days=span_days,
                )
            )

    projections.sort(key=lambda p: p.date)
    return projections
