"""Smoke test mandiri untuk astronacci.report.write_excel (data sintetis).

Tidak menyentuh network / modul pipeline lain — hanya menyusun Match dan
TickerQuality buatan, menulis Excel ke file scratch, lalu membaca balik
dengan openpyxl dan meng-assert struktur sesuai PRD section 8.

Jalankan dari root proyek:
    python tests/test_report.py
"""

from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openpyxl import load_workbook  # noqa: E402

from astronacci.models import (  # noqa: E402
    AstroEvent,
    FibCluster,
    FibProjection,
    Match,
    Pivot,
    TickerQuality,
)
from astronacci.report import write_excel  # noqa: E402

SCRATCH = ROOT / "tests" / "_scratch_report.xlsx"

# Header: 9 kolom mengikuti PRD section 8 + kolom tambahan "Cluster
# Fibonacci", "Planet cepat", "Sinyal penuh" (dasar filter default PRD
# section 6 + kriteria disertasi). Sengaja ditulis literal di sini (bukan
# import dari report.py) supaya drift di modul report langsung ketahuan.
EXPECTED_HEADERS = [
    "Emiten",
    "Tanggal match",
    "Jenis event astrology",
    "Orb aktual",
    "Rasio Fibonacci match",
    "Cluster Fibonacci (jumlah proyeksi)",
    "Swing point basis (A, B)",
    "Jarak hari (astrology vs fibonacci)",
    "Confidence level",
    "Catatan",
    "Planet cepat",
    "Sinyal penuh (>= 3 pasangan swing)",
]


def buat_matches() -> list[Match]:
    """4 match sintetis: 2 moon phase (orb None) + 2 aspect, beda emiten,
    campuran cluster kuat (>= 3 proyeksi), lemah, dan tanpa cluster.
    Sengaja disusun TIDAK urut untuk menguji sorting di report."""
    piv_l = Pivot(date(2026, 5, 12), 9150.0, "L")
    piv_h = Pivot(date(2026, 6, 20), 10400.0, "H")
    piv_l2 = Pivot(date(2026, 4, 1), 4025.5, "L")
    piv_h2 = Pivot(date(2026, 5, 29), 4480.0, "H")
    piv_l3 = Pivot(date(2026, 3, 2), 8800.0, "L")

    fib1 = FibProjection(date(2026, 7, 10), 0.618, piv_l, piv_h, 39)
    fib2 = FibProjection(date(2026, 7, 8), 1.0, piv_l, piv_h, 39)
    fib3 = FibProjection(date(2026, 7, 13), 0.886, piv_l2, piv_h2, 58)
    fib4 = FibProjection(date(2026, 7, 15), 1.13, piv_l2, piv_h2, 58)

    # Cluster kuat: 3 proyeksi dari TIGA pasangan swing independen
    # (n_pairs=3, ambang sinyal penuh) — representatif fib1.
    cluster_bbri = FibCluster(
        date(2026, 7, 10),
        (fib1,
         FibProjection(date(2026, 7, 9), 0.886, piv_l2, piv_h2, 58),
         FibProjection(date(2026, 7, 11), 1.0, piv_l3, piv_h, 110)),
    )
    cluster_ihsg = FibCluster(
        date(2026, 7, 8),
        (fib2,
         FibProjection(date(2026, 7, 8), 0.618, piv_l2, piv_h2, 58),
         FibProjection(date(2026, 7, 9), 1.13, piv_l3, piv_h2, 88)),
    )
    # Cluster lemah 2 proyeksi dari 1 pasangan (di bawah ambang).
    cluster_lemah = FibCluster(
        date(2026, 7, 15),
        (fib4, FibProjection(date(2026, 7, 16), 1.618, piv_l2, piv_h2, 58)),
    )

    moon_full = AstroEvent(
        date(2026, 7, 9), "moon_phase", "Full moon", None, ("moon",), True
    )
    aspek_cepat = AstroEvent(
        date(2026, 7, 8), "aspect", "Venus-Jupiter trine", 0.42,
        ("venus", "jupiter"), True,
    )
    aspek_lambat = AstroEvent(
        date(2026, 7, 15), "aspect", "Saturn-Neptune square", 0.87,
        ("saturn", "neptune"), False,
    )
    moon_new = AstroEvent(
        date(2026, 7, 16), "moon_phase", "New moon", None, ("moon",), True
    )

    return [
        # tanpa cluster (kompatibilitas Match lama) -> dihitung 1 proyeksi
        Match("TLKM", date(2026, 7, 15), aspek_lambat, fib3, -1, "LOW",
              "aspect planet lambat"),
        Match("BBRI", date(2026, 7, 9), moon_full, fib1, -1, "MEDIUM",
              "moon phase dekat proyeksi 0.618", cluster=cluster_bbri),
        Match("IHSG", date(2026, 7, 16), moon_new, fib4, 1, "MEDIUM", "",
              cluster=cluster_lemah),
        Match("IHSG", date(2026, 7, 8), aspek_cepat, fib2, 0, "HIGH", "",
              cluster=cluster_ihsg),
    ]


