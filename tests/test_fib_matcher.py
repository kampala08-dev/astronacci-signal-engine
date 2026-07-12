"""Smoke test fibtime.py dan matcher.py — assert biasa, jalankan dengan python."""

import sys
from datetime import date, timedelta
from pathlib import Path

# Pastikan root proyek ada di sys.path apa pun cwd-nya.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astronacci import config
from astronacci.fibtime import find_clusters, project, project_multi
from astronacci.matcher import match_events, signal_tier
from astronacci.models import AstroEvent, FibCluster, FibProjection, Pivot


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


def test_project_multi() -> None:
    """Multi-swing: semua pasangan pivot dalam lookback diproyeksikan."""
    p1 = Pivot(date=date(2026, 1, 1), price=100.0, kind="L")
    p2 = Pivot(date=date(2026, 2, 20), price=120.0, kind="H")   # p1->p2 T=50
    p3 = Pivot(date=date(2026, 3, 12), price=110.0, kind="L")   # p2->p3 T=20
    today = date(2026, 3, 12)
    horizon_end = date(2027, 6, 1)  # jauh: semua proyeksi masuk window

    hasil = project_multi([p1, p2, p3], today, horizon_end)

    # 3 pasangan (p1-p2, p1-p3, p2-p3) x 6 rasio; yang jatuh sebelum
    # today-1 terbuang (pasangan p1-p2 diproyeksikan dari p2 sehingga
    # rasio kecilnya sudah lewat).
    pasangan = {(p.pivot_a, p.pivot_b) for p in hasil}
    assert pasangan == {(p1, p2), (p1, p3), (p2, p3)}, pasangan

    # Window diperlebar CLUSTER_WINDOW_DAYS di kedua sisi.
    batas_awal = today - timedelta(days=config.CLUSTER_WINDOW_DAYS)
    batas_akhir = horizon_end + timedelta(days=config.CLUSTER_WINDOW_DAYS)
    assert all(batas_awal <= p.date <= batas_akhir for p in hasil)

    # Terurut (date, ratio, span).
    kunci = [(p.date, p.ratio, p.span_days) for p in hasil]
    assert kunci == sorted(kunci)

    # p2->p3 T=20: 0.618*20=12.36 -> 12 hari -> 2026-03-24 harus ada.
    assert any(
        p.pivot_a is p2 and p.pivot_b is p3 and p.ratio == 0.618
        and p.date == date(2026, 3, 24)
        for p in hasil
    )

    # lookback menghormati batas: lookback=2 -> hanya pasangan p2-p3.
    hanya_terakhir = project_multi([p1, p2, p3], today, horizon_end, lookback=2)
    assert {(p.pivot_a, p.pivot_b) for p in hanya_terakhir} == {(p2, p3)}

    # Kurang dari 2 pivot -> [].
    assert project_multi([p1], today, horizon_end) == []
    assert project_multi([], today, horizon_end) == []
    print("OK test_project_multi")


def _proj(d: date, ratio: float = 1.0, span: int = 31,
          pivot_a: Pivot | None = None, pivot_b: Pivot | None = None) -> FibProjection:
    """Bikin FibProjection sintetis dengan pivot dummy (bisa dioverride)."""
    return FibProjection(
        date=d,
        ratio=ratio,
        pivot_a=pivot_a or Pivot(date=date(2026, 5, 1), price=100.0, kind="L"),
        pivot_b=pivot_b or Pivot(date=date(2026, 6, 1), price=120.0, kind="H"),
        span_days=span,
    )


