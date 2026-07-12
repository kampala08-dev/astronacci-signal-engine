"""Pencocokan event astrologi vs cluster Fibonacci (PRD 5.4).

Setiap pasangan (AstroEvent, FibCluster) yang selisih tanggalnya berada
dalam toleransi config.MATCH_TOLERANCE_DAYS (±1 hari, disertasi hal. 302:
"a maximum of one day before or after") menjadi satu baris Match. Tanggal
event astrologi dipakai sebagai acuan baris kalender (match_date).

Kategori event yang dicocokkan mengikuti profil pasar
(config.MARKET_PROFILES): IDX memakai moon phase + planet aspect,
GOLD/XAUUSD juga moon declination — masing-masing hanya kategori yang
SIGNIFIKAN pada objek riset disertasi, dengan label confidence per pasar.

Label confidence penuh hanya untuk kombinasi event astrologi + cluster
Fibonacci dengan >= config.CLUSTER_MIN_PAIRS pasangan swing INDEPENDEN
(operasionalisasi kriteria >= 3 proyeksi hal. 302 — pasangan independen
otomatis menjamin >= 3 proyeksi, sementara hitungan proyeksi mentah bisa
dipenuhi trivial oleh rasio bertetangga satu pasangan). Cluster di bawah
ambang tetap dicocokkan tapi diberi tier "Rendah" — dicatat, tidak
dibuang (filosofi PRD section 6).

Modul ini murni logika — tanpa network, tanpa I/O.
"""

import re
from datetime import date

from astronacci import config
from astronacci.models import AstroEvent, FibCluster, Match

__all__ = ["match_events", "signal_tier"]


def signal_tier(category: str, independent: int | None = None,
                market: str = "IDX") -> str:
    """Tier ringkas dari kategori event + kekuatan cluster Fibonacci.

    Args:
        category: kategori event astrologi.
        independent: jumlah pengukuran independen cluster (pasangan swing
            berbeda, FibCluster.n_pairs); None = tidak diketahui.
        market: profil pasar ("IDX"/"GOLD").

    'Rendah' bila `independent` diketahui dan di bawah ambang sinyal penuh
    (config.CLUSTER_MIN_PAIRS); selain itu 'Tinggi'/'Sedang' sesuai
    profil pasar.
    """
    if independent is not None and independent < config.CLUSTER_MIN_PAIRS:
        return "Rendah"
    profile = config.MARKET_PROFILES[market]
    tier_label = profile.get(category)
    return tier_label[0] if tier_label else "Sedang"


def _melibatkan_planet_cepat(astro: AstroEvent) -> bool:
    """True bila minimal satu benda pada event termasuk planet cepat.

    Kriteria tampilan PRD section 6: yang dianggap "noise planet lambat"
    hanyalah aspect antar planet lambat MURNI (mis. Jupiter-Saturn); event
    campuran seperti Sun-Neptune trine tetap dianggap cepat, begitu pula
    semua moon phase (bodies memuat sun+moon).
    """
    return any(b in config.FAST_BODIES for b in astro.bodies)


def _confidence(astro: AstroEvent, cluster: FibCluster,
                profile: dict[str, tuple[str, str]]) -> str:
    """Label confidence: penuh bila cluster memenuhi ambang sinyal penuh
    (pasangan swing independen, bukan hitungan proyeksi mentah)."""
    if cluster.n_pairs >= config.CLUSTER_MIN_PAIRS:
        tier_label = profile.get(astro.category)
        return tier_label[1] if tier_label else ""
    return (
        f"Rendah - cluster Fibonacci {cluster.strength} proyeksi dari "
        f"{cluster.n_pairs} pasangan swing, di bawah ambang sinyal penuh "
        f"(>= {config.CLUSTER_MIN_PAIRS} pasangan independen)"
    )


