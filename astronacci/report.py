"""Output Excel untuk Astronacci Signal Engine (PRD 5.5, section 8).

Menulis workbook dengan dua sheet:

* "Kalender"     — satu tabel gabungan semua match (emiten + IHSG),
                   diurutkan tanggal match naik lalu nama emiten.
* "Cakupan Data" — kualitas data per ticker (tercakup / belum) plus blok
                   disclaimer metodologi (PRD section 2) dan info run.

Modul ini murni penulis laporan: tidak melakukan perhitungan apa pun,
hanya menerima list[Match] dan list[TickerQuality] dari pipeline.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from astronacci import config
from astronacci.models import Match, TickerQuality

# Header sheet "Kalender" — 9 kolom pertama PERSIS PRD section 8; kolom
# "Planet cepat" ditambahkan (section 8 mengizinkan penyesuaian) sebagai
# dasar filter default tampilan planet cepat sesuai PRD section 6.
KALENDER_HEADERS: list[str] = [
    "Emiten",
    "Tanggal match",
    "Jenis event astrology",
    "Orb aktual",
    "Rasio Fibonacci match",
    "Swing point basis (A, B)",
    "Jarak hari (astrology vs fibonacci)",
    "Confidence level",
    "Catatan",
    "Planet cepat",
]

# Header sheet "Cakupan Data". Nilai kolom "Tercakup" = YA / BELUM.
CAKUPAN_HEADERS: list[str] = [
    "Emiten",
    "Tercakup",
    "Baris data",
    "Hari kerja tanpa data (termasuk libur bursa)",
    "Data terakhir",
    "Keterangan",
]

# Blok disclaimer sesuai PRD section 2 — WAJIB tampil di sheet Cakupan Data.
DISCLAIMER_LINES: list[str] = [
    "DISCLAIMER (PRD section 2):",
    "1. Confidence maksimum yang realistis 43-64%, berdasarkan riset periode "
    "2008-2017; angka ini BELUM tervalidasi untuk kondisi pasar 2026.",
    "2. Kalender ini TIDAK memprediksi arah pergerakan harga - hanya "
    "kemungkinan TANGGAL reversal (bisa top ataupun bottom).",
    "3. Sekitar 30% kejadian bisa meleset signifikan dari proyeksi Fibonacci "
    "time (referensi: Babypips).",
    "4. Wajib cross-check manual: pola chart + PRZ (Potential Reversal Zone) "
    "di TradingView sebelum mengambil keputusan.",
    "5. Refresh mingguan disarankan karena swing point terbaru bisa berubah "
    "dan menggeser seluruh proyeksi.",
    "6. Catatan riset (Lampiran A.8 PRD): pada tabel ringkasan akhir paper "
    "asli (Table 9 versi Int.J.Econ.Bus.Res. / Table 6 versi Turkish J.), "
    "hasil moon phase & planet aspect Astronacci JCI tertulis 'Not "
    "significant' meski p-value < 0.05 - kemungkinan typo dokumen asli; "
    "kalender ini mengacu ke p-value aktual (0.0267 / 0.0146).",
    "7. Kolom 'Orb aktual' berisi deviasi minimum dari sudut exact pada "
    "puncak event: 0.00 berarti aspek melewati titik exact, nilai > 0 "
    "berarti near-miss (mendekat lalu menjauh, mis. karena retrograde). "
    "Orb +-1 derajat adalah pilihan engine (disertasi tidak menetapkan orb).",
]

_LEBAR_MIN = 8
_LEBAR_MAX = 60
_FORMAT_TANGGAL = "yyyy-mm-dd"


def _fmt_harga(harga: float) -> str:
    """Format harga swing point: tanpa desimal kalau bulat, maksimal dua
    desimal (tanpa nol buntut) kalau tidak."""
    if float(harga).is_integer():
        return str(int(harga))
    return f"{harga:.2f}".rstrip("0").rstrip(".")


def _fmt_swing_basis(match: Match) -> str:
    """Susun teks basis swing point, contoh:
    'A: 2026-05-12 @ 9150 (L) -> B: 2026-06-20 @ 10400 (H)'."""
    a = match.fib.pivot_a
    b = match.fib.pivot_b
    return (
        f"A: {a.date.isoformat()} @ {_fmt_harga(a.price)} ({a.kind})"
        f" -> B: {b.date.isoformat()} @ {_fmt_harga(b.price)} ({b.kind})"
    )


def _set_lebar_kolom(ws: Worksheet, lebar: list[int]) -> None:
    """Set lebar kolom berdasarkan panjang isi terpanjang (approx max len)."""
    for idx, panjang in enumerate(lebar, start=1):
        kolom = get_column_letter(idx)
        ws.column_dimensions[kolom].width = min(max(panjang + 2, _LEBAR_MIN), _LEBAR_MAX)


def _perbarui_lebar(lebar: list[int], kolom_idx: int, teks: str) -> None:
    """Catat panjang isi sel untuk perhitungan lebar kolom (index 0-based)."""
    lebar[kolom_idx] = max(lebar[kolom_idx], len(teks))


def _tulis_sheet_kalender(ws: Worksheet, matches: list[Match]) -> None:
    """Isi sheet 'Kalender': header bold, freeze A2, auto filter, data match
    diurutkan (tanggal match naik, lalu emiten).

    Sesuai PRD section 6, tampilan default hanya event planet cepat: baris
    aspect antar planet lambat murni disembunyikan (hidden) dengan filter
    "Planet cepat = YA" ter-apply — datanya tetap ada, pengguna tinggal
    clear filter di Excel untuk melihat semuanya (tidak dibuang).
    """
    tebal = Font(bold=True)
    for kol, judul in enumerate(KALENDER_HEADERS, start=1):
        sel = ws.cell(row=1, column=kol, value=judul)
        sel.font = tebal
    lebar = [len(judul) for judul in KALENDER_HEADERS]

    ada_baris_lambat = False
    if not matches:
        ws.cell(row=2, column=1, value="Tidak ada match pada window ini")
        _perbarui_lebar(lebar, 0, "Tidak ada match pada window ini")
    else:
        terurut = sorted(matches, key=lambda m: (m.match_date, m.ticker))
        for baris, m in enumerate(terurut, start=2):
            ws.cell(row=baris, column=1, value=m.ticker)
            _perbarui_lebar(lebar, 0, m.ticker)

            sel_tgl = ws.cell(row=baris, column=2, value=m.match_date)
            sel_tgl.number_format = _FORMAT_TANGGAL
            _perbarui_lebar(lebar, 1, m.match_date.isoformat())

            ws.cell(row=baris, column=3, value=m.astro.name)
            _perbarui_lebar(lebar, 2, m.astro.name)

            # Orb: angka 2 desimal untuk aspect, "-" untuk moon phase (None).
            if m.astro.orb is None:
                ws.cell(row=baris, column=4, value="-")
            else:
                sel_orb = ws.cell(row=baris, column=4, value=round(m.astro.orb, 2))
                sel_orb.number_format = "0.00"

            sel_rasio = ws.cell(row=baris, column=5, value=m.fib.ratio)
            sel_rasio.number_format = "0.000"

            basis = _fmt_swing_basis(m)
            ws.cell(row=baris, column=6, value=basis)
            _perbarui_lebar(lebar, 5, basis)

            ws.cell(row=baris, column=7, value=int(m.day_gap))

            ws.cell(row=baris, column=8, value=m.confidence)
            _perbarui_lebar(lebar, 7, m.confidence)

            ws.cell(row=baris, column=9, value=m.notes or "")
            _perbarui_lebar(lebar, 8, m.notes or "")

            cepat = any(b in config.FAST_BODIES for b in m.astro.bodies)
            ws.cell(row=baris, column=10, value="YA" if cepat else "TIDAK")
            if not cepat:
                ws.row_dimensions[baris].hidden = True
                ada_baris_lambat = True

    ws.freeze_panes = "A2"
    baris_akhir = max(ws.max_row, 2)
    kolom_akhir = get_column_letter(len(KALENDER_HEADERS))
    ws.auto_filter.ref = f"A1:{kolom_akhir}{baris_akhir}"
    if ada_baris_lambat:
        # filter "Planet cepat = YA" ter-apply, konsisten dengan baris hidden
        ws.auto_filter.add_filter_column(len(KALENDER_HEADERS) - 1, vals=["YA"])
    _set_lebar_kolom(ws, lebar)


def _tulis_sheet_cakupan(
    ws: Worksheet,
    quality: list[TickerQuality],
    generated_at: datetime,
    horizon_end: date,
) -> None:
    """Isi sheet 'Cakupan Data': tabel kualitas per ticker, lalu info run
    (generated_at + window kalender) dan blok disclaimer di bawahnya."""
    tebal = Font(bold=True)
    for kol, judul in enumerate(CAKUPAN_HEADERS, start=1):
        sel = ws.cell(row=1, column=kol, value=judul)
        sel.font = tebal
    lebar = [len(judul) for judul in CAKUPAN_HEADERS]

    for baris, q in enumerate(quality, start=2):
        ws.cell(row=baris, column=1, value=q.ticker)
        _perbarui_lebar(lebar, 0, q.ticker)

        status = "YA" if q.ok else "BELUM"
        ws.cell(row=baris, column=2, value=status)

        ws.cell(row=baris, column=3, value=q.rows)
        ws.cell(row=baris, column=4, value=q.gap_days)

        if q.latest_date is None:
            ws.cell(row=baris, column=5, value="-")
        else:
            sel_tgl = ws.cell(row=baris, column=5, value=q.latest_date)
            sel_tgl.number_format = _FORMAT_TANGGAL
            _perbarui_lebar(lebar, 4, q.latest_date.isoformat())

        ws.cell(row=baris, column=6, value=q.reason or "")
        _perbarui_lebar(lebar, 5, q.reason or "")

    ws.freeze_panes = "A2"
    _set_lebar_kolom(ws, lebar)

    # Blok info run: satu baris kosong setelah tabel.
    baris = len(quality) + 3
    sel = ws.cell(row=baris, column=1, value="Digenerate")
    sel.font = tebal
    ws.cell(row=baris, column=2, value=generated_at.strftime("%Y-%m-%d %H:%M"))

    baris += 1
    sel = ws.cell(row=baris, column=1, value="Window kalender")
    sel.font = tebal
    ws.cell(
        row=baris,
        column=2,
        value=f"{generated_at.date().isoformat()} s/d {horizon_end.isoformat()}",
    )

    # Blok disclaimer: satu baris kosong setelah info run.
    baris += 2
    for ofs, teks in enumerate(DISCLAIMER_LINES):
        sel = ws.cell(row=baris + ofs, column=1, value=teks)
        if ofs == 0:
            sel.font = tebal


def write_excel(
    matches: list[Match],
    quality: list[TickerQuality],
    path: Path,
    generated_at: datetime,
    horizon_end: date,
) -> None:
    """Tulis workbook kalender Astronacci ke `path`.

    Args:
        matches:      semua match gabungan (emiten + IHSG); boleh kosong.
        quality:      hasil cek kualitas data per ticker (termasuk yang gagal).
        path:         path file .xlsx tujuan (folder dibuat kalau belum ada).
        generated_at: waktu run pipeline (WIB) — tampil di sheet Cakupan Data.
        horizon_end:  tanggal akhir window kalender.
    """
    wb = Workbook()

    ws_kalender = wb.active
    ws_kalender.title = "Kalender"
    _tulis_sheet_kalender(ws_kalender, matches)

    ws_cakupan = wb.create_sheet(title="Cakupan Data")
    _tulis_sheet_cakupan(ws_cakupan, quality, generated_at, horizon_end)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