def test_find_clusters() -> None:
    """Greedy density: pusat terpadat menang, tiap proyeksi tepat 1 cluster."""
    pasangan_lain = Pivot(date=date(2026, 4, 1), price=90.0, kind="L")
    # 3 proyeksi menumpuk di 10-11 Jul (2 pasangan swing), 2 menyendiri.
    proyeksi = [
        _proj(date(2026, 7, 10), 0.618),
        _proj(date(2026, 7, 10), 1.0, span=70, pivot_a=pasangan_lain),
        _proj(date(2026, 7, 11), 1.13),
        _proj(date(2026, 7, 14), 1.618),
        _proj(date(2026, 7, 20), 2.618),
    ]

    clusters = find_clusters(proyeksi)

    assert len(clusters) == 3, [c.date for c in clusters]
    c1, c2, c3 = clusters

    # Cluster terpadat: pusat 10 Jul (seri jumlah anggota 10 vs 11 Jul
    # dimenangkan tanggal dgn proyeksi TEPAT terbanyak: 2 di 10 Jul),
    # 3 anggota, 2 pasangan swing.
    assert c1.date == date(2026, 7, 10)
    assert c1.strength == 3
    assert c1.n_pairs == 2
    # Representative: terdekat ke pusat, rasio terkecil.
    assert c1.representative.ratio == 0.618

    # Sisanya jadi cluster tunggal.
    assert (c2.date, c2.strength) == (date(2026, 7, 14), 1)
    assert (c3.date, c3.strength) == (date(2026, 7, 20), 1)

    # Tiap proyeksi jatuh ke tepat satu cluster.
    total = sum(c.strength for c in clusters)
    assert total == len(proyeksi)

    # Kosong -> [].
    assert find_clusters([]) == []
    print("OK test_find_clusters")


def test_find_clusters_tie_break_tanggal_padat() -> None:
    """Regresi review 2026-07-12: seri jumlah anggota harus dimenangkan
    tanggal dengan proyeksi TEPAT terbanyak, bukan otomatis tanggal awal —
    kalau tidak, pusat cluster bergeser 1 hari dan match di tepi akhir
    toleransi disertasi (+-1 hari dari tanggal padat) hilang."""
    p2 = Pivot(date=date(2026, 4, 2), price=91.0, kind="L")
    p3 = Pivot(date=date(2026, 4, 3), price=92.0, kind="L")
    proyeksi = [
        _proj(date(2026, 7, 6), 0.618),                     # 1 proyeksi
        _proj(date(2026, 7, 7), 1.0),                       # 3 proyeksi di 7 Jul
        _proj(date(2026, 7, 7), 1.13, span=40, pivot_a=p2),
        _proj(date(2026, 7, 7), 1.618, span=50, pivot_a=p3),
    ]
    clusters = find_clusters(proyeksi)
    assert len(clusters) == 1
    assert clusters[0].date == date(2026, 7, 7), clusters[0].date
    assert clusters[0].strength == 4
    print("OK test_find_clusters_tie_break_tanggal_padat")


def test_sinyal_penuh_butuh_pasangan_independen() -> None:
    """Regresi review 2026-07-12 (HIGH): rasio bertetangga SATU pasangan
    (0.886/1.0/1.13) selalu berdempetan utk span pendek — cluster >= 3
    proyeksi dari satu pengukuran TIDAK boleh jadi sinyal penuh."""
    piv_a = Pivot(date=date(2026, 7, 1), price=100.0, kind="L")
    piv_b = Pivot(date=date(2026, 7, 6), price=110.0, kind="H")  # span 5
    proyeksi = project_multi([piv_a, piv_b], date(2026, 7, 6), date(2026, 8, 31))
    clusters = find_clusters(proyeksi)

    # Pasti ada cluster dgn >= 3 proyeksi mentah, tapi semuanya 1 pasangan.
    padat = [c for c in clusters if c.strength >= 3]
    assert padat, "span 5 harus menghasilkan cluster >= 3 proyeksi (artefak)"
    assert all(c.n_pairs == 1 for c in clusters)

    # Match dengan moon phase tepat di pusat cluster -> tetap Rendah.
    moon = AstroEvent(
        date=padat[0].date, category="moon_phase", name="Full moon",
        orb=None, bodies=("moon",), is_fast=True,
    )
    hasil = match_events("BBCA.JK", [moon], padat)
    assert hasil and all(m.tier == "Rendah" for m in hasil)
    assert all("pasangan swing" in m.confidence for m in hasil)
    print("OK test_sinyal_penuh_butuh_pasangan_independen")