def match_events(
    ticker: str,
    astro_events: list[AstroEvent],
    fib_clusters: list[FibCluster],
    today: date | None = None,
    market: str = "IDX",
) -> list[Match]:
    """Pasangkan event astrologi dengan cluster Fibonacci dalam toleransi.

    Args:
        ticker: kode emiten (atau "IHSG"/"XAUUSD") pemilik cluster Fibonacci.
        astro_events: daftar event astrologi kandidat; kategori yang tidak
            signifikan untuk `market` (config.MARKET_PROFILES) diabaikan.
        fib_clusters: daftar cluster Fibonacci kandidat (hasil
            fibtime.find_clusters; cluster strength 1 = proyeksi tunggal).
        today: tanggal hari ini (opsional); bila diisi, baris dengan event
            astrologi yang sudah lewat diberi keterangan di kolom Catatan.
        market: profil pasar ("IDX" default, "GOLD" untuk XAUUSD).

    Returns:
        Daftar Match terurut (match_date, fib.ratio). Satu baris per
        pasangan (astro, cluster) dengan |astro.date - cluster.date| <=
        config.MATCH_TOLERANCE_DAYS.
    """
    profile = config.MARKET_PROFILES[market]
    relevan = [a for a in astro_events if a.category in profile]

    # Kumpulkan semua pasangan yang lolos toleransi. Cluster diidentifikasi
    # lewat indeksnya supaya "cluster sama" berarti identitas objek, bukan
    # sekadar kesamaan nilai antar dua cluster berbeda.
    pairs: list[tuple[AstroEvent, int, FibCluster, int]] = []
    for astro in relevan:
        for c_idx, cluster in enumerate(fib_clusters):
            # positif = event astrologi jatuh SETELAH tanggal fibonacci,
            # searah bacaan header kolom "Jarak hari (astrology vs fibonacci)"
            day_gap = (astro.date - cluster.date).days
            if abs(day_gap) <= config.MATCH_TOLERANCE_DAYS:
                pairs.append((astro, c_idx, cluster, day_gap))

    # Kombinasi kategori (PRD 5.4): tandai cluster yang window-nya juga memuat
    # match moon phase — kategori terkuat disertasi di kedua pasar (JCI 64%,
    # Gold 54%); persen di catatan diambil dari label profil pasar aktif.
    cluster_dengan_moon_phase: set[int] = {
        c_idx
        for astro, c_idx, _cluster, _gap in pairs
        if astro.category == "moon_phase"
    }
    pct_moon = re.search(r"(\d+%)", profile.get("moon_phase", ("", ""))[1])
    catatan_moon = (
        "Moon phase juga match di window sama (kategori terkuat"
        + (f", {pct_moon.group(1)}" if pct_moon else "") + ")"
    )

    matches: list[Match] = []
    for astro, c_idx, cluster, day_gap in pairs:
        notes_parts: list[str] = []
        if day_gap == 0:
            notes_parts.append("Match exact di tanggal sama")
        if not _melibatkan_planet_cepat(astro):
            notes_parts.append("Planet lambat (jarang terjadi, sinyal langka)")

        # baris aspect yang cluster-nya juga memuat match moon phase:
        # kombinasi dua kategori signifikan disertasi pada window yang sama
        if astro.category == "aspect" and c_idx in cluster_dengan_moon_phase:
            notes_parts.append(catatan_moon)

        if today is not None and astro.date < today:
            notes_parts.append(
                "Event astro sudah lewat; cluster Fibonacci jatuh "
                f"{cluster.date.isoformat()}"
            )

        matches.append(
            Match(
                ticker=ticker,
                match_date=astro.date,
                astro=astro,
                fib=cluster.representative,
                day_gap=day_gap,
                confidence=_confidence(astro, cluster, profile),
                notes="; ".join(notes_parts),
                cluster=cluster,
                tier=signal_tier(astro.category, cluster.n_pairs, market),
            )
        )

    matches.sort(key=lambda m: (m.match_date, m.fib.ratio))
    return matches
