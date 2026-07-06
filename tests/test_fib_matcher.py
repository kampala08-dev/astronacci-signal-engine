"""Smoke test fibtime.py dan matcher.py — assert biasa, jalankan dengan python."""

import sys
from datetime import date
from pathlib import Path

# Pastikan root proyek ada di sys.path apa pun cwd-nya.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astronacci import config
from astronacci.fibtime import project
from astronacci.matcher import match_events
from astronacci.models import AstroEvent, FibProjection, Pivot


def test_fibtime_dua_pivot() -> None:
    """Kasus manual PRD: A=2026-05-01(L,100), B=2026-06-01(H,120), T=31."""
    pivot_a = Pivot(date=date(2026, 5, 1), price=100.0, kind="L")
    pivot_b = Pivot(date=date(2026, 6, 1), price=120.0, kind="H")
    today = date(2026, 7, 6)
    horizon_end = date(2026, 8, 6)

    result = project([pivot_a, pivot_b], today, horizon_end)

    # Verifikasi manual: 0.618->2026-06-20, 1.0->2026-07-02 (lewat),
    # 1.13->2026-07-06, 1.618->2026-07-21, 2.618->2026-08-21 (di luar horizon).
    # Hanya 1.13 dan 1.618 yang lolos jendela [today, horizon_end].
    assert len(result) == 2, f"harus 2 proyeksi, dapat {len(result)}"

    assert result[0].ratio == 1.13
    assert result[0].date == date(2026, 7, 6)
    assert result[1].ratio == 1.618
    assert result[1].date == date(2026, 7, 21)

    for proj in result:
        assert proj.span_days == 31
        assert proj.pivot_a == pivot_a
        assert proj.pivot_b == pivot_b

    # Terurut tanggal menaik.
    assert result[0].date <= result[1].date
    print("OK test_fibtime_dua_pivot")


def test_fibtime_edge_cases() -> None:
    """Edge: pivot kurang dari 2, semua proyeksi lewat, span tidak positif."""
    pivot_a = Pivot(date=date(2026, 5, 1), price=100.0, kind="L")
    pivot_b = Pivot(date=date(2026, 6, 1), price=120.0, kind="H")

    # Pivot kurang dari 2 -> [].
    assert project([], date(2026, 7, 6), date(2026, 8, 6)) == []
    assert project([pivot_b], date(2026, 7, 6), date(2026, 8, 6)) == []

    # Semua proyeksi sudah lewat (today jauh setelah proyeksi terjauh
    # 2026-08-21) -> [].
    assert project([pivot_a, pivot_b], date(2027, 1, 1), date(2027, 2, 1)) == []

    # Span tidak positif (B tidak lebih baru dari A) -> [].
    assert project([pivot_b, pivot_a], date(2026, 7, 6), date(2026, 8, 6)) == []
    assert project([pivot_a, pivot_a], date(2026, 7, 6), date(2026, 8, 6)) == []

    # Dua pivot terakhir SETANGGAL (bar lebar): mundur ke pivot lebih tua
    # terdekat sebagai A, bukan menghasilkan [].
    piv_tua = Pivot(date=date(2026, 6, 1), price=100.0, kind="L")
    piv_h = Pivot(date=date(2026, 7, 3), price=55.0, kind="H")
    piv_l = Pivot(date=date(2026, 7, 3), price=52.0, kind="L")
    hasil = project([piv_tua, piv_h, piv_l], date(2026, 7, 6), date(2026, 9, 30))
    assert hasil, "same-date pair harus fallback ke pivot lebih tua"
    assert all(p.pivot_a is piv_tua and p.pivot_b is piv_l for p in hasil)
    assert all(p.span_days == 32 for p in hasil)  # 1 Jun -> 3 Jul
    print("OK test_fibtime_edge_cases")


