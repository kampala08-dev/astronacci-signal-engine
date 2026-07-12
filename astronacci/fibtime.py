"""Fibonacci time projection (PRD 5.3, Lampiran B.2) + cluster multi-swing.

Dua tingkat:

1. ``project`` — metode dua-titik-swing asli: ambil dua pivot terkonfirmasi
   terakhir (A lebih tua, B paling baru), hitung rentang hari kalender
   T = B - A, lalu proyeksikan tanggal ke depan dari B sebesar ratio * T
   untuk tiap rasio di config.FIB_RATIOS.

2. ``project_multi`` + ``find_clusters`` — versi presisi yang
   mengoperasionalkan kriteria disertasi (hal. 302: faktor Fibonacci baru
   terpenuhi bila >= 3 proyeksi time jatuh pada tanggal yang sama).
   Proyeksi dihitung dari SEMUA pasangan pivot di antara
   config.FIB_PIVOT_LOOKBACK pivot terakhir (konfluensi multi-swing,
   prinsip yang sama dengan Fibonacci confluence: makin banyak pengukuran
   terpisah menumpuk, makin kuat level-nya), lalu tanggal yang berdekatan
   (± config.CLUSTER_WINDOW_DAYS hari) digabung menjadi FibCluster.
   Ambang "sinyal penuh" di matcher/report memakai n_pairs (pasangan swing
   independen), BUKAN hitungan proyeksi mentah — rasio bertetangga dari
   satu pasangan yang sama (0.886/1.0/1.13) selalu jatuh berdempetan untuk
   span pendek sehingga hitungan mentah tidak membawa informasi konfluensi.

Modul ini murni logika tanggal — tanpa network, tanpa I/O.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from astronacci import config
from astronacci.models import FibCluster, FibProjection, Pivot

__all__ = ["project", "project_multi", "find_clusters"]


def _project_pair(
    pivot_a: Pivot,
    pivot_b: Pivot,
    window_start: date,
    window_end: date,
) -> list[FibProjection]:
    """Proyeksikan semua rasio dari satu pasangan pivot (A lebih tua dari B).

    Hanya proyeksi yang jatuh di [window_start, window_end] dikembalikan.
    Pasangan dengan span tidak positif menghasilkan [].
    """
    span_days = (pivot_b.date - pivot_a.date).days
    if span_days <= 0:
        return []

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
        if window_start <= proj_date <= window_end:
            projections.append(
                FibProjection(
                    date=proj_date,
                    ratio=ratio,
                    pivot_a=pivot_a,
                    pivot_b=pivot_b,
                    span_days=span_days,
                )
            )
    return projections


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

    projections = _project_pair(pivot_a, pivot_b, today, horizon_end)
    projections.sort(key=lambda p: p.date)
    return projections


def project_multi(
    pivots: list[Pivot],
    today: date,
    horizon_end: date,
    lookback: int = config.FIB_PIVOT_LOOKBACK,
) -> list[FibProjection]:
    """Proyeksikan dari SEMUA pasangan pivot di antara `lookback` pivot terakhir.

    Tiap pasangan (A, B) dengan A.date < B.date diproyeksikan dari B —
    mencakup pasangan H-H, L-L, dan H-L (siklus swing standar). Jendela
    diperlebar ± config.CLUSTER_WINDOW_DAYS hari supaya cluster di tepi
    window tidak kehilangan anggota.

    Returns:
        Daftar FibProjection terurut (date, ratio, span_days). Kosong bila
        pivot kurang dari dua atau tidak ada proyeksi dalam jendela.
    """
    if len(pivots) < 2:
        return []

    buffer = timedelta(days=config.CLUSTER_WINDOW_DAYS)
    window_start = today - buffer
    window_end = horizon_end + buffer

    recent = pivots[-lookback:]
    projections: list[FibProjection] = []
    for i, pivot_a in enumerate(recent):
        for pivot_b in recent[i + 1:]:
            projections += _project_pair(pivot_a, pivot_b, window_start, window_end)

    projections.sort(key=lambda p: (p.date, p.ratio, p.span_days))
    return projections


def find_clusters(
    projections: list[FibProjection],
    window: int = config.CLUSTER_WINDOW_DAYS,
) -> list[FibCluster]:
    """Kelompokkan proyeksi menjadi cluster berdasarkan kepadatan tanggal.

    Algoritma greedy deterministik: pusat kandidat = tanggal proyeksi yang
    anggotanya (± window hari) paling banyak; seri jumlah anggota
    dimenangkan tanggal dengan proyeksi TEPAT di tanggal itu terbanyak
    (supaya pusat menjangkar di tanggal terpadat, bukan tergeser ke tepi
    awal window), sisa seri dimenangkan tanggal paling awal. Anggota
    terpakai dikeluarkan, lalu proses diulang sampai habis, jadi tiap
    proyeksi jatuh ke TEPAT satu cluster (proyeksi menyendiri menjadi
    cluster strength 1).

    Returns:
        Daftar FibCluster terurut tanggal pusat menaik.
    """
    sisa = sorted(projections, key=lambda p: (p.date, p.ratio, p.span_days))
    clusters: list[FibCluster] = []
    while sisa:
        best_center: date | None = None
        best_members: list[FibProjection] = []
        best_exact = -1
        for center in sorted({p.date for p in sisa}):
            members = [p for p in sisa if abs((p.date - center).days) <= window]
            exact = sum(1 for p in members if p.date == center)
            if len(members) > len(best_members) or (
                len(members) == len(best_members) and exact > best_exact
            ):
                best_center, best_members, best_exact = center, members, exact
        clusters.append(
            FibCluster(date=best_center, projections=tuple(best_members))
        )
        terpakai = {id(p) for p in best_members}
        sisa = [p for p in sisa if id(p) not in terpakai]

    clusters.sort(key=lambda c: c.date)
    return clusters
