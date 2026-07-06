"""Smoke test untuk astronacci.data dan astronacci.zigzag.

Jalankan dari root proyek:
    python tests/test_zigzag.py

Berisi:
1. Unit test sintetis zigzag (dua kasus yang dihitung manual).
2. Test load_watchlist dengan file sementara.
3. Test jaringan: fetch_history("BBCA.JK") -> assess_quality -> find_pivots.
"""

import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from astronacci.data import assess_quality, fetch_history, load_watchlist
from astronacci.models import Pivot
from astronacci.zigzag import find_pivots


def _flat_df(prices: list[float], start: str) -> pd.DataFrame:
    """Buat DataFrame OHLC 'flat' (O=H=L=C) untuk kasus hitung manual."""
    idx = pd.date_range(start, periods=len(prices), freq="D")
    return pd.DataFrame(
        {
            "Open": prices,
            "High": prices,
            "Low": prices,
            "Close": prices,
            "Volume": [1000] * len(prices),
        },
        index=idx,
    )


def test_zigzag_sintetis_flat() -> None:
    """Kasus 20 bar flat, deviasi 5%, dihitung manual bar-per-bar.

    Trace manual (idx: harga):
      0:100 1:98 2:96 3:97 4:101  -> bar4 naik >=5% dari min 96 (ambang
        100.8) => pivot L @ idx2 (2026-01-03, 96), arah naik
      5:104 6:108 7:106 8:102     -> bar8 turun <=95% dari max 108 (ambang
        102.6) => pivot H @ idx6 (2026-01-07, 108), arah turun
      9:99 10:97 11:98 12:102     -> bar12 naik >= ambang 101.85 => pivot L
        @ idx10 (2026-01-11, 97), arah naik
      13:105 14:107 15:104 16:101 -> bar16 turun <= ambang 101.65 => pivot H
        @ idx14 (2026-01-15, 107), arah turun
      17:99 18:100 19:102         -> min berjalan 99 TIDAK terkonfirmasi
        (butuh >= 103.95), jadi tidak masuk hasil
    """
    prices = [100, 98, 96, 97, 101, 104, 108, 106, 102, 99,
              97, 98, 102, 105, 107, 104, 101, 99, 100, 102]
    df = _flat_df(prices, "2026-01-01")
    pivots = find_pivots(df, deviation_pct=5.0)

    expected = [
        Pivot(date=date(2026, 1, 3), price=96.0, kind="L"),
        Pivot(date=date(2026, 1, 7), price=108.0, kind="H"),
        Pivot(date=date(2026, 1, 11), price=97.0, kind="L"),
        Pivot(date=date(2026, 1, 15), price=107.0, kind="H"),
    ]
    assert pivots == expected, f"pivot tidak sesuai ekspektasi:\n{pivots}"

    # kind wajib berselang-seling
    for a, b in zip(pivots, pivots[1:]):
        assert a.kind != b.kind, "kind tidak berselang-seling"
        assert a.date < b.date, "pivot tidak terurut tanggal"
    print("OK  test_zigzag_sintetis_flat:", len(pivots), "pivot sesuai hitungan manual")


def test_zigzag_sintetis_high_low() -> None:
    """Kasus 6 bar dengan High != Low: memastikan swing high memakai High
    dan reversal-check memakai Low (dan sebaliknya).

    Trace manual (deviasi 5%):
      bar0 H100/L99, bar1 H110/L105 -> 110 >= 99*1.05 (103.95) => pivot L
        @ bar0 (99), arah naik
      bar2 H112/L108, bar3 H109/L106 -> 106 <= 112*0.95 (106.4) => pivot H
        @ bar2 (112), arah turun
      bar4 H107/L104, bar5 H110/L107 -> 110 >= 104*1.05 (109.2) => pivot L
        @ bar4 (104)
    """
    idx = pd.date_range("2026-02-01", periods=6, freq="D")
    df = pd.DataFrame(
        {
            "Open": [100, 108, 110, 108, 106, 108],
            "High": [100, 110, 112, 109, 107, 110],
            "Low": [99, 105, 108, 106, 104, 107],
            "Close": [100, 109, 111, 107, 105, 109],
            "Volume": [1000] * 6,
        },
        index=idx,
    )
    pivots = find_pivots(df, deviation_pct=5.0)
    expected = [
        Pivot(date=date(2026, 2, 1), price=99.0, kind="L"),
        Pivot(date=date(2026, 2, 3), price=112.0, kind="H"),
        Pivot(date=date(2026, 2, 5), price=104.0, kind="L"),
    ]
    assert pivots == expected, f"pivot tidak sesuai ekspektasi:\n{pivots}"
    print("OK  test_zigzag_sintetis_high_low:", len(pivots), "pivot sesuai hitungan manual")