def _cluster(d: date, strength: int, ratio: float = 1.0) -> FibCluster:
    """Bikin FibCluster sintetis berpusat `d` dengan `strength` proyeksi,
    masing-masing dari pasangan swing BERBEDA (n_pairs == strength) supaya
    ambang sinyal penuh (pasangan independen) mengikuti `strength`."""
    return FibCluster(
        date=d,
        projections=tuple(
            _proj(
                d,
                ratio=ratio + i * 0.01,
                span=31 + i,
                pivot_a=Pivot(date=date(2026, 4, 1 + i), price=100.0 + i,
                              kind="L"),
            )
            for i in range(strength)
        ),
    )


def test_matcher() -> None:
    """Uji toleransi gap +-1, label confidence penuh/Rendah, notes."""
    label_moon = "Tinggi - Astronacci moon phase (64% reversal JCI, p=0.0267)"
    label_aspect = "Sedang - Astronacci planet aspect (53% reversal JCI, p=0.0146)"
    label_lemah = (
        "Rendah - cluster Fibonacci 1 proyeksi dari 1 pasangan swing, "
        "di bawah ambang sinyal penuh (>= 3 pasangan independen)"
    )

    # cluster_a kuat (3 proyeksi); cluster_b lemah (1 proyeksi, planet
    # lambat); cluster_c kuat, dicocokkan 2 event (konfluensi kategori).
    cluster_a = _cluster(date(2026, 7, 10), 3, ratio=0.618)
    cluster_b = _cluster(date(2026, 7, 20), 1)
    cluster_c = _cluster(date(2026, 7, 25), 4, ratio=1.13)
    clusters = [cluster_a, cluster_b, cluster_c]

    # Konvensi day_gap = astro.date - cluster.date (positif = astro setelah).
    astro_exact = AstroEvent(
        date=date(2026, 7, 10), category="moon_phase", name="Full moon",
        orb=None, bodies=("moon",), is_fast=True,
    )  # gap 0 ke cluster_a
    astro_slow = AstroEvent(
        date=date(2026, 7, 19), category="aspect", name="Jupiter-Saturn square",
        orb=0.5, bodies=("jupiter", "saturn"), is_fast=False,
    )  # gap -1 ke cluster_b
    astro_c1 = AstroEvent(
        date=date(2026, 7, 26), category="aspect", name="Moon-Venus trine",
        orb=0.3, bodies=("moon", "venus"), is_fast=True,
    )  # gap +1 ke cluster_c
    astro_c2 = AstroEvent(
        date=date(2026, 7, 24), category="moon_phase", name="New moon",
        orb=None, bodies=("moon",), is_fast=True,
    )  # gap -1 ke cluster_c
    astro_gap_plus2 = AstroEvent(
        date=date(2026, 7, 12), category="aspect", name="Sun-Mars sextile",
        orb=0.9, bodies=("sun", "mars"), is_fast=True,
    )  # |gap| 2 ke cluster_a -> tidak match (toleransi disertasi +-1)
    astro_gap_minus2 = AstroEvent(
        date=date(2026, 7, 8), category="moon_phase", name="First quarter",
        orb=None, bodies=("moon",), is_fast=True,
    )  # |gap| 2 ke cluster_a -> tidak match

    events = [
        astro_exact, astro_slow, astro_c1, astro_c2,
        astro_gap_plus2, astro_gap_minus2,
    ]

    matches = match_events("BBCA.JK", events, clusters)

    # 4 pasangan valid: cluster_a x1, cluster_b x1, cluster_c x2.
    assert len(matches) == 4, f"harus 4 match, dapat {len(matches)}"

    # Terurut (match_date, fib.ratio); match_date = tanggal event astrologi.
    m_exact, m_slow, m_c2, m_c1 = matches
    assert [m.match_date for m in matches] == [
        date(2026, 7, 10), date(2026, 7, 19), date(2026, 7, 24),
        date(2026, 7, 26),
    ]

    # -- Match exact (gap 0, moon phase, cluster kuat) --
    assert m_exact.astro is astro_exact
    assert m_exact.cluster is cluster_a
    assert m_exact.fib is cluster_a.representative
    assert m_exact.day_gap == 0
    assert m_exact.match_date == astro_exact.date
    assert m_exact.ticker == "BBCA.JK"
    assert m_exact.confidence == label_moon
    assert m_exact.notes == "Match exact di tanggal sama"

    # -- Cluster lemah (1 proyeksi): confidence Rendah + note planet lambat --
    assert m_slow.astro is astro_slow and m_slow.cluster is cluster_b
    assert m_slow.day_gap == -1
    assert m_slow.confidence == label_lemah
    assert m_slow.notes == "Planet lambat (jarang terjadi, sinyal langka)"

    # -- Kombinasi kategori (PRD 5.4): baris ASPECT yang cluster-nya juga
    #    memuat match moon phase diberi catatan; baris moon phase-nya sendiri
    #    tidak (sudah kategori terkuat) --
    assert m_c2.astro is astro_c2 and m_c2.cluster is cluster_c
    assert m_c2.day_gap == -1
    assert m_c2.confidence == label_moon
    assert m_c2.notes == ""

    assert m_c1.astro is astro_c1 and m_c1.cluster is cluster_c
    assert m_c1.day_gap == 1  # astro 1 hari setelah pusat cluster
    assert m_c1.confidence == label_aspect
    assert m_c1.notes == (
        "Moon phase juga match di window sama (kategori terkuat, 64%)"
    )

    # Gap +2 / -2 tidak boleh muncul di hasil (toleransi disertasi +-1).
    matched_astros = {m.astro for m in matches}
    assert astro_gap_plus2 not in matched_astros
    assert astro_gap_minus2 not in matched_astros

    # Toleransi memang +-1 sesuai disertasi.
    assert config.MATCH_TOLERANCE_DAYS == 1

    # Ambang sinyal penuh: >= 3 pasangan swing independen (otomatis
    # menjamin >= 3 proyeksi kriteria disertasi).
    assert config.CLUSTER_MIN_PAIRS == 3

    # Tier: moon phase kuat -> Tinggi, aspect kuat -> Sedang; cluster di
    # bawah ambang pasangan independen -> Rendah apa pun kategorinya.
    assert signal_tier("moon_phase") == "Tinggi"
    assert signal_tier("aspect") == "Sedang"
    assert signal_tier("moon_phase", independent=3) == "Tinggi"
    assert signal_tier("aspect", independent=4) == "Sedang"
    assert signal_tier("moon_phase", independent=2) == "Rendah"
    assert signal_tier("aspect", independent=1) == "Rendah"

    # Tanpa kandidat -> [].
    assert match_events("BBCA.JK", [], clusters) == []
    assert match_events("BBCA.JK", events, []) == []
    print("OK test_matcher")


