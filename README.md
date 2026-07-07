# Astronacci Signal Engine

Implementasi PRD_Astronacci_Signal_Engine.md v2.0 — kalender proyeksi tanggal
kemungkinan reversal untuk emiten IDX + IHSG, berdasarkan kombinasi kejadian
astrologi (moon phase, planet aspect) dan Fibonacci time projection, mengikuti
metodologi disertasi Goeyardi, Hady & Ghozali (2021).

## Instalasi

```
pip install -r requirements.txt
```

Butuh Python 3.11+. Ephemeris `de421.bsp` (~17 MB) di-download otomatis ke
`data/` saat pertama jalan (butuh koneksi internet, sekali saja).

## Cara pakai

**A. Analisis penuh + chart (rekomendasi)** — analisis seluruh watchlist +
IHSG, render satu chart PNG "sinyal reversal Astronacci" per emiten, dan tulis
kalender Excel gabungan:

```
python analyze_watchlist.py
```

Output: `output/charts/<EMITEN>.png` (satu per emiten + `IHSG.png`) dan
`output/astronacci_calendar_<tanggal>.xlsx`.

**B. Hanya kalender Excel** (tanpa chart):

```
python generate_calendar.py
```

Kalender = satu sheet "Kalender" gabungan semua emiten + IHSG (1 bulan ke
depan) + sheet "Cakupan Data" (status kualitas data per emiten + disclaimer).

Opsi (berlaku untuk kedua skrip):

| Flag | Arti | Default |
|-|-|-|
| `--watchlist PATH` | file daftar emiten (satu kode per baris) | `watchlist.txt` |
| `--horizon N` | rentang proyeksi (hari ke depan) | 31 |
| `--deviation PCT` | deviasi zigzag fixed (%) | **adaptif per emiten**: `clamp(2.5 × median range harian %, 5%, 12%)` — IHSG/big bank ~5%, saham volatil ~10-12% |

Refresh disarankan **mingguan**: bagian astrologi pasti, tapi proyeksi
Fibonacci berubah kalau swing point baru terbentuk.

## Cara membaca chart

Tiap chart "sinyal reversal Astronacci": candlestick harian + garis vertikal di
tanggal kemungkinan reversal.

- **Merah = Tinggi** (dikonfirmasi *moon phase*, 64% reversal JCI), **biru =
  Sedang** (hanya *planet aspect*, 53%); garis tebal = prioritas tinggi.
- Kotak anotasi = tanggal, event astrologi, rasio Fibonacci, dan tier.
- Judul memuat hitung `N Tinggi / M Sedang`. Satu sinyal = satu proyeksi
  Fibonacci yang dikonfirmasi minimal satu event astrologi (≤ 6 per emiten).

## Watchlist

`watchlist.txt` berisi kode emiten (tanpa `.JK`, otomatis ditambahkan).
IHSG (`^JKSE`) selalu ikut otomatis. Saat ini berisi **255 emiten** watchlist
bandarmology + big bank (BBCA, BMRI, BBRI, BBNI, BNLI, MEGA). Setelah
menambah emiten baru, jalankan dulu `python test_yfinance_idx.py
watchlist.txt` untuk memvalidasi ketersediaan datanya (langkah wajib PRD
section 7).

## Struktur

```
astronacci/
  config.py    konstanta keputusan PRD (rasio fib, orb, toleransi, dll.)
  models.py    dataclass pertukaran antar modul
  data.py      harga yfinance + cek kualitas data (PRD 5.1, 7)
  zigzag.py    pivot swing high/low (PRD 5.1)
  astro.py     kalender astrologi Skyfield/DE421, geocentric (PRD 5.2)
  fibtime.py   Fibonacci time projection dua-titik-swing (PRD 5.3)
  matcher.py   pencocokan ±2 hari + confidence tier (PRD 5.4)
  report.py    penulisan Excel (PRD 5.5, section 8)
  charts.py    render chart PNG "sinyal reversal Astronacci" (mplfinance)
analyze_watchlist.py   CLI: analisis penuh + chart per emiten + kalender
generate_calendar.py   CLI: hanya kalender Excel
test_yfinance_idx.py   validasi ketersediaan data (PRD 7.1)
tests/                 smoke test per modul
data/                  cache ephemeris de421.bsp (auto-download ~17MB)
output/charts/         hasil chart PNG per emiten
output/                hasil kalender Excel
```

## Cara membaca kalender