def test_zigzag_edge_cases() -> None:
    """DataFrame kosong atau < 2 bar harus menghasilkan []."""
    kosong = pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    assert find_pivots(kosong) == [], "df kosong harus []"
    satu_bar = _flat_df([100], "2026-03-01")
    assert find_pivots(satu_bar) == [], "df 1 bar harus []"
    print("OK  test_zigzag_edge_cases")


def test_adaptive_deviation() -> None:
    """Deviasi adaptif: clamp bawah utk volatilitas rendah/nol, clamp atas
    utk hiper-volatil, dan nilai tengah proporsional k x median range."""
    from astronacci.zigzag import adaptive_deviation

    # df kosong / range nol -> clamp bawah
    kosong = pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    assert adaptive_deviation(kosong) == 5.0
    flat = pd.DataFrame({
        "Open": [100.0] * 10, "High": [100.0] * 10,
        "Low": [100.0] * 10, "Close": [100.0] * 10, "Volume": [0] * 10,
    }, index=pd.date_range("2026-01-01", periods=10))
    assert adaptive_deviation(flat) == 5.0

    # median range 8% -> k=2.5 x 8 = 20 -> clamp atas 12
    hi = pd.DataFrame({
        "Open": [100.0] * 10, "High": [104.0] * 10,
        "Low": [96.0] * 10, "Close": [100.0] * 10, "Volume": [1] * 10,
    }, index=pd.date_range("2026-01-01", periods=10))
    assert adaptive_deviation(hi) == 12.0

    # median range 3% -> 2.5 x 3 = 7.5 (di antara clamp)
    mid = pd.DataFrame({
        "Open": [100.0] * 10, "High": [101.5] * 10,
        "Low": [98.5] * 10, "Close": [100.0] * 10, "Volume": [1] * 10,
    }, index=pd.date_range("2026-01-01", periods=10))
    assert adaptive_deviation(mid) == 7.5
    print("OK  test_adaptive_deviation")


def test_load_watchlist() -> None:
    """Parsing watchlist: komentar, baris kosong, upper-case, sufiks .JK,
    dedup, dan entri IHSG/^JKSE dilewati (CLI yang menambahkan IHSG)."""
    content = (
        "# komentar\nbbca\n\nASII  # inline komen\n^JKSE\nIHSG\n"
        "UNVR.JK\nBBCA\nunvr\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "watchlist.txt"
        p.write_text(content, encoding="utf-8")
        result = load_watchlist(p)
    expected = [
        ("BBCA", "BBCA.JK"),      # duplikat kedua dibuang
        ("ASII", "ASII.JK"),
        ("UNVR.JK", "UNVR.JK"),   # ^JKSE & IHSG dilewati; "unvr" dibuang
                                  # karena resolve ke simbol yang sama
    ]
    assert result == expected, f"watchlist tidak sesuai: {result}"
    print("OK  test_load_watchlist")


def test_jaringan_bbca() -> None:
    """Test jaringan: BBCA.JK harus lolos cek kualitas dan menghasilkan
    pivot berselang-seling dengan harga H > harga L tetangganya."""
    df = fetch_history("BBCA.JK")
    quality = assess_quality("BBCA", df)
    print("Quality BBCA:", quality)

    pivots = find_pivots(df)
    print("Jumlah pivot:", len(pivots))
    print("5 pivot terakhir:")
    for p in pivots[-5:]:
        print("   ", p)

    assert quality.ok, f"quality.ok harus True, reason: {quality.reason!r}"
    assert len(pivots) >= 2, "data 2 tahun BBCA seharusnya punya >= 2 pivot"

    for a, b in zip(pivots, pivots[1:]):
        assert a.kind != b.kind, f"kind tidak berselang-seling: {a} lalu {b}"
        # tanggal boleh sama: bar rentang sangat lebar (mis. crash) bisa sah
        # menjadi swing low DAN memicu reversal pada hari yang sama
        assert a.date <= b.date, f"pivot tidak terurut tanggal: {a} lalu {b}"
        high, low = (a, b) if a.kind == "H" else (b, a)
        assert high.price > low.price, (
            f"harga pivot H harus > pivot L tetangganya: {high} vs {low}"
        )
    print("OK  test_jaringan_bbca")


if __name__ == "__main__":
    test_zigzag_sintetis_flat()
    test_zigzag_sintetis_high_low()
    test_zigzag_edge_cases()
    test_adaptive_deviation()
    test_load_watchlist()
    test_jaringan_bbca()
    print("\nSemua smoke test LULUS.")
