"""Modul Astrology Calendar (PRD 5.2).

Membangun kalender event astrologi untuk rentang tanggal kalender WIB:
- Fase bulan (New moon / First quarter / Full moon / Last quarter) via
  skyfield.almanac.
- Aspek planet geosentris (conjunction/sextile/square/trine/opposition)
  untuk semua 36 pasangan unik dari 9 planet di config.ASPECT_BODIES
  (TANPA Moon — 36 x 5 sudut = 180 kemungkinan aspek, persis hitungan
  disertasi hal. 298), dengan orb maksimum config.ORB_DEG derajat.
- Deklinasi Bulan: maksimum utara, maksimum selatan, dan persilangan 0
  derajat ("3 possible moon declination", disertasi hal. 298) — faktor
  signifikan untuk Gold (52%, p=0.0076), TIDAK untuk JCI; matcher yang
  memfilter kategori ini per profil pasar.

Ephemeris JPL DE421 dimuat secara lazy (di-download otomatis ke
config.DATA_DIR saat pertama kali dipakai, ~17MB).
"""

from __future__ import annotations

import datetime as dt
from itertools import combinations
from zoneinfo import ZoneInfo

import numpy as np
from skyfield import almanac
from skyfield.api import Loader

from astronacci import config
from astronacci.models import AstroEvent

_WIB = ZoneInfo(config.TIMEZONE)

# Nama fase bulan sesuai indeks yang dikembalikan skyfield.almanac.moon_phases.
_MOON_PHASE_NAMES = {
    0: "New moon",
    1: "First quarter",
    2: "Full moon",
    3: "Last quarter",
}

# Benda luar yang di DE421 hanya tersedia sebagai barycenter.
_BARYCENTER_ONLY = {"jupiter", "saturn", "uranus", "neptune", "pluto"}

# Cache module-level (lazy): ephemeris dan timescale dimuat sekali saja,
# BUKAN saat import modul.
_EPH = None
_TS = None


def _load_ephemeris():
    """Muat ephemeris DE421 + timescale secara lazy dengan cache global.

    Direktori data dibuat dulu bila belum ada; file de421.bsp otomatis
    di-download oleh skyfield Loader saat pertama kali.
    """
    global _EPH, _TS
    if _EPH is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        loader = Loader(str(config.DATA_DIR))
        _TS = loader.timescale()
        _EPH = loader(config.EPHEMERIS_FILE)
    return _EPH, _TS


def _get_body(eph, name: str):
    """Ambil objek benda langit dari ephemeris.

    Planet luar memakai key "<nama> barycenter"; benda lain dicoba key
    langsung dengan fallback ke barycenter kalau tidak ada.
    """
    if name in _BARYCENTER_ONLY:
        return eph[f"{name} barycenter"]
    try:
        return eph[name]
    except KeyError:
        return eph[f"{name} barycenter"]


def _ecliptic_longitudes(eph, t, names: list[str]) -> dict[str, np.ndarray]:
    """Hitung ecliptic longitude apparent (derajat) tiap benda, geosentris.

    `t` boleh skyfield Time skalar maupun vektor; hasil selalu ndarray.
    """
    pengamat = eph["earth"].at(t)
    lons: dict[str, np.ndarray] = {}
    for name in names:
        # epoch=t -> frame ekliptika of-date (konvensi zodiak tropis astrologi),
        # bukan default J2000 yang longitude-nya bergeser ~0.37 derajat akibat
        # presesi (separasi antar pasangan praktis tidak berubah, tapi konvensi
        # ini penting kalau kelak posisi zodiak absolut ditampilkan).
        _, lon, _ = (
            pengamat.observe(_get_body(eph, name)).apparent().ecliptic_latlon(epoch=t)
        )
        lons[name] = np.atleast_1d(lon.degrees)
    return lons


def _separation(lon1: np.ndarray, lon2: np.ndarray) -> np.ndarray:
    """Selisih longitude dua benda, di-wrap ke rentang [0, 180] derajat."""
    return np.abs((lon1 - lon2 + 180.0) % 360.0 - 180.0)


def _contiguous_windows(mask: np.ndarray) -> list[tuple[int, int]]:
    """Cari window kontigu (indeks_awal, indeks_akhir inklusif) di mana mask True."""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    putus = np.flatnonzero(np.diff(idx) > 1)
    awal = np.concatenate(([0], putus + 1))
    akhir = np.concatenate((putus, [idx.size - 1]))
    return [(int(idx[a]), int(idx[b])) for a, b in zip(awal, akhir)]