def test_matcher_market_gold() -> None:
    """Profil GOLD: moon declination ikut match (52%), label persen Gold;
    profil IDX: moon declination diabaikan (tidak signifikan untuk JCI)."""
    cluster = _cluster(date(2026, 7, 10), 3)
    deklinasi = AstroEvent(
        date=date(2026, 7, 10), category="moon_declination",
        name="Moon max north declination", orb=None, bodies=("moon",),
        is_fast=True,
    )
    moon = AstroEvent(
        date=date(2026, 7, 9), category="moon_phase", name="Full moon",
        orb=None, bodies=("moon",), is_fast=True,
    )
    aspek = AstroEvent(
        date=date(2026, 7, 11), category="aspect", name="Sun-Mercury conjunction",
        orb=0.2, bodies=("sun", "mercury"), is_fast=True,
    )
    events = [deklinasi, moon, aspek]

    # -- GOLD: ketiga kategori match dengan label persen Gold --
    gold = match_events("XAUUSD", events, [cluster], market="GOLD")
    assert len(gold) == 3, f"harus 3 match GOLD, dapat {len(gold)}"
    per_cat = {m.astro.category: m for m in gold}
    assert per_cat["moon_phase"].confidence == (
        "Tinggi - Astronacci moon phase (54% reversal Gold, p=0.0336)"
    )
    assert per_cat["moon_declination"].confidence == (
        "Tinggi - Astronacci moon declination (52% reversal Gold, p=0.0076)"
    )
    assert per_cat["aspect"].confidence == (
        "Sedang - Astronacci planet aspect (44% reversal Gold, p=0.0022)"
    )
    assert per_cat["moon_declination"].tier == "Tinggi"
    assert per_cat["aspect"].tier == "Sedang"

    # -- IDX (default): deklinasi diabaikan, label persen JCI --
    idx = match_events("IHSG", events, [cluster])
    assert {m.astro.category for m in idx} == {"moon_phase", "aspect"}
    per_cat_idx = {m.astro.category: m for m in idx}
    assert "64% reversal JCI" in per_cat_idx["moon_phase"].confidence
    assert "53% reversal JCI" in per_cat_idx["aspect"].confidence

    # -- Cluster lemah di GOLD tetap Rendah --
    lemah = match_events("XAUUSD", [deklinasi],
                         [_cluster(date(2026, 7, 10), 2)], market="GOLD")
    assert lemah[0].tier == "Rendah"
    assert lemah[0].confidence.startswith("Rendah - cluster Fibonacci 2")

    # -- signal_tier sadar pasar (argumen = pasangan independen) --
    assert signal_tier("moon_declination", 3, market="GOLD") == "Tinggi"
    assert signal_tier("moon_declination", 2, market="GOLD") == "Rendah"
    print("OK test_matcher_market_gold")