def test_fibtime_pembulatan_half_up() -> None:
    """Regresi: kasus tepat .5 harus dibulatkan KE ATAS (half-up).

    T=50, ratio 1.13 -> 56.5 hari -> harus 57. round() float Python memberi
    56 (1.13*50 = 56.49999... akibat representasi float + banker's rounding).
    """
    from datetime import timedelta

    pivot_a = Pivot(date=date(2026, 1, 1), price=100.0, kind="L")
    pivot_b = Pivot(date=date(2026, 2, 20), price=120.0, kind="H")  # T=50
    hasil = project(
        [pivot_a, pivot_b], date(2026, 2, 20), date(2027, 1, 1)
    )
    per_ratio = {p.ratio: p.date for p in hasil}
    assert per_ratio[1.13] == pivot_b.date + timedelta(days=57), per_ratio[1.13]
    # rasio lain sebagai kontrol: 0.618*50 = 30.9 -> 31; 1.0*50 = 50
    assert per_ratio[0.618] == pivot_b.date + timedelta(days=31)
    assert per_ratio[1.0] == pivot_b.date + timedelta(days=50)
    print("OK test_fibtime_pembulatan_half_up")


def _fib(d: date, ratio: float) -> FibProjection:
    """Bikin FibProjection sintetis dengan pivot dummy."""
    return FibProjection(
        date=d,
        ratio=ratio,
        pivot_a=Pivot(date=date(2026, 5, 1), price=100.0, kind="L"),
        pivot_b=Pivot(date=date(2026, 6, 1), price=120.0, kind="H"),
        span_days=31,
    )


def test_matcher() -> None:
    """Uji toleransi gap, label confidence, notes lambat & konfluensi."""
    label_moon = "Tinggi - Astronacci moon phase (64% reversal JCI, p=0.0267)"
    label_aspect = "Sedang - Astronacci planet aspect (53% reversal JCI, p=0.0146)"

    # fib_a hanya dicocokkan event exact; fib_b hanya event planet lambat;
    # fib_c dicocokkan 2 event (konfluensi); fib_d event exact + lambat.
    fib_a = _fib(date(2026, 7, 10), 0.618)
    fib_b = _fib(date(2026, 7, 20), 1.0)
    fib_c = _fib(date(2026, 7, 25), 1.13)
    fib_d = _fib(date(2026, 8, 1), 1.618)
    fibs = [fib_a, fib_b, fib_c, fib_d]

    # Konvensi day_gap = astro.date - fib.date (positif = astro setelah fib).
    astro_exact = AstroEvent(
        date=date(2026, 7, 10), category="moon_phase", name="Full moon",
        orb=None, bodies=("moon",), is_fast=True,
    )  # gap 0 ke fib_a
    astro_slow = AstroEvent(
        date=date(2026, 7, 18), category="aspect", name="Jupiter-Saturn square",
        orb=0.5, bodies=("jupiter", "saturn"), is_fast=False,
    )  # gap -2 ke fib_b
    astro_c1 = AstroEvent(
        date=date(2026, 7, 27), category="aspect", name="Moon-Venus trine",
        orb=0.3, bodies=("moon", "venus"), is_fast=True,
    )  # gap +2 ke fib_c
    astro_c2 = AstroEvent(
        date=date(2026, 7, 24), category="moon_phase", name="New moon",
        orb=None, bodies=("moon",), is_fast=True,
    )  # gap -1 ke fib_c
    astro_d = AstroEvent(
        date=date(2026, 8, 1), category="aspect", name="Saturn-Pluto conjunction",
        orb=0.1, bodies=("saturn", "pluto"), is_fast=False,
    )  # gap 0 ke fib_d, planet lambat
    astro_gap_plus3 = AstroEvent(
        date=date(2026, 7, 7), category="aspect", name="Sun-Mars sextile",
        orb=0.9, bodies=("sun", "mars"), is_fast=True,
    )  # |gap| 3 ke fib_a -> tidak match
    astro_gap_minus3 = AstroEvent(
        date=date(2026, 7, 13), category="moon_phase", name="First quarter",
        orb=None, bodies=("moon",), is_fast=True,
    )  # |gap| 3 ke fib_a -> tidak match

    events = [
        astro_exact, astro_slow, astro_c1, astro_c2, astro_d,
        astro_gap_plus3, astro_gap_minus3,
    ]

    matches = match_events("BBCA.JK", events, fibs)

    # 5 pasangan valid: fib_a x1, fib_b x1, fib_c x2, fib_d x1.
    assert len(matches) == 5, f"harus 5 match, dapat {len(matches)}"

    # Terurut (match_date, fib.ratio); match_date = tanggal event astrologi.
    m_exact, m_slow, m_c2, m_c1, m_d = matches
    assert [m.match_date for m in matches] == [
        date(2026, 7, 10), date(2026, 7, 18), date(2026, 7, 24),
        date(2026, 7, 27), date(2026, 8, 1),
    ]

    # -- Match exact (gap 0, moon phase, cepat) --
    assert m_exact.astro is astro_exact and m_exact.fib is fib_a
    assert m_exact.day_gap == 0
    assert m_exact.match_date == astro_exact.date
    assert m_exact.ticker == "BBCA.JK"
    assert m_exact.confidence == label_moon
    assert m_exact.notes == "Match exact di tanggal sama"

    # -- |gap| 2 masuk (astro lebih awal dari fib), planet lambat --
    assert m_slow.astro is astro_slow and m_slow.fib is fib_b
    assert m_slow.day_gap == -2
    assert m_slow.confidence == label_aspect
    assert m_slow.notes == "Planet lambat (jarang terjadi, sinyal langka)"

    # -- Kombinasi kategori (PRD 5.4): baris ASPECT yang window fib-nya juga
    #    memuat match moon phase diberi catatan; baris moon phase-nya sendiri
    #    tidak (sudah kategori terkuat) --
    assert m_c2.astro is astro_c2 and m_c2.fib is fib_c
    assert m_c2.day_gap == -1
    assert m_c2.confidence == label_moon
    assert m_c2.notes == ""

    assert m_c1.astro is astro_c1 and m_c1.fib is fib_c
    assert m_c1.day_gap == 2  # astro 2 hari setelah fib
    assert m_c1.confidence == label_aspect
    assert m_c1.notes == (
        "Moon phase juga match di window sama (kategori terkuat, 64%)"
    )

    # -- Notes gabungan: exact + planet lambat, dipisah "; " --
    assert m_d.astro is astro_d and m_d.fib is fib_d
    assert m_d.day_gap == 0
    assert m_d.notes == (
        "Match exact di tanggal sama; "
        "Planet lambat (jarang terjadi, sinyal langka)"
    )

    # Gap +3 / -3 tidak boleh muncul di hasil.
    matched_astros = {m.astro for m in matches}
    assert astro_gap_plus3 not in matched_astros
    assert astro_gap_minus3 not in matched_astros

    # Toleransi memang +-2 sesuai config.
    assert config.MATCH_TOLERANCE_DAYS == 2

    # Tier ringkas: moon phase -> Tinggi, aspect -> Sedang.
    from astronacci.matcher import signal_tier
    assert signal_tier("moon_phase") == "Tinggi"
    assert signal_tier("aspect") == "Sedang"

    # Tanpa kandidat -> [].
    assert match_events("BBCA.JK", [], fibs) == []
    assert match_events("BBCA.JK", events, []) == []
    print("OK test_matcher")