def _refine_peak(eph, ts, d0: dt.date, b1: str, b2: str, angle: float,
                 jam_terbaik: float):
    """Perhalus waktu puncak aspek di sekitar sampel jam terbaik.

    Evaluasi ulang deviasi pada grid 1 menit dalam rentang +/- 1 jam
    (gerak Moon ~0.5 derajat/jam, jadi presisi menit sudah cukup).
    Mengembalikan (Time puncak, orb minimum dalam derajat).
    """
    jam_halus = jam_terbaik + np.linspace(-1.0, 1.0, 121)
    t_halus = ts.utc(d0.year, d0.month, d0.day, jam_halus)
    lons = _ecliptic_longitudes(eph, t_halus, [b1, b2])
    dev = np.abs(_separation(lons[b1], lons[b2]) - angle)
    j = int(np.argmin(dev))
    return t_halus[j], float(dev[j])


def _moon_phase_events(start: dt.date, end: dt.date) -> list[AstroEvent]:
    """Cari event fase bulan pada rentang [start, end] (tanggal WIB)."""
    eph, ts = _load_ephemeris()
    d0 = start - dt.timedelta(days=1)
    d1 = end + dt.timedelta(days=2)  # sampai akhir hari end+1
    t0 = ts.utc(d0.year, d0.month, d0.day)
    t1 = ts.utc(d1.year, d1.month, d1.day)
    times, phases = almanac.find_discrete(t0, t1, almanac.moon_phases(eph))

    events: list[AstroEvent] = []
    for t, phase in zip(times, phases):
        tanggal = t.astimezone(_WIB).date()
        if tanggal < start or tanggal > end:
            continue
        events.append(AstroEvent(
            date=tanggal,
            category="moon_phase",
            name=_MOON_PHASE_NAMES[int(phase)],
            orb=None,
            bodies=("sun", "moon"),
            is_fast=True,
        ))
    return events


def _moon_declination_deg(eph, t) -> np.ndarray:
    """Deklinasi apparent Bulan (derajat) geosentris pada Time `t`.

    Memakai ekuator of-date (epoch="date"), konsisten dengan konvensi
    of-date pada perhitungan longitude aspek.
    """
    pengamat = eph["earth"].at(t)
    _, dec, _ = pengamat.observe(eph["moon"]).apparent().radec("date")
    return np.atleast_1d(dec.degrees)


def _moon_declination_events(start: dt.date, end: dt.date) -> list[AstroEvent]:
    """Event deklinasi Bulan pada rentang [start, end] (tanggal WIB).

    Tiga jenis sesuai "3 possible moon declination" (Pesavento via
    disertasi): maksimum utara, maksimum selatan, dan persilangan 0 derajat
    (pindah belahan langit, arah dicantumkan di nama). Siklus deklinasi
    ~27.3 hari -> sekitar 4 event per bulan.

    Deteksi pada grid 1 jam, lalu waktu puncak/persilangan diperhalus ke
    presisi menit (deklinasi Bulan bergerak <0.3 derajat/jam).
    """
    eph, ts = _load_ephemeris()
    d0 = start - dt.timedelta(days=1)
    d1 = end + dt.timedelta(days=2)  # grid menutup seluruh hari end+1
    n_jam = (d1 - d0).days * 24
    jam = np.arange(n_jam + 1)
    t = ts.utc(d0.year, d0.month, d0.day, jam)
    dec = _moon_declination_deg(eph, t)

    def _refine(jam_tengah: float, pilih) -> dt.date:
        """Evaluasi ulang deklinasi pada grid 1 menit +-1 jam, kembalikan
        tanggal WIB pada indeks pilihan (argmax/argmin/argmin-abs)."""
        jam_halus = jam_tengah + np.linspace(-1.0, 1.0, 121)
        t_halus = ts.utc(d0.year, d0.month, d0.day, jam_halus)
        dec_halus = _moon_declination_deg(eph, t_halus)
        return t_halus[int(pilih(dec_halus))].astimezone(_WIB).date()

    events: list[AstroEvent] = []

    # Ekstrem lokal: tanda selisih berubah +->- (maks utara) / -->+ (maks
    # selatan). Grid 1 jam cukup rapat sehingga selisih nol praktis tak ada.
    tanda = np.sign(np.diff(dec))
    for i in range(1, len(tanda)):
        if tanda[i - 1] > 0 and tanda[i] < 0:
            nama = "Moon max north declination"
            tanggal = _refine(float(jam[i]), np.argmax)
        elif tanda[i - 1] < 0 and tanda[i] > 0:
            nama = "Moon max south declination"
            tanggal = _refine(float(jam[i]), np.argmin)
        else:
            continue
        if start <= tanggal <= end:
            events.append(AstroEvent(
                date=tanggal,
                category="moon_declination",
                name=nama,
                orb=None,
                bodies=("moon",),
                is_fast=True,
            ))

    # Persilangan 0 derajat: tanda deklinasi berubah antar sampel.
    for i in range(len(dec) - 1):
        if dec[i] == 0.0 or np.sign(dec[i]) == np.sign(dec[i + 1]):
            continue
        arah = "northward" if dec[i + 1] > dec[i] else "southward"
        tanggal = _refine(float(jam[i]) + 0.5, lambda d: np.argmin(np.abs(d)))
        if start <= tanggal <= end:
            events.append(AstroEvent(
                date=tanggal,
                category="moon_declination",
                name=f"Moon declination 0 ({arah})",
                orb=None,
                bodies=("moon",),
                is_fast=True,
            ))

    return events


