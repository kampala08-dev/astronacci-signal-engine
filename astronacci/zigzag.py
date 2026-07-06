"""Deteksi pivot swing high/low dengan algoritma zigzag persentase.

Setara indikator zigzag standar di Pine Script:
- swing high memakai kolom ``High``, swing low memakai kolom ``Low``;
- sebuah extreme berjalan baru DIKONFIRMASI sebagai pivot setelah harga
  bergerak balik minimal ``deviation_pct`` persen dari extreme tersebut;
- extreme berjalan terakhir yang belum mengalami reversal TIDAK dimasukkan.

Hasilnya list ``Pivot`` terurut tanggal dengan kind berselang-seling H/L.
"""

from math import isnan

import numpy as np
import pandas as pd

from astronacci import config
from astronacci.models import Pivot


def adaptive_deviation(
    df: pd.DataFrame,
    k: float = config.ZIGZAG_ADAPTIVE_K,
    min_pct: float = config.ZIGZAG_DEVIATION_MIN,
    max_pct: float = config.ZIGZAG_DEVIATION_MAX,
) -> float:
    """Deviasi zigzag adaptif dari volatilitas harian emiten.

    deviasi = clamp(k x median((High-Low)/Close x 100), min_pct, max_pct)

    Indeks/saham tenang otomatis dapat deviasi kecil (sensitif), saham
    hiper-volatil dapat deviasi besar (bebas derau). Emiten illikuid yang
    range hariannya nol jatuh ke min_pct.
    """
    if df is None or df.empty:
        return min_pct
    rng = ((df["High"] - df["Low"]) / df["Close"] * 100.0).dropna()
    if rng.empty:
        return min_pct
    med = float(np.median(rng.to_numpy()))
    return round(min(max(k * med, min_pct), max_pct), 2)


def find_pivots(
    df: pd.DataFrame,
    deviation_pct: float = config.ZIGZAG_DEVIATION_PCT,
) -> list[Pivot]:
    """Cari pivot swing high/low pada DataFrame OHLC harian.

    Algoritma:
    - Mulai dengan arah belum diketahui; extreme high dan low berjalan
      di-track dari bar pertama. Arah pertama ditentukan oleh mana yang
      lebih dulu bergerak ``deviation_pct`` dari extreme lawannya (extreme
      lawan itulah pivot pertama yang terkonfirmasi).
    - Arah naik: running-max High terus diperbarui; saat Low bar sekarang
      <= running_max * (1 - deviation_pct/100), Pivot "H" dikonfirmasi pada
      tanggal/harga running-max, arah berbalik turun, dan running-min Low
      mulai di-track dari bar sekarang.
    - Arah turun: cermin dari arah naik (konfirmasi Pivot "L" saat High >=
      running_min * (1 + deviation_pct/100)).

    Index ``df`` diharapkan DatetimeIndex tz-naive; tanggal dikonversi ke
    ``datetime.date``. DataFrame kosong atau < 2 bar menghasilkan [].
    """
    if df is None or df.empty or len(df) < 2:
        return []

    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    dates = [pd.Timestamp(ts).date() for ts in df.index]

    up_factor = 1.0 + deviation_pct / 100.0    # ambang reversal naik
    down_factor = 1.0 - deviation_pct / 100.0  # ambang reversal turun

    pivots: list[Pivot] = []
    direction = 0  # 0 = belum diketahui, +1 = naik, -1 = turun

    # Seed extreme dari bar VALID pertama — bar dengan High/Low NaN di awal
    # akan meracuni run_max/run_min (semua perbandingan NaN bernilai False,
    # sehingga tidak ada pivot yang pernah terkonfirmasi).
    start = 0
    while start < len(dates) and (isnan(highs[start]) or isnan(lows[start])):
        start += 1
    if start >= len(dates) - 1:
        return []

    run_max = highs[start]
    run_max_date = dates[start]
    run_min = lows[start]
    run_min_date = dates[start]

    for i in range(start + 1, len(dates)):
        hi = highs[i]
        lo = lows[i]
        today = dates[i]
        if isnan(hi) or isnan(lo):
            # bar cacat (High/Low kosong) dilewati
            continue

        if direction == 0:
            # fase awal: track kedua extreme sekaligus
            if hi > run_max:
                run_max, run_max_date = hi, today
            if lo < run_min:
                run_min, run_min_date = lo, today

            trig_up = hi >= run_min * up_factor
            trig_down = lo <= run_max * down_factor
            if trig_up and trig_down:
                # bar rentang ekstrem memicu keduanya sekaligus (sangat
                # jarang): pilih arah dengan deviasi relatif terbesar
                # supaya deterministik.
                dev_up = hi / run_min - 1.0
                dev_down = 1.0 - lo / run_max
                if dev_up >= dev_down:
                    trig_down = False
                else:
                    trig_up = False

            if trig_up:
                # naik >= deviasi dari running-min -> pivot pertama "L"
                pivots.append(Pivot(date=run_min_date, price=float(run_min), kind="L"))
                direction = 1
                run_max, run_max_date = hi, today
            elif trig_down:
                # turun >= deviasi dari running-max -> pivot pertama "H"
                pivots.append(Pivot(date=run_max_date, price=float(run_max), kind="H"))
                direction = -1
                run_min, run_min_date = lo, today

        elif direction == 1:
            # arah naik: perbarui running-max lalu cek reversal turun
            if hi > run_max:
                run_max, run_max_date = hi, today
            if lo <= run_max * down_factor:
                pivots.append(Pivot(date=run_max_date, price=float(run_max), kind="H"))
                direction = -1
                run_min, run_min_date = lo, today

        else:
            # arah turun: perbarui running-min lalu cek reversal naik
            if lo < run_min:
                run_min, run_min_date = lo, today
            if hi >= run_min * up_factor:
                pivots.append(Pivot(date=run_min_date, price=float(run_min), kind="L"))
                direction = 1
                run_max, run_max_date = hi, today

    return pivots
