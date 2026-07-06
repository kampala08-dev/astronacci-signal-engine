"""Pencocokan event astrologi vs proyeksi Fibonacci (PRD 5.4).

Setiap pasangan (AstroEvent, FibProjection) yang selisih tanggalnya berada
dalam toleransi config.MATCH_TOLERANCE_DAYS menjadi satu baris Match.
Tanggal event astrologi dipakai sebagai acuan baris kalender (match_date),
dan label confidence diambil persis dari Lampiran A.8 disertasi.

Modul ini murni logika — tanpa network, tanpa I/O.
"""

from datetime import date

from astronacci import config
from astronacci.models import AstroEvent, FibProjection, Match

__all__ = ["match_events", "signal_tier", "TIER_BY_CATEGORY"]

# Tier confidence dua tingkat, mengikuti kekuatan kategori di disertasi
# (Lampiran A.8): moon phase 64% reversal JCI > planet aspect 53%.
TIER_BY_CATEGORY: dict[str, str] = {
    "moon_phase": "Tinggi",
    "aspect": "Sedang",
}

# Label confidence lengkap per kategori (dipakai di kolom Excel).
_CONFIDENCE_BY_CATEGORY: dict[str, str] = {
    "moon_phase": "Tinggi - Astronacci moon phase (64% reversal JCI, p=0.0267)",
    "aspect": "Sedang - Astronacci planet aspect (53% reversal JCI, p=0.0146)",
}


def signal_tier(category: str) -> str:
    """Tier ringkas ('Tinggi'/'Sedang') dari kategori event astrologi."""
    return TIER_BY_CATEGORY.get(category, "Sedang")


def _melibatkan_planet_cepat(astro: AstroEvent) -> bool:
    """True bila minimal satu benda pada event termasuk planet cepat.

    Kriteria tampilan PRD section 6: yang dianggap "noise planet lambat"
    hanyalah aspect antar planet lambat MURNI (mis. Jupiter-Saturn); event
    campuran seperti Moon-Jupiter trine tetap dianggap cepat (contoh PRD
    section 8 sendiri memakai "Moon-Jupiter trine").
    """
    return any(b in config.FAST_BODIES for b in astro.bodies)




def match_events(
    ticker: str,
    astro_events: list[AstroEvent],
    fib_projections: list[FibProjection],
    today: date | None = None,
) -> list[Match]:
    """Pasangkan event astrologi dengan proyeksi Fibonacci dalam toleransi.

    Args:
        ticker: kode emiten (atau "IHSG") pemilik proyeksi Fibonacci.
        astro_events: daftar event astrologi kandidat.
        fib_projections: daftar proyeksi Fibonacci kandidat.
        today: tanggal hari ini (opsional); bila diisi, baris dengan event
            astrologi yang sudah lewat diberi keterangan di kolom Catatan.

    Returns:
        Daftar Match terurut (match_date, fib.ratio). Satu baris per
        pasangan (astro, fib) dengan |astro.date - fib.date| <=
        config.MATCH_TOLERANCE_DAYS.
    """
    # Kumpulkan semua pasangan yang lolos toleransi.
    # fib diidentifikasi lewat indeksnya di fib_projections supaya
    # "objek fib sama" benar-benar berarti identitas objek, bukan sekadar
    # kesamaan nilai antar dua proyeksi berbeda.
    pairs: list[tuple[AstroEvent, int, FibProjection, int]] = []
    for astro in astro_events:
        for fib_idx, fib in enumerate(fib_projections):
            # positif = event astrologi jatuh SETELAH tanggal fibonacci,
            # searah bacaan header kolom "Jarak hari (astrology vs fibonacci)"
            day_gap = (astro.date - fib.date).days
            if abs(day_gap) <= config.MATCH_TOLERANCE_DAYS:
                pairs.append((astro, fib_idx, fib, day_gap))

    # Kombinasi kategori (PRD 5.4): tandai fib yang window-nya juga memuat
    # match moon phase — kategori terkuat di disertasi (64% vs 53%). Hitungan
    # "jumlah event apa pun di window" tidak dipakai karena aspek Moon terjadi
    # ~3x sehari sehingga catatan semacam itu menyala di hampir semua baris.
    fib_dengan_moon_phase: set[int] = {
        fib_idx
        for astro, fib_idx, _fib, _gap in pairs
        if astro.category == "moon_phase"
    }

    matches: list[Match] = []
    for astro, fib_idx, fib, day_gap in pairs:
        notes_parts: list[str] = []
        if day_gap == 0:
            notes_parts.append("Match exact di tanggal sama")
        if not _melibatkan_planet_cepat(astro):
            notes_parts.append("Planet lambat (jarang terjadi, sinyal langka)")

        # baris aspect yang window fib-nya juga memuat match moon phase:
        # kombinasi dua kategori signifikan disertasi pada window yang sama
        if astro.category == "aspect" and fib_idx in fib_dengan_moon_phase:
            notes_parts.append(
                "Moon phase juga match di window sama (kategori terkuat, 64%)"
            )

        if today is not None and astro.date < today:
            notes_parts.append(
                "Event astro sudah lewat; proyeksi Fibonacci jatuh "
                f"{fib.date.isoformat()}"
            )

        matches.append(
            Match(
                ticker=ticker,
                match_date=astro.date,
                astro=astro,
                fib=fib,
                day_gap=day_gap,
                confidence=_CONFIDENCE_BY_CATEGORY.get(astro.category, ""),
                notes="; ".join(notes_parts),
            )
        )

    matches.sort(key=lambda m: (m.match_date, m.fib.ratio))
    return matches