def _aspect_events(start: dt.date, end: dt.date) -> list[AstroEvent]:
    """Deteksi aspek geosentris semua pasangan planet pada [start, end] WIB.

    Longitude 9 planet (tanpa Moon, config.ASPECT_BODIES) dihitung sekali
    pada grid 1 jam meliputi [start-1, end+1] (UTC), lalu deteksi window
    |separation - sudut| <= orb dilakukan murni dengan numpy. Tiap window
    kontigu = satu event dengan waktu puncak (deviasi minimum) yang
    diperhalus ke presisi menit.
    """
    eph, ts = _load_ephemeris()
    d0 = start - dt.timedelta(days=1)
    d1 = end + dt.timedelta(days=2)  # grid menutup seluruh hari end+1
    n_jam = (d1 - d0).days * 24
    jam = np.arange(n_jam + 1)
    t = ts.utc(d0.year, d0.month, d0.day, jam)
    lons = _ecliptic_longitudes(eph, t, config.ASPECT_BODIES)

    events: list[AstroEvent] = []
    for b1, b2 in combinations(config.ASPECT_BODIES, 2):
        sep = _separation(lons[b1], lons[b2])
        for angle, aspect_name in config.ASPECTS.items():
            dev = np.abs(sep - float(angle))
            for i0, i1 in _contiguous_windows(dev <= config.ORB_DEG):
                i_best = i0 + int(np.argmin(dev[i0:i1 + 1]))
                t_puncak, orb = _refine_peak(
                    eph, ts, d0, b1, b2, float(angle), float(jam[i_best]))
                tanggal = t_puncak.astimezone(_WIB).date()
                if tanggal < start or tanggal > end:
                    continue
                events.append(AstroEvent(
                    date=tanggal,
                    category="aspect",
                    name=f"{b1.capitalize()}-{b2.capitalize()} {aspect_name}",
                    orb=round(orb, 2),
                    bodies=(b1, b2),
                    is_fast=b1 in config.FAST_BODIES and b2 in config.FAST_BODIES,
                ))
    return events


def build_calendar(start: dt.date, end: dt.date) -> list[AstroEvent]:
    """Bangun kalender astrologi untuk rentang tanggal WIB [start, end] inklusif.

    Menggabungkan event fase bulan, deklinasi Bulan, dan aspek planet
    geosentris, tanpa duplikat, terurut berdasarkan (date, category, name).
    Kalender memuat SEMUA kategori; pemfilteran kategori signifikan per
    pasar (IDX vs GOLD) dilakukan matcher lewat config.MARKET_PROFILES.
    """
    if start > end:
        return []
    events = (
        _moon_phase_events(start, end)
        + _moon_declination_events(start, end)
        + _aspect_events(start, end)
    )
    unik = list(dict.fromkeys(events))  # buang duplikat identik, jaga urutan
    unik.sort(key=lambda e: (e.date, e.category, e.name))
    return unik


if __name__ == "__main__":
    # Smoke test: python -m astronacci.astro
    from collections import Counter

    awal = dt.date(2026, 7, 6)
    akhir = dt.date(2026, 8, 8)
    kalender = build_calendar(awal, akhir)

    jumlah = Counter(e.category for e in kalender)
    print(f"Total event {awal} s/d {akhir}: {len(kalender)}")
    for kategori, n in sorted(jumlah.items()):
        print(f"  {kategori}: {n}")

    aspek_moon = [e for e in kalender
                  if e.category == "aspect" and "moon" in e.bodies]
    print(f"  aspek melibatkan Moon: {len(aspek_moon)} (harus 0 — Moon "
          "dikeluarkan dari deteksi aspek sesuai disertasi)")

    print("\nFase bulan:")
    for e in kalender:
        if e.category == "moon_phase":
            print(f"  {e.date} {e.name}")

    print("\nDeklinasi Bulan (profil GOLD):")
    for e in kalender:
        if e.category == "moon_declination":
            print(f"  {e.date} {e.name}")

    print("\n15 event pertama:")
    for e in kalender[:15]:
        print(f"  {e.date} [{e.category}] {e.name} orb={e.orb} fast={e.is_fast}")