- 9 kolom pertama persis PRD section 8, plus kolom **Planet cepat**: baris
  aspect antar planet lambat murni (mis. Jupiter-Saturn) disembunyikan
  dengan filter "Planet cepat = YA" ter-apply — clear filter di Excel untuk
  melihat semuanya (datanya tidak dibuang, sesuai PRD section 6).
- **Jarak hari** = tanggal astrologi minus tanggal Fibonacci; positif
  berarti event astrologi jatuh setelah tanggal proyeksi Fibonacci.
- **Orb aktual** = deviasi minimum dari sudut exact pada puncak event:
  0.00 berarti aspek melewati titik exact; nilai > 0 berarti near-miss
  (mendekat lalu menjauh, misal karena retrograde station).
- Catatan "Moon phase juga match di window sama" pada baris aspect =
  kombinasi dua kategori signifikan disertasi di satu window proyeksi
  (moon phase adalah kategori terkuat, 64% reversal JCI).
- Baris bertanggal sebelum hari ini bisa muncul kalau proyeksi Fibonacci-nya
  jatuh hari ini/besok (window reversal mengangkangi hari ini) — diberi
  keterangan di kolom Catatan, tidak dibuang.

## Batasan penting (PRD section 2 — baca sebelum pakai)

- Signifikansi statistik acuan berasal dari data JCI & Gold **2008-2017**,
  belum tervalidasi ulang untuk kondisi IHSG 2026.
- Confidence tertinggi realistis **43-64%** (Astronacci = astrologi +
  Fibonacci). Ini **bukan sinyal deterministik** dan **tidak memprediksi
  arah** (bullish/bearish), hanya kemungkinan tanggal reversal.
- Rumus Fibonacci time projection adalah **rekonstruksi** dari praktik
  standar industri (Lampiran B PRD), bukan replikasi eksak disertasi. Di
  disertasi, Fibonacci hanya variabel biner (proyeksi ">3 atau tidak") untuk
  uji chi-square — tanpa rumus, titik swing, satuan waktu, atau daftar rasio.
  Metode dua-titik-swing dan rasio 0.618/0.886/1.0/1.13/1.618/2.618 (0.886 &
  1.13 dari harmonic pattern) adalah pilihan engine, bukan turunan paper.
- **Orb ±1°** (`config.ORB_DEG`) juga **pilihan engine** — disertasi tidak
  menetapkan nilai orb untuk deteksi aspek, hanya sudut exact (0/60/90/120/180°).
- Sekitar **30% kasus** kejadian harga besar terjadi signifikan sebelum/
  sesudah tanggal proyeksi Fibonacci (Babypips/Forexpedia).
- Pada tabel ringkasan akhir disertasi (Table 9 di versi Int. J. Economics
  and Business Research; Table 6 di versi Turkish J. Comp. Math. Edu.) label
  hasil moon phase & planet aspect Astronacci JCI tertulis "Not significant"
  meski p-value < 0.05 — kemungkinan typo dokumen asli; engine mengacu ke p-value.
- Kalender hanya berisi **tanggal**, tanpa harga/PRZ. Cross-check manual
  chart + PRZ harmonic scanner di TradingView tetap wajib.
- Tidak ada notifikasi otomatis apa pun — murni on-demand.

## Atribusi

"Astronacci" adalah metode dan merek dagang milik **Astronacci International,
LLC** (Gema Merdeka Goeyardi, pendiri — [astronacci.com](https://www.astronacci.com)).
Engine ini adalah **implementasi independen** dari metodologi yang
dipublikasikan di jurnal ilmiah oleh Goeyardi, Imam & Hady (2021), dibuat
untuk keperluan riset/edukasi pribadi — bukan produk resmi Astronacci
International dan tidak berafiliasi dengannya.

## Validasi data (dijalankan 2026-07-06)

Seluruh **249 emiten watchlist + IHSG** tervalidasi baik di yfinance (250/250
tercakup, data segar sampai 2026-07-03). Kasus pinggiran yang ditandai:
WBSA (IPO baru, riwayat pendek), DEFI & MDIA (illikuid, banyak hari
nol-volume), ELTY (penny stock ~23 IDR). Semua valid, bukan data cacat.

> Catatan: chart PDF gabungan dan kalender Excel di folder `output/` adalah
> hasil satu kali generate per tanggal — jalankan ulang `analyze_watchlist.py`
> untuk memperbarui (disarankan mingguan).
