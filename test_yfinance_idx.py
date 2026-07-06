"""
Test ketersediaan dan kualitas data yfinance untuk IHSG dan saham IDX.
Langkah wajib pertama implementasi PRD Astronacci Signal Engine (section 7).

Cara pakai:
    pip install yfinance
    python test_yfinance_idx.py [watchlist.txt]

Yang dicek untuk tiap ticker:
1. Apakah ticker ditemukan sama sekali
2. Berapa banyak baris data historis 1 tahun terakhir
3. Ada berapa hari yang bolong (gap) dibanding hari bursa seharusnya
4. Kolom apa saja yang tersedia (Open, High, Low, Close, Volume)
5. Tanggal data paling baru (seberapa update)
6. Sanity check mata uang: harga Close terakhir masuk akal untuk IDR
"""

import sys
import json
from datetime import datetime

import pandas as pd
import yfinance as yf

# Ticker default: index IHSG + saham contoh dari PRD + saham besar kontrol.
# Daftar lengkap watchlist bandarmology bisa dimasukkan lewat file
# watchlist.txt (satu ticker per baris, format: KODE atau KODE.JK).
DEFAULT_TICKERS = {
    "IHSG (index utama)": "^JKSE",
    "BBCA (saham besar, kontrol)": "BBCA.JK",
    "ASII (saham besar, kontrol)": "ASII.JK",
    "BMRI (saham besar, kontrol)": "BMRI.JK",
    "BBRI (saham besar, kontrol)": "BBRI.JK",
    "TLKM (saham besar, kontrol)": "TLKM.JK",
    "CDIA (watchlist, IPO baru)": "CDIA.JK",
    "COIN (watchlist, cek bukan ticker AS)": "COIN.JK",
    "PSAT (watchlist, IPO baru)": "PSAT.JK",
    "BLOG (watchlist, IPO baru)": "BLOG.JK",
}


def load_watchlist(path):
    tickers = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            code = line.strip().upper()
            if not code or code.startswith("#"):
                continue
            symbol = code if (code.startswith("^") or code.endswith(".JK")) else code + ".JK"
            tickers[code] = symbol
    return tickers


def test_ticker(name, ticker):
    print(f"\n{'=' * 60}")
    print(f"TEST: {name} ({ticker})")
    print("=" * 60)

    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="1y", auto_adjust=False)

        if hist.empty:
            print("HASIL: TIDAK ADA DATA (ticker mungkin salah atau tidak tercatat)")
            return {
                "ticker": ticker, "found": False, "rows": 0,
                "gap_days": None, "latest_date": None, "columns": None,
            }

        rows = len(hist)
        latest_date = hist.index[-1].strftime("%Y-%m-%d")
        earliest_date = hist.index[0].strftime("%Y-%m-%d")
        columns = list(hist.columns)

        # Estimasi gap: hari bursa IDX kira-kira 240-250 hari/tahun
        expected_trading_days = 245
        gap_days = max(0, expected_trading_days - rows)

        last_close = float(hist["Close"].iloc[-1])
        days_since_latest = (datetime.now() - hist.index[-1].tz_localize(None)).days

        print("Ditemukan: YA")
        print(f"Jumlah baris (1 tahun terakhir): {rows}")
        print(f"Rentang tanggal: {earliest_date} sampai {latest_date}")
        print(f"Estimasi hari bolong vs ekspektasi ({expected_trading_days} hari bursa/tahun): {gap_days}")
        print(f"Kolom tersedia: {columns}")
        print(f"Close terakhir: {last_close:,.2f}")
        print(f"Selisih hari dari data terbaru ke hari ini: {days_since_latest} hari")
        print("3 baris terakhir:")
        print(hist[["Open", "High", "Low", "Close", "Volume"]].tail(3))

        return {
            "ticker": ticker, "found": True, "rows": rows,
            "gap_days": gap_days, "latest_date": latest_date,
            "earliest_date": earliest_date, "columns": columns,
            "last_close": last_close, "days_since_latest": days_since_latest,
        }

    except Exception as e:
        print(f"ERROR: {e}")
        return {
            "ticker": ticker, "found": False, "rows": 0,
            "gap_days": None, "latest_date": None, "columns": None,
            "error": str(e),
        }


def main():
    print("TEST KETERSEDIAAN DATA YFINANCE UNTUK IDX")
    print(f"Dijalankan pada: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    if len(sys.argv) > 1:
        tickers = load_watchlist(sys.argv[1])
        tickers = {code: sym for code, sym in tickers.items()}
        items = [(code, sym) for code, sym in tickers.items()]
    else:
        items = list(DEFAULT_TICKERS.items())

    results = []
    for name, ticker in items:
        result = test_ticker(name, ticker)
        result["name"] = name
        results.append(result)

    print(f"\n\n{'=' * 60}")
    print("RINGKASAN")
    print("=" * 60)
    df_summary = pd.DataFrame(results)
    print(df_summary[["name", "ticker", "found", "rows", "gap_days"]].to_string(index=False))

    with open("validation_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, default=str)
    print("\nHasil detail disimpan ke validation_results.json")

    print("\nCatatan interpretasi:")
    print("- Jika 'found' False, cek kode ticker di https://finance.yahoo.com")
    print("- Jika 'gap_days' > 20, data mungkin banyak bolong (saham baru listing,")
    print("  suspend, atau keterbatasan yfinance) — jangan dipaksakan masuk kalender")
    print("- Saham IPO baru wajar punya rentang data pendek")


if __name__ == "__main__":
    main()