def buat_quality() -> list[TickerQuality]:
    """3 TickerQuality: 2 tercakup, 1 belum (gagal fetch)."""
    return [
        TickerQuality("IHSG", True, 495, 1, date(2026, 7, 3), True, ""),
        TickerQuality("BBRI", True, 490, 3, date(2026, 7, 3), True, ""),
        TickerQuality("GOTO", False, 0, 0, None, False,
                      "ticker tidak ditemukan di yfinance"),
    ]


def test_isi_terisi() -> None:
    """Kasus normal: 4 match + 3 quality."""
    write_excel(
        buat_matches(),
        buat_quality(),
        SCRATCH,
        generated_at=datetime(2026, 7, 6, 8, 30),
        horizon_end=date(2026, 8, 6),
    )
    wb = load_workbook(SCRATCH)

    # -- nama sheet --
    assert wb.sheetnames == ["Kalender", "Cakupan Data"], wb.sheetnames

    ws = wb["Kalender"]

    # -- header kolom persis PRD section 8 --
    header = [sel.value for sel in ws[1]]
    assert header == EXPECTED_HEADERS, header

    # -- jumlah baris data: 4 match -> baris 2..5 --
    assert ws.max_row == 5, ws.max_row

    # -- sorting: tanggal match naik, lalu emiten --
    urutan = [(ws.cell(row=r, column=1).value, ws.cell(row=r, column=2).value)
              for r in range(2, 6)]
    assert urutan == [
        ("IHSG", datetime(2026, 7, 8)),
        ("BBRI", datetime(2026, 7, 9)),
        ("TLKM", datetime(2026, 7, 15)),
        ("IHSG", datetime(2026, 7, 16)),
    ], urutan
    assert ws.cell(row=2, column=2).number_format == "yyyy-mm-dd"

    # -- orb: moon phase = "-", aspect = angka 2 desimal --
    assert ws.cell(row=3, column=4).value == "-"          # BBRI Full moon
    assert ws.cell(row=5, column=4).value == "-"          # IHSG New moon
    assert ws.cell(row=2, column=4).value == 0.42          # IHSG aspect
    assert ws.cell(row=4, column=4).value == 0.87          # TLKM aspect

    # -- cluster Fibonacci: kuat 3, lemah 2, tanpa cluster dihitung 1 --
    assert ws.cell(row=2, column=6).value == 3   # IHSG aspek (cluster kuat)
    assert ws.cell(row=3, column=6).value == 3   # BBRI (cluster kuat)
    assert ws.cell(row=4, column=6).value == 1   # TLKM (tanpa cluster)
    assert ws.cell(row=5, column=6).value == 2   # IHSG moon (cluster lemah)

    # -- swing point basis: format teks persis, harga bulat tanpa desimal;
    #    cluster multi-pasangan diberi imbuhan jumlah pasangan lain --
    assert ws.cell(row=3, column=7).value == (
        "A: 2026-05-12 @ 9150 (L) -> B: 2026-06-20 @ 10400 (H) "
        "(+2 pasangan swing lain)"
    ), ws.cell(row=3, column=7).value
    # harga non-bulat tetap tampil desimalnya; TLKM tanpa cluster tanpa imbuhan
    assert ws.cell(row=4, column=7).value == (
        "A: 2026-04-01 @ 4025.5 (L) -> B: 2026-05-29 @ 4480 (H)"
    ), ws.cell(row=4, column=7).value
    assert ws.cell(row=2, column=7).value.endswith("(+2 pasangan swing lain)")

    # -- jarak hari integer + confidence --
    assert ws.cell(row=4, column=8).value == -1
    assert ws.cell(row=2, column=9).value == "HIGH"

    # -- header bold, freeze panes, auto filter --
    assert ws.cell(row=1, column=1).font.bold
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:L5"

    # -- kolom Planet cepat: TLKM (Saturn-Neptune, lambat murni) TIDAK;
    #    lainnya YA --
    assert ws.cell(row=4, column=11).value == "TIDAK"
    for r in (2, 3, 5):
        assert ws.cell(row=r, column=11).value == "YA"

    # -- kolom Sinyal penuh: hanya cluster >= 3 yang YA --
    assert ws.cell(row=2, column=12).value == "YA"
    assert ws.cell(row=3, column=12).value == "YA"
    assert ws.cell(row=4, column=12).value == "TIDAK"
    assert ws.cell(row=5, column=12).value == "TIDAK"

    # -- baris hidden = planet lambat ATAU sinyal belum penuh --
    assert ws.row_dimensions[4].hidden          # lambat + lemah
    assert ws.row_dimensions[5].hidden          # cepat tapi lemah
    for r in (2, 3):
        assert not ws.row_dimensions[r].hidden
    # filter "Planet cepat = YA" + "Sinyal penuh = YA" ter-apply
    col_ids = sorted(fc.colId for fc in ws.auto_filter.filterColumn)
    assert col_ids == [10, 11], col_ids

    # -- sheet Cakupan Data --
    ws2 = wb["Cakupan Data"]
    header2 = [ws2.cell(row=1, column=k).value for k in range(1, 7)]
    assert header2 == [
        "Emiten", "Tercakup", "Baris data",
        "Hari kerja tanpa data (termasuk libur bursa)",
        "Data terakhir", "Keterangan",
    ], header2

    baris_belum = [
        r for r in range(2, 5) if ws2.cell(row=r, column=2).value == "BELUM"
    ]
    assert len(baris_belum) == 1, "harus ada tepat 1 ticker BELUM tercakup"
    r = baris_belum[0]
    assert ws2.cell(row=r, column=1).value == "GOTO"
    assert ws2.cell(row=r, column=5).value == "-"
    assert ws2.cell(row=r, column=6).value == "ticker tidak ditemukan di yfinance"

    # -- info run + disclaimer ada di bawah tabel --
    semua_teks = [
        str(sel.value) for baris in ws2.iter_rows() for sel in baris if sel.value
    ]
    gabung = "\n".join(semua_teks)
    assert "2026-07-06 08:30" in gabung
    assert "2026-07-06 s/d 2026-08-06" in gabung
    assert "43-64%" in gabung
    assert "TIDAK memprediksi arah" in gabung
    assert "30%" in gabung and "Babypips" in gabung
    assert "PRZ" in gabung and "TradingView" in gabung
    assert "Refresh mingguan" in gabung
    assert "Table 9" in gabung  # caveat ambiguitas hasil paper (Lampiran A.8)
    assert "Sinyal penuh" in gabung  # kriteria cluster disertasi
    assert "+-1 hari" in gabung      # toleransi match disertasi

    print("OK: kasus matches terisi (4 match, 3 quality)")


def test_matches_kosong() -> None:
    """Kasus matches kosong: header tetap ada + 1 baris keterangan."""
    write_excel(
        [],
        buat_quality(),
        SCRATCH,
        generated_at=datetime(2026, 7, 6, 8, 30),
        horizon_end=date(2026, 8, 6),
    )
    wb = load_workbook(SCRATCH)
    ws = wb["Kalender"]
    header = [sel.value for sel in ws[1]]
    assert header == EXPECTED_HEADERS, header
    assert ws.max_row == 2
    assert ws.cell(row=2, column=1).value == "Tidak ada match pada window ini"
    print("OK: kasus matches kosong")


def main() -> int:
    try:
        test_isi_terisi()
        test_matches_kosong()
    finally:
        # hapus file scratch apa pun hasilnya
        if SCRATCH.exists():
            SCRATCH.unlink()
    print("SEMUA ASSERT LULUS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
