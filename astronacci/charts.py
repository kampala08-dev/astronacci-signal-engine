"""Render chart PNG "sinyal reversal Astronacci" per emiten (dan IHSG).

Gaya mengikuti format sinyal: candlestick bersih (mplfinance) + garis vertikal
di tanggal sinyal reversal, diwarnai per tier confidence (merah=Tinggi,
biru=Sedang; tebal=prioritas tinggi), tiap sinyal diberi kotak anotasi
tanggal + event + rasio Fibonacci + tier. Judul memuat hitung Tinggi/Sedang.

Satu "sinyal" = satu proyeksi Fibonacci yang dikonfirmasi minimal satu event
astrologi (match). Tier & event representatif ditentukan oleh event
pengonfirmasi TERDEKAT (selisih hari terkecil, lalu orb terkecil; moon phase
dianggap orb 0 karena eksak). Karena tiap emiten paling banyak 6 proyeksi
(satu per rasio), jumlah sinyal per chart <= 6.

Backend Agg (tanpa display) — aman untuk render massal.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import mplfinance as mpf
import pandas as pd

from astronacci.matcher import signal_tier
from astronacci.models import Match, TickerQuality

# Berapa hari kalender ke belakang dari data terakhir yang ditampilkan.
_SHOW_DAYS = 200

_WARNA_TINGGI = "#c8321f"   # merah
_WARNA_SEDANG = "#1f6feb"   # biru


def render_placeholder(label: str, reason: str, out_path: Path) -> None:
    """PNG teks untuk emiten tanpa data (tidak bisa digambar candlestick)."""
    fig, ax = plt.subplots(figsize=(11, 6), dpi=110)
    ax.axis("off")
    ax.text(0.5, 0.60, label, ha="center", va="center",
            fontsize=34, fontweight="bold", color="#333333")
    ax.text(0.5, 0.42, "Data harga tidak tersedia / belum tercakup",
            ha="center", va="center", fontsize=15, color="#666666")
    ax.text(0.5, 0.32, reason or "-", ha="center", va="center",
            fontsize=11, color="#c8321f", wrap=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def _rep_key(m: Match) -> tuple[int, float]:
    """Kunci 'kedekatan' event pengonfirmasi: gap hari terkecil, lalu orb
    terkecil (moon phase orb None dianggap 0 karena fase eksak)."""
    orb = 0.0 if m.astro.orb is None else abs(m.astro.orb)
    return (abs(m.day_gap), orb)


def build_signals(matches: list[Match]) -> list[dict]:
    """Agregasi match menjadi sinyal per proyeksi Fibonacci.

    Return list dict terurut tanggal: {date, tier, ratio, event, prioritas}.
    """
    per_fib: dict[int, list[Match]] = {}
    for m in matches:
        per_fib.setdefault(id(m.fib), []).append(m)

    sinyal: list[dict] = []
    for grup in per_fib.values():
        # Tinggi bila proyeksi dikonfirmasi moon phase (kategori terkuat, 64%);
        # representatif = moon phase terdekat. Selain itu Sedang dgn aspek
        # pengonfirmasi terdekat (biasanya aspek Moon).
        moon = [m for m in grup if m.astro.category == "moon_phase"]
        if moon:
            rep = min(moon, key=lambda m: abs(m.day_gap))
        else:
            rep = min(grup, key=_rep_key)
        tier = signal_tier(rep.astro.category)
        sinyal.append({
            "date": rep.match_date,
            "tier": tier,
            "ratio": rep.fib.ratio,
            "event": rep.astro.name,
            "prioritas": tier == "Tinggi",
        })
    sinyal.sort(key=lambda s: s["date"])
    return sinyal


def render_signal_chart(
    label: str,
    df,
    matches: list[Match],
    quality: TickerQuality,
    today: date,
    horizon_end: date,
    out_path: Path,
) -> None:
    """Gambar chart sinyal reversal Astronacci ke ``out_path``."""
    sinyal = build_signals(matches)
    n_tinggi = sum(1 for s in sinyal if s["tier"] == "Tinggi")
    n_sedang = len(sinyal) - n_tinggi

    # --- slice tampilan + perpanjang index ke depan sampai horizon ---
    latest = df.index[-1]
    start = latest - pd.Timedelta(days=_SHOW_DAYS)
    dfp = df[df.index >= start][["Open", "High", "Low", "Close"]].copy()
    if len(dfp) < 2:
        dfp = df[["Open", "High", "Low", "Close"]].copy()
    fut = pd.bdate_range(
        dfp.index[-1] + pd.Timedelta(days=1),
        pd.Timestamp(horizon_end) + pd.Timedelta(days=3),
    )
    if len(fut):
        dfp = pd.concat(
            [dfp, pd.DataFrame(index=fut, columns=dfp.columns, dtype=float)]
        )
    dfp.index.name = "Date"

    idx = dfp.index

    def _pos(d: date) -> int:
        return int(idx.get_indexer([pd.Timestamp(d)], method="nearest")[0])

    # --- garis vertikal sinyal ---
    vdates, vcolors, vwidths = [], [], []
    for s in sinyal:
        vdates.append(idx[_pos(s["date"])])
        warna = _WARNA_TINGGI if s["tier"] == "Tinggi" else _WARNA_SEDANG
        vcolors.append(warna)
        vwidths.append(2.2 if s["prioritas"] else 1.3)

    style = mpf.make_mpf_style(
        base_mpf_style="yahoo", gridstyle=":", gridcolor="#dddddd",
        rc={"axes.edgecolor": "#cccccc"},
    )
    kw = dict(
        type="candle", style=style, returnfig=True, figsize=(15, 8),
        ylabel="Harga (IDR)", datetime_format="%Y-%b-%d", xrotation=15,
        tight_layout=True, warn_too_much_data=10 ** 7,
    )
    if vdates:
        kw["vlines"] = dict(vlines=vdates, colors=vcolors,
                            linewidths=vwidths, linestyle="--", alpha=0.85)
    fig, axes = mpf.plot(dfp, **kw)
    ax = axes[0]
    trans = ax.get_xaxis_transform()  # x = data, y = fraksi sumbu

    # --- kotak anotasi, distagger vertikal supaya tak bertumpuk ---
    n = max(len(sinyal), 1)
    for k, s in enumerate(sinyal):
        pos = _pos(s["date"])
        y = 0.985 - k * (0.90 / n)
        warna = _WARNA_TINGGI if s["tier"] == "Tinggi" else _WARNA_SEDANG
        teks = (f"{pd.Timestamp(s['date']):%d %b}\n{s['event']}\n"
                f"fib {s['ratio']:g} | {s['tier']}")
        ax.annotate(
            teks, xy=(pos, y), xycoords=trans, ha="right", va="top",
            fontsize=7,
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=warna,
                      lw=1.3 if s["prioritas"] else 0.9, alpha=0.92),
        )

    judul = (f"{label} — sinyal reversal Astronacci "
             f"({n_tinggi} Tinggi / {n_sedang} Sedang)   "
             f"[merah=Tinggi, biru=Sedang; tebal=prioritas tinggi]")
    ax.set_title(judul, fontsize=11, loc="left")

    if not quality.ok:
        ax.annotate(
            f"⚠ Data belum lolos cek kualitas: {quality.reason}",
            (0.5, 0.02), xycoords="axes fraction", ha="center", va="bottom",
            fontsize=10, color="#c8321f",
            bbox=dict(boxstyle="round", fc="#fff3f0", ec="#c8321f", alpha=0.9),
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=110, bbox_inches="tight")
    plt.close(fig)