def test_matcher_event_lampau() -> None:
    """Dengan parameter today, event astrologi yang sudah lewat diberi
    keterangan; event hari ini/masa depan tidak."""
    fib = _fib(date(2026, 7, 6), 1.0)
    astro_lewat = AstroEvent(
        date=date(2026, 7, 4), category="moon_phase", name="Full moon",
        orb=None, bodies=("moon",), is_fast=True,
    )
    astro_hari_ini = AstroEvent(
        date=date(2026, 7, 6), category="moon_phase", name="New moon",
        orb=None, bodies=("moon",), is_fast=True,
    )
    matches = match_events(
        "IHSG", [astro_lewat, astro_hari_ini], [fib], today=date(2026, 7, 6)
    )
    assert len(matches) == 2
    m_lewat = next(m for m in matches if m.astro is astro_lewat)
    m_kini = next(m for m in matches if m.astro is astro_hari_ini)
    assert "Event astro sudah lewat; proyeksi Fibonacci jatuh 2026-07-06" in m_lewat.notes
    assert "sudah lewat" not in m_kini.notes
    # tanpa parameter today, tidak ada keterangan lampau sama sekali
    tanpa_today = match_events("IHSG", [astro_lewat], [fib])
    assert "sudah lewat" not in tanpa_today[0].notes
    print("OK test_matcher_event_lampau")


if __name__ == "__main__":
    test_fibtime_dua_pivot()
    test_fibtime_edge_cases()
    test_fibtime_pembulatan_half_up()
    test_matcher()
    test_matcher_event_lampau()
    print("SEMUA SMOKE TEST LULUS")