def test_matcher_event_lampau() -> None:
    """Dengan parameter today, event astrologi yang sudah lewat diberi
    keterangan; event hari ini/masa depan tidak."""
    cluster = _cluster(date(2026, 7, 6), 3)
    astro_lewat = AstroEvent(
        date=date(2026, 7, 5), category="moon_phase", name="Full moon",
        orb=None, bodies=("moon",), is_fast=True,
    )
    astro_hari_ini = AstroEvent(
        date=date(2026, 7, 6), category="moon_phase", name="New moon",
        orb=None, bodies=("moon",), is_fast=True,
    )
    matches = match_events(
        "IHSG", [astro_lewat, astro_hari_ini], [cluster], today=date(2026, 7, 6)
    )
    assert len(matches) == 2
    m_lewat = next(m for m in matches if m.astro is astro_lewat)
    m_kini = next(m for m in matches if m.astro is astro_hari_ini)
    assert "Event astro sudah lewat; cluster Fibonacci jatuh 2026-07-06" in m_lewat.notes
    assert "sudah lewat" not in m_kini.notes
    # tanpa parameter today, tidak ada keterangan lampau sama sekali
    tanpa_today = match_events("IHSG", [astro_lewat], [cluster])
    assert "sudah lewat" not in tanpa_today[0].notes
    print("OK test_matcher_event_lampau")


if __name__ == "__main__":
    test_fibtime_dua_pivot()
    test_fibtime_edge_cases()
    test_fibtime_pembulatan_half_up()
    test_project_multi()
    test_find_clusters()
    test_find_clusters_tie_break_tanggal_padat()
    test_sinyal_penuh_butuh_pasangan_independen()
    test_matcher()
    test_matcher_market_gold()
    test_matcher_event_lampau()
    print("SEMUA SMOKE TEST LULUS")
