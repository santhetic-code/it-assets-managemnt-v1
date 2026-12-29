"""
Data Mock Modul Jadwal Maintenance ITAM Pro (Tahap 10).
Melebur jadwal fisik (PC/Printer/Server) dan perangkat lunak (Backup Database)
ke dalam satu ekosistem terpadu menggunakan recurrence engine.
"""

from copy import deepcopy
from datetime import date, datetime
from typing import Any

from itam_pro.services.mock.master_data import MASTER_LOKASI
from itam_pro.services.mock.seed import MOCK_ASSETS, normalize_mock_location
from itam_pro.services.recurrence import (
    add_interval_clamped,
    next_due,
    parse_date_flexible,
)

_BULAN_SHORT_ID = [
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Mei",
    "Jun",
    "Jul",
    "Agu",
    "Sep",
    "Okt",
    "Nov",
    "Des",
]


def format_date_short_id(iso_str: str | None) -> str:
    """Format '2026-11-07' -> '07 Nov 2026' sesuai Artboard 13 & 14."""
    d = parse_date_flexible(iso_str)
    if d is None:
        return iso_str or "—"
    return f"{d.day:02d} {_BULAN_SHORT_ID[d.month]} {d.year}"


MAINTENANCE_TEMPLATES: dict[str, dict[str, Any]] = {
    "PC": {
        "nama": "PC",
        "kategori": "PC",
        "objek_tipe": "kelompok",
        "kegiatan": "Pembersihan debu internal & ganti thermal paste",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "pelaksana_tipe": "Internal",
        "pelaksana_nama": "Ridho",
        "checklist": [
            "Bersihkan kipas & heatsink",
            "Cek suhu CPU",
            "Rapikan kabel",
        ],
    },
    "Server": {
        "nama": "Server",
        "kategori": "Server",
        "objek_tipe": "aset",
        "kegiatan": "Pembersihan debu heatsink & ganti thermal paste",
        "jenis": "Preventif",
        "interval_nilai": 1,
        "interval_satuan": "bulan",
        "pelaksana_tipe": "Internal",
        "pelaksana_nama": "Surya",
        "checklist": [
            "Bersihkan filter debu",
            "Cek SMART disk",
            "Verifikasi snapshot VM",
        ],
    },
    "UPS": {
        "nama": "UPS",
        "kategori": "UPS",
        "objek_tipe": "aset",
        "kegiatan": "Cek voltase aki & kalibrasi beban",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "pelaksana_tipe": "Internal",
        "pelaksana_nama": "Ridho",
        "checklist": [
            "Ukur voltase baterai",
            "Uji beban backup",
            "Kencangkan terminal aki",
        ],
    },
    "AC": {
        "nama": "AC",
        "kategori": "AC",
        "objek_tipe": "kelompok",
        "kegiatan": "Cuci AC (cleaning)",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "pelaksana_tipe": "Vendor",
        "pelaksana_nama": "Teknisi AC",
        "checklist": [
            "Cuci indoor",
            "Cuci outdoor",
            "Cek freon / tekanan",
            "Cek saluran pembuangan",
        ],
    },
    "Genset": {
        "nama": "Genset",
        "kategori": "Genset",
        "objek_tipe": "aset",
        "kegiatan": "Pemanasan mesin, cek solar, oli & aki Krisbow KRPI80",
        "jenis": "Inspeksi",
        "interval_nilai": 1,
        "interval_satuan": "bulan",
        "interval_pemakaian": 250,
        "pelaksana_tipe": "Internal",
        "pelaksana_nama": "Surya",
        "checklist": [
            "Cek level oli & solar",
            "Cek tegangan aki starter",
            "Pemanasan 15 menit",
        ],
    },
    "Jaringan": {
        "nama": "Jaringan",
        "kategori": "Jaringan",
        "objek_tipe": "aset",
        "kegiatan": "Backup konfigurasi MikroTik & cek firmware",
        "jenis": "Preventif",
        "interval_nilai": 1,
        "interval_satuan": "bulan",
        "pelaksana_tipe": "Internal",
        "pelaksana_nama": "Surya",
        "checklist": [
            "Export konfigurasi RouterOS",
            "Cek suhu & port switch",
        ],
    },
    "Kendaraan": {
        "nama": "Kendaraan",
        "kategori": "Kendaraan",
        "objek_tipe": "aset",
        "kegiatan": "Servis berkala & ganti oli mesin",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "interval_pemakaian": 5000,
        "pelaksana_tipe": "Vendor",
        "pelaksana_nama": "Bengkel Resmi",
        "checklist": [
            "Ganti oli mesin",
            "Cek rem & ban",
            "Cek lampu & kelistrikan",
        ],
    },
    "Kustom": {
        "nama": "Kustom",
        "kategori": "Fasilitas",
        "objek_tipe": "lokasi",
        "kegiatan": "",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "pelaksana_tipe": "Internal",
        "pelaksana_nama": "Ridho",
        "checklist": [
            "Inspeksi fisik umum",
            "Uji fungsi operasional",
        ],
    },
}

MASTER_ROOMS_BY_LOCATION: dict[str, list[str]] = {
    "Blok 12": [],
    "Blok 13": [],
    "Blok 14": [],
    "Ruko Konter": [],
}

MAINTENANCE_CATEGORY_TO_ASSET_CATEGORIES: dict[str, tuple[str, ...]] = {
    "PC & Server": ("Komputer", "PC", "Server", "Laptop"),
    "PC": ("Komputer", "PC", "Laptop"),
    "Server": ("Server",),
    "UPS": ("UPS",),
    "AC": ("AC",),
    "Jaringan": ("Jaringan", "Router", "Switch", "Router/Switch", "Access Point"),
    "Kendaraan": ("Kendaraan", "Mobil", "Motor"),
    "CCTV": ("CCTV",),
    "Fasilitas": ("Furnitur", "Meja", "Kursi", "Lemari", "Lainnya", "Aset lain"),
    "Genset": ("Genset",),
}


def normalize_mock_maintenance_category(asset_kategori: str, nama_aset: str = "") -> str:
    """Memetakan kategori aset dari MOCK_ASSETS ke kategori tab halaman Maintenance."""
    kat_low = (asset_kategori or "").strip().lower()
    nama_low = (nama_aset or "").strip().lower()
    if kat_low == "genset" or "genset" in nama_low:
        return "Genset"
    if kat_low in ("komputer", "pc", "server", "laptop"):
        return "PC & Server"
    if kat_low == "ups":
        return "UPS"
    if kat_low == "ac":
        return "AC"
    if kat_low in ("kendaraan", "mobil", "motor"):
        return "Kendaraan"
    if kat_low in ("jaringan", "router", "switch", "router/switch", "access point"):
        return "Jaringan"
    if kat_low == "cctv":
        return "CCTV"
    return "Fasilitas"


def match_mock_maintenance_category(
    asset_kategori: str,
    target_category: str,
    nama_aset: str = "",
) -> bool:
    """Memeriksa apakah aset cocok dengan kategori Maintenance tertentu."""
    target_clean = (target_category or "").strip()
    if not target_clean or target_clean.lower() in ("semua", "all"):
        return True
    kat_low = (asset_kategori or "").strip().lower()
    target_low = target_clean.lower()
    if kat_low == target_low:
        return True
    if target_low == "genset":
        return kat_low == "genset" or "genset" in (nama_aset or "").strip().lower()
    for map_key, allowed in MAINTENANCE_CATEGORY_TO_ASSET_CATEGORIES.items():
        if map_key.lower() == target_low:
            return kat_low in {c.lower() for c in allowed}
    return normalize_mock_maintenance_category(asset_kategori, nama_aset).lower() == target_low


def _normalize_maintenance_location_key(raw: str) -> str:
    cleaned = normalize_mock_location(raw)
    low = cleaned.lower()
    alias_map = {
        "kantor blok 12": "Blok 12",
        "mess blok 12": "Blok 12",
        "mess (mess blok 12)": "Blok 12",
        "office 437 (office blok 12)": "Blok 12",
        "kantor blok 13": "Blok 13",
        "white house (office blok 13)": "Blok 13",
        "kantor blok 14": "Blok 14",
        "head office (blok 14)": "Blok 14",
        "head office (office blok 14)": "Blok 14",
        "ruko rinjani": "Ruko Konter",
        "konter (ruko rinjani)": "Ruko Konter",
    }
    return alias_map.get(low, cleaned)


def get_mock_maintenance_assets_catalog(
    kategori: str = "",
    lokasi: str = "",
    ruangan: str = "",
) -> dict[str, Any]:
    """Ambil katalog aset & jumlah unit nyata langsung dari MOCK_ASSETS (tanpa data terpisah)."""
    asset_counts: dict[str, int] = {
        "PC & Server": 0,
        "UPS": 0,
        "AC": 0,
        "Genset": 0,
        "Jaringan": 0,
        "CCTV": 0,
        "Kendaraan": 0,
        "Fasilitas": 0,
    }
    locations_ordered: list[str] = list(MASTER_LOKASI)
    rooms_by_location: dict[str, list[str]] = {loc: [] for loc in MASTER_LOKASI}
    all_items: list[dict[str, Any]] = []

    for a in MOCK_ASSETS:
        aid = str(a.get("id_aset") or "").strip()
        if not aid:
            continue
        nama = str(a.get("nama_aset") or "").strip()
        kat = str(a.get("kategori") or "").strip()
        attrs = a.get("attributes") or {}
        loc_disp = normalize_mock_location(a.get("lokasi"))
        if loc_disp and loc_disp not in locations_ordered:
            locations_ordered.append(loc_disp)
        if loc_disp and loc_disp not in rooms_by_location:
            rooms_by_location[loc_disp] = []

        ruangan_raw = str(attrs.get("ruangan") or a.get("ruangan") or "").strip()
        ruangan_clean = "" if ruangan_raw in ("-", "—") else ruangan_raw
        if loc_disp and ruangan_clean and ruangan_clean not in rooms_by_location[loc_disp]:
            rooms_by_location[loc_disp].append(ruangan_clean)

        maint_cat = normalize_mock_maintenance_category(kat, nama)
        asset_counts[maint_cat] = asset_counts.get(maint_cat, 0) + 1

        plat_raw = str(attrs.get("plat_nomor") or attrs.get("nomor_polisi") or "").strip()
        plat = "" if plat_raw in ("-", "—") else plat_raw
        merk_raw = str(attrs.get("merk") or a.get("merek") or "").strip()
        merk = "" if merk_raw in ("-", "—") else merk_raw

        all_items.append(
            {
                "id_aset": aid,
                "nama_aset": nama,
                "kategori": kat,
                "maintenance_category": maint_cat,
                "lokasi": loc_disp,
                "ruangan": ruangan_clean,
                "merk": merk,
                "plat_nomor": plat,
                "status": str(a.get("status") or "").strip(),
            }
        )

    all_items.sort(key=lambda x: x["id_aset"])
    for loc_key in rooms_by_location:
        rooms_by_location[loc_key].sort(key=str.lower)

    filtered = list(all_items)
    kat_clean = (kategori or "").strip()
    if kat_clean and kat_clean.lower() not in ("semua", "all"):
        filtered = [
            it
            for it in filtered
            if match_mock_maintenance_category(it["kategori"], kat_clean, it["nama_aset"])
        ]

    lok_clean = (lokasi or "").strip()
    if lok_clean and lok_clean.lower() not in ("semua", "all", "semua lokasi"):
        lok_target = _normalize_maintenance_location_key(lok_clean).lower()
        filtered = [
            it
            for it in filtered
            if _normalize_maintenance_location_key(it["lokasi"]).lower() == lok_target
        ]

    rng_clean = (ruangan or "").strip()
    if rng_clean and rng_clean.lower() not in ("semua", "all", "semua ruangan"):
        rng_low = rng_clean.lower()
        filtered = [it for it in filtered if (it["ruangan"] or "").strip().lower() == rng_low]

    return {
        "items": filtered,
        "matched_count": len(filtered),
        "asset_counts": asset_counts,
        "ac_count": asset_counts.get("AC", 0),
        "kendaraan_count": asset_counts.get("Kendaraan", 0),
        "locations": locations_ordered,
        "rooms_by_location": rooms_by_location,
    }


MOCK_REPAIR_TICKETS: list[dict[str, Any]] = []

_ARTBOARD_13_EXTRA_PLANS: list[dict[str, Any]] = [
    {
        "id": "MP-GNS-01",
        "objek_tipe": "aset",
        "objek_asset_id": "GNS-001",
        "objek_teks": "GNS-001 · Genset Krisbow KRPI80",
        "kategori_chip": "Genset",
        "lokasi": "Blok 14",
        "ruangan": "Power House",
        "jumlah_unit": 1,
        "unit_list": ["GNS-001"],
        "jenis": "Inspeksi",
        "kegiatan": "Pemanasan mesin, cek solar, oli & uji beban ATS",
        "frekuensi": "Bulanan",
        "interval_nilai": 1,
        "interval_satuan": "bulan",
        "interval_pemakaian": 250,
        "last_meter": 180,
        "current_meter": 215,
        "hitung_dari": "tanggal_selesai",
        "terakhir_dilakukan": "2026-10-25",
        "terakhir_hasil": "Tegangan 220V/380V stabil, sisa 35 jam pakai",
        "jadwal_berikutnya": "2026-11-25",
        "pelaksana_tipe": "Internal",
        "pic": "Surya",
        "checklist": [
            "Cek level oli & solar",
            "Cek tegangan aki starter",
            "Pemanasan 15 menit",
        ],
        "catatan": "Sisa 35 jam menuju servis 250 jam",
    },
]

def _infer_category_chip(plan: dict[str, Any]) -> str:
    explicit = str(plan.get("kategori_chip") or "").strip()
    if explicit:
        return explicit
    aid = str(plan.get("objek_asset_id") or "").upper()
    teks = str(plan.get("objek_teks") or "").upper()
    if aid.startswith(("PC-", "SRV-", "LPT-")) or "SERVER" in teks or "DATABASE" in teks:
        return "PC & Server"
    if aid.startswith("UPS-") or "UPS" in teks:
        return "UPS"
    if "AC " in teks or teks.startswith("AC"):
        return "AC"
    if aid.startswith("GNS-") or "GENSET" in teks:
        return "Genset"
    if aid.startswith(("RTR-", "NET-")) or "MIKROTIK" in teks:
        return "Jaringan"
    if aid.startswith("KND-") or "MOBIL" in teks or "MOTOR" in teks:
        return "Kendaraan"
    return "Fasilitas"

# 12 Mock Jadwal Sesuai Referensi UI
MOCK_MAINTENANCE_PLANS: list[dict[str, Any]] = [
    {
        "id": "MP-001",
        "objek_asset_id": "UPS-0004",
        "objek_teks": "",
        "kegiatan": "Cek kondisi baterai & beban",
        "jenis": "Pengecekan rutin",
        "frekuensi": "3 bulan",
        "terakhir_dilakukan": "2026-07-12",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-10-12",
        "pic": "Ridho",
        "catatan": "",
    },
    {
        "id": "MP-002",
        "objek_asset_id": "UPS-0011",
        "objek_teks": "",
        "kegiatan": "Ganti baterai (usia > 3 tahun)",
        "jenis": "Ganti baterai",
        "frekuensi": "Sekali",
        "terakhir_dilakukan": "",
        "terakhir_hasil": "",
        "jadwal_berikutnya": "2026-10-26",
        "pic": "Surya",
        "catatan": "",
    },
    {
        "id": "MP-003",
        "objek_asset_id": "",
        "objek_teks": "Database Produksi",
        "kegiatan": "Backup & uji restore",
        "jenis": "Backup",
        "frekuensi": "Mingguan",
        "terakhir_dilakukan": "2026-10-18",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-10-25",
        "pic": "Surya",
        "catatan": "",
    },
    {
        "id": "MP-004",
        "objek_asset_id": "PC-0003",
        "objek_teks": "",
        "kegiatan": "Cek & bersihkan debu",
        "jenis": "Pengecekan rutin",
        "frekuensi": "6 bulan",
        "terakhir_dilakukan": "2026-05-03",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-11-03",
        "pic": "Ridho",
        "catatan": "",
    },
    {
        "id": "MP-005",
        "objek_asset_id": "",
        "objek_teks": "Printer Blok 14",
        "kegiatan": "Cek toner & head",
        "jenis": "Pengecekan rutin",
        "frekuensi": "Bulanan",
        "terakhir_dilakukan": "2026-10-05",
        "terakhir_hasil": "Perlu tindak lanjut",
        "jadwal_berikutnya": "2026-11-05",
        "pic": "Ridho",
        "catatan": "",
    },
    {
        "id": "MP-006",
        "objek_asset_id": "SRV-0001",
        "objek_teks": "",
        "kegiatan": "Update OS & patch keamanan",
        "jenis": "Servis",
        "frekuensi": "3 bulan",
        "terakhir_dilakukan": "2026-08-20",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-11-20",
        "pic": "Surya",
        "catatan": "",
    },
    {
        "id": "MP-007",
        "objek_asset_id": "SRV-0002",
        "objek_teks": "",
        "kegiatan": "Cek disk & log monitoring",
        "jenis": "Pengecekan rutin",
        "frekuensi": "Bulanan",
        "terakhir_dilakukan": "2026-10-01",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-11-01",
        "pic": "Surya",
        "catatan": "",
    },
    {
        "id": "MP-008",
        "objek_asset_id": "PC-0002",
        "objek_teks": "",
        "kegiatan": "Cek thermal pasta & fan cooler",
        "jenis": "Pengecekan rutin",
        "frekuensi": "6 bulan",
        "terakhir_dilakukan": "2026-05-15",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-11-15",
        "pic": "Ridho",
        "catatan": "",
    },
    {
        "id": "MP-009",
        "objek_asset_id": "",
        "objek_teks": "Server Backup Synology NAS",
        "kegiatan": "Uji integritas RAID & disk scrub",
        "jenis": "Pengecekan rutin",
        "frekuensi": "Bulanan",
        "terakhir_dilakukan": "2026-10-02",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-11-02",
        "pic": "Surya",
        "catatan": "",
    },
    {
        "id": "MP-010",
        "objek_asset_id": "RTR-0001",
        "objek_teks": "",
        "kegiatan": "Backup konfigurasi MikroTik & cek firmware",
        "jenis": "Backup",
        "frekuensi": "Bulanan",
        "terakhir_dilakukan": "2026-09-28",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-10-28",
        "pic": "Surya",
        "catatan": "",
    },
    {
        "id": "MP-011",
        "objek_asset_id": "UPS-001",
        "objek_teks": "",
        "kegiatan": "Kalibrasi sensor & uji discharge baterai",
        "jenis": "Servis",
        "frekuensi": "Tahunan",
        "terakhir_dilakukan": "2025-11-10",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-11-10",
        "pic": "Ridho",
        "catatan": "",
    },
    {
        "id": "MP-012",
        "objek_asset_id": "",
        "objek_teks": "Printer EPSON L3110 HRD",
        "kegiatan": "Pembersihan waste ink pad & printhead",
        "jenis": "Servis",
        "frekuensi": "6 bulan",
        "terakhir_dilakukan": "2026-04-14",
        "terakhir_hasil": "Normal",
        "jadwal_berikutnya": "2026-10-14",
        "pic": "Ridho",
        "catatan": "",
    },
]

for _ep in _ARTBOARD_13_EXTRA_PLANS:
    if not any(p["id"] == _ep["id"] for p in MOCK_MAINTENANCE_PLANS):
        MOCK_MAINTENANCE_PLANS.insert(0, _ep)

MOCK_MAINTENANCE_LOGS: list[dict[str, Any]] = [
    {
        "id": "MLOG-001",
        "plan_id": "MP-001",
        "objek_asset_id": "UPS-0004",
        "objek_display": "UPS-0004 · UPS Server 1",
        "kegiatan": "Cek kondisi baterai & beban",
        "tanggal_selesai": "2026-07-12",
        "dikerjakan_oleh": "Ridho",
        "hasil": "Normal",
        "catatan": "Tegangan aki masih optimal 13.6V, load 64%.",
    },
    {
        "id": "MLOG-002",
        "plan_id": "MP-003",
        "objek_asset_id": "",
        "objek_display": "Database Produksi",
        "kegiatan": "Backup & uji restore",
        "tanggal_selesai": "2026-10-18",
        "dikerjakan_oleh": "Surya",
        "hasil": "Normal",
        "catatan": "Dump PostgreSQL 42 GB sukses, uji restore di staging berjalan lancar.",
    },
    {
        "id": "MLOG-003",
        "plan_id": "MP-005",
        "objek_asset_id": "",
        "objek_display": "Printer Blok 14",
        "kegiatan": "Cek toner & head",
        "tanggal_selesai": "2026-10-05",
        "dikerjakan_oleh": "Ridho",
        "hasil": "Perlu tindak lanjut",
        "catatan": "Roller penarik kertas agak aus, sering paper jam pada tray 1.",
    },
    {
        "id": "MLOG-004",
        "plan_id": "MP-006",
        "objek_asset_id": "SRV-0001",
        "objek_display": "SRV-0001 · Server Proxmox Node 1",
        "kegiatan": "Update OS & patch keamanan",
        "tanggal_selesai": "2026-08-20",
        "dikerjakan_oleh": "Surya",
        "hasil": "Normal",
        "catatan": "Kernel update berhasil, reboot terkendali tanpa downtime VM.",
    },
    {
        "id": "MLOG-005",
        "plan_id": "MP-007",
        "objek_asset_id": "SRV-0002",
        "objek_display": "SRV-0002 · Server Storage NAS",
        "kegiatan": "Cek disk & log monitoring",
        "tanggal_selesai": "2026-10-01",
        "dikerjakan_oleh": "Surya",
        "hasil": "Normal",
        "catatan": "Disk SMART status healthy, kapasitas terpakai 58%.",
    },
]


def _extract_linked_asset_tags(record: dict[str, Any]) -> set[str]:
    """Ekstrak seluruh ID aset yang tertaut pada satu plan atau log maintenance."""
    tags: set[str] = set()
    for key in ("objek_asset_id", "asset_id", "id_aset"):
        val = str(record.get(key) or "").strip().upper()
        if val and val not in ("-", "—"):
            tags.add(val)

    for list_key in ("unit_list", "asset_ids", "unit_dikerjakan_list"):
        raw_list = record.get(list_key)
        if isinstance(raw_list, list):
            for entry in raw_list:
                tok = str(entry or "").split("·")[0].strip().upper()
                if tok and tok not in ("-", "—"):
                    tags.add(tok)

    raw_units_str = record.get("unit_dikerjakan")
    if isinstance(raw_units_str, list):
        for entry in raw_units_str:
            tok = str(entry or "").split("·")[0].strip().upper()
            if tok and tok not in ("-", "—"):
                tags.add(tok)
    elif isinstance(raw_units_str, str) and raw_units_str.strip():
        for part in raw_units_str.split(","):
            tok = part.split("·")[0].strip().upper()
            if tok and tok not in ("-", "—"):
                tags.add(tok)
    return tags


def get_mock_asset_maintenance_summary(
    asset_ids: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Hitung Terakhir (selesai terbaru) & Berikutnya (jadwal terbuka terdekat) di mock."""
    filter_tags = (
        {t.strip().upper() for t in asset_ids if t and t.strip()}
        if asset_ids is not None
        else None
    )
    if asset_ids is not None and not filter_tags:
        return {}

    summary: dict[str, dict[str, Any]] = {}

    def _ensure_entry(tag: str) -> dict[str, Any]:
        return summary.setdefault(
            tag,
            {"last_date": None, "next_date": None, "has_records": True},
        )

    for plan in MOCK_MAINTENANCE_PLANS:
        st_low = str(plan.get("status") or "").strip().lower()
        if st_low == "dibatalkan":
            continue
        linked = _extract_linked_asset_tags(plan)
        if not linked:
            continue
        next_dt = (
            parse_date_flexible(plan.get("jadwal_berikutnya"))
            if st_low not in ("selesai", "dibatalkan")
            else None
        )
        last_dt = parse_date_flexible(
            plan.get("tanggal_selesai")
            or plan.get("terakhir_dilakukan")
            or plan.get("terakhir_dikerjakan")
            or plan.get("terakhir_tanggal")
            or plan.get("tanggal_terakhir")
            or (plan.get("jadwal_berikutnya") if st_low == "selesai" else None)
        )
        for tag in linked:
            if filter_tags is not None and tag not in filter_tags:
                continue
            entry = _ensure_entry(tag)
            if last_dt is not None and (
                entry["last_date"] is None or last_dt > entry["last_date"]
            ):
                entry["last_date"] = last_dt
            if next_dt is not None and (
                entry["next_date"] is None or next_dt < entry["next_date"]
            ):
                entry["next_date"] = next_dt

    for log_entry in MOCK_MAINTENANCE_LOGS:
        st_low = str(log_entry.get("status") or "").strip().lower()
        if st_low == "dibatalkan":
            continue
        linked = _extract_linked_asset_tags(log_entry)
        if not linked:
            continue
        done_dt = parse_date_flexible(
            log_entry.get("tanggal_selesai")
            or log_entry.get("dikerjakan_pada")
            or log_entry.get("tanggal")
            or log_entry.get("tgl_selesai")
        )
        for tag in linked:
            if filter_tags is not None and tag not in filter_tags:
                continue
            entry = _ensure_entry(tag)
            if done_dt is not None and (
                entry["last_date"] is None or done_dt > entry["last_date"]
            ):
                entry["last_date"] = done_dt

    return summary


def _get_asset_name_map() -> dict[str, str]:
    """Peta id_aset ke nama_aset dari MOCK_ASSETS (mendukung alias 3-digit & 4-digit)."""
    name_map: dict[str, str] = {}
    for a in MOCK_ASSETS:
        aid = str(a.get("id_aset", "")).strip()
        if not aid:
            continue
        nama = str(a.get("nama_aset", "")).strip()
        name_map[aid] = nama
        if "-" in aid:
            prefix, num = aid.split("-", 1)
            if num.isdigit():
                n = int(num)
                name_map.setdefault(f"{prefix}-{n:03d}", nama)
                name_map.setdefault(f"{prefix}-{n:04d}", nama)
    return name_map


def calculate_plan_status(jadwal_berikutnya: str, pengingat_hari: int = 7) -> dict[str, str]:
    """Hitung status relatif jadwal berikutnya (Terlambat, Segera, Terjadwal, Selesai)."""
    if not jadwal_berikutnya:
        return {"status": "Selesai", "label": "Arsip", "variant": "neutral"}
    try:
        j_tempo = datetime.strptime(jadwal_berikutnya.strip(), "%Y-%m-%d").date()
    except ValueError:
        return {"status": "Terjadwal", "label": jadwal_berikutnya, "variant": "info"}

    today = date.today()
    diff = (j_tempo - today).days

    if diff < 0:
        return {"status": "Terlambat", "label": f"Terlambat {abs(diff)} hari", "variant": "danger"}
    elif diff == 0:
        return {"status": "Segera", "label": "Hari ini", "variant": "warning"}
    elif diff <= pengingat_hari:
        return {"status": "Segera", "label": f"{diff} hari lagi", "variant": "warning"}
    else:
        return {"status": "Terjadwal", "label": f"{diff} hari lagi", "variant": "info"}


def query_maintenance_plans(
    filters: dict[str, Any] | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    """Query dan filter jadwal maintenance dengan KPI rangkuman teragregasi."""
    filters = filters or {}
    asset_name_map = _get_asset_name_map()
    filtered: list[dict[str, Any]] = []
    stats = {"terlambat": 0, "segera": 0, "aktif": 0, "tindak_lanjut": 0}

    search = str(filters.get("search", "")).strip().lower()

    for plan in MOCK_MAINTENANCE_PLANS:
        row = deepcopy(plan)
        # 1. Resolusi Nama Objek (Taut Aset vs Teks Bebas)
        aid = row.get("objek_asset_id")
        if aid:
            nama_aset = asset_name_map.get(aid)
            row["objek_display"] = f"{aid} · {nama_aset}" if nama_aset else aid
        else:
            row["objek_display"] = row.get("objek_teks", "")

        # 2. Kalkulasi Status Relatif
        status_info = calculate_plan_status(row["jadwal_berikutnya"])
        row["status"] = status_info["status"]
        row["status_label"] = status_info["label"]
        row["status_variant"] = status_info.get("variant", "neutral")

        kat_chip = _infer_category_chip(row)
        row["kategori_chip"] = kat_chip
        row["objek_tipe"] = row.get("objek_tipe") or (
            "kelompok" if row.get("jumlah_unit", 1) > 1 else "aset"
        )
        jml_u = int(row.get("jumlah_unit") or 1)
        row["sub_label"] = (
            f"{jml_u} unit"
            if row["objek_tipe"] == "kelompok"
            else str(row.get("kegiatan") or "")
        )
        row["pelaksana_tipe"] = row.get("pelaksana_tipe") or (
            "Vendor" if "Teknisi" in str(row.get("pic", "")) else "Internal"
        )
        row["jadwal_display"] = format_date_short_id(row.get("jadwal_berikutnya", ""))
        if row.get("terakhir_dilakukan") and row.get("terakhir_hasil") in ("Normal", ""):
            row["terakhir_hasil_display"] = (
                f"{format_date_short_id(row['terakhir_dilakukan'])} · "
                f"{row.get('terakhir_hasil') or 'Normal'}"
            )
        else:
            row["terakhir_hasil_display"] = str(
                row.get("terakhir_hasil")
                or format_date_short_id(row.get("terakhir_dilakukan"))
                or "—"
            )

        # 3. Hitung KPI
        if row["status"] != "Selesai":
            stats["aktif"] += 1
            if row["status"] == "Terlambat":
                stats["terlambat"] += 1
            if row["status"] == "Segera":
                stats["segera"] += 1
        if row["terakhir_hasil"] == "Perlu tindak lanjut":
            stats["tindak_lanjut"] += 1

        # 4. Filter Pencarian
        if search:
            match = (
                search in row["objek_display"].lower()
                or search in str(row.get("kegiatan", "")).lower()
                or search in str(row.get("pic", "")).lower()
                or search in str(row.get("jenis", "")).lower()
                or search in str(row.get("status", "")).lower()
            )
            if not match:
                continue

        filtered.append(row)

    filtered.sort(key=lambda x: x["jadwal_berikutnya"] or "9999-12-31")
    start = max(0, (page - 1) * page_size)

    return {
        "items": filtered[start : start + page_size],
        "total": len(filtered),
        "summary": stats,
        "page": page,
        "page_size": page_size,
    }


def query_maintenance_logs(
    filters: dict[str, Any] | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    """Query daftar riwayat/log eksekusi maintenance."""
    filters = filters or {}
    filtered = deepcopy(MOCK_MAINTENANCE_LOGS)
    search = str(filters.get("search", "")).strip().lower()

    if search:
        filtered = [
            log_entry
            for log_entry in filtered
            if search in str(log_entry.get("objek_display", "")).lower()
            or search in str(log_entry.get("kegiatan", "")).lower()
            or search in str(log_entry.get("catatan", "")).lower()
            or search in str(log_entry.get("dikerjakan_oleh", "")).lower()
            or search in str(log_entry.get("hasil", "")).lower()
        ]

    asset_id = str(filters.get("asset_id") or "").strip().upper()
    if asset_id:
        filtered = [
            log_entry
            for log_entry in filtered
            if asset_id in _extract_linked_asset_tags(log_entry)
        ]

    start = max(0, (page - 1) * page_size)
    return {
        "items": filtered[start : start + page_size],
        "total": len(filtered),
        "page": page,
        "page_size": page_size,
    }


def action_tandai_selesai(
    plan_id: str,
    tgl_selesai: str,
    hasil: str,
    catatan: str,
    pic: str,
    *,
    biaya: int = 0,
    pelaksana_tipe: str = "",
    unit_dikerjakan: list[str] | None = None,
    ada_temuan: bool = False,
    checklist_hasil: list[str] | None = None,
) -> dict[str, Any]:
    """Tandai jadwal selesai (mendukung selesai sebagian kelompok, biaya vendor, & tiket temuan)."""
    asset_name_map = _get_asset_name_map()
    for plan in MOCK_MAINTENANCE_PLANS:
        if plan["id"] == plan_id:
            aid = plan.get("objek_asset_id", "")
            if aid:
                nama = asset_name_map.get(aid)
                objek_disp = f"{aid} · {nama}" if nama else aid
            else:
                objek_disp = plan.get("objek_teks", "")

            all_units: list[str] = list(
                plan.get("unit_list") or ([aid] if aid else [objek_disp])
            )
            done_units = list(unit_dikerjakan) if unit_dikerjakan else all_units
            missed_units = [u for u in all_units if u not in done_units]

            eff_hasil = "Perlu tindak lanjut" if ada_temuan else hasil
            MOCK_MAINTENANCE_LOGS.insert(
                0,
                {
                    "id": f"MLOG-{len(MOCK_MAINTENANCE_LOGS) + 1:03d}",
                    "plan_id": plan_id,
                    "objek_asset_id": aid,
                    "objek_display": objek_disp,
                    "kegiatan": plan.get("kegiatan", ""),
                    "jenis": plan.get("jenis", "Preventif"),
                    "tanggal_selesai": tgl_selesai,
                    "dikerjakan_oleh": pic,
                    "pelaksana_tipe": (
                        pelaksana_tipe or plan.get("pelaksana_tipe", "Internal")
                    ),
                    "biaya": biaya or 0,
                    "biaya_display": f"Rp {biaya or 0:,}".replace(",", "."),
                    "unit_dikerjakan": ", ".join(done_units),
                    "unit_dikerjakan_list": list(done_units),
                    "checklist_hasil": checklist_hasil or [],
                    "ada_temuan": ada_temuan,
                    "hasil": eff_hasil,
                    "catatan": catatan,
                },
            )

            if ada_temuan:
                MOCK_REPAIR_TICKETS.append(
                    {
                        "id": f"TKT-{len(MOCK_REPAIR_TICKETS) + 1:03d}",
                        "plan_id": plan_id,
                        "asset_id": aid,
                        "target_label": objek_disp,
                        "masalah": catatan or f"Temuan pada {plan.get('kegiatan', '')}",
                        "status": "Dilaporkan",
                        "tanggal": tgl_selesai,
                    }
                )

            # Jika kelompok diselesaikan sebagian, buat jadwal sisa untuk unit yang belum dikerjakan
            if missed_units:
                carry_id = f"{plan_id}-SISA"
                if not any(p["id"] == carry_id for p in MOCK_MAINTENANCE_PLANS):
                    carry_plan = deepcopy(plan)
                    carry_plan["id"] = carry_id
                    carry_plan["objek_asset_id"] = (
                        missed_units[0] if len(missed_units) == 1 else ""
                    )
                    carry_plan["objek_teks"] = f"{objek_disp} ({', '.join(missed_units)})"
                    carry_plan["jumlah_unit"] = len(missed_units)
                    carry_plan["unit_list"] = list(missed_units)
                    MOCK_MAINTENANCE_PLANS.insert(0, carry_plan)
                plan["unit_list"] = list(done_units)
                plan["jumlah_unit"] = len(done_units)
                if len(done_units) == 1 and not plan.get("objek_asset_id"):
                    plan["objek_asset_id"] = done_units[0]

            plan["terakhir_dilakukan"] = tgl_selesai
            plan["terakhir_hasil"] = eff_hasil

            if plan["frekuensi"] == "Sekali":
                plan["jadwal_berikutnya"] = ""
            elif (
                plan.get("hitung_dari") == "tanggal_selesai"
                and plan.get("interval_nilai")
            ):
                d_next = add_interval_clamped(
                    tgl_selesai,
                    int(plan["interval_nilai"]),
                    str(plan.get("interval_satuan", "bulan")),
                )
                plan["jadwal_berikutnya"] = d_next.strftime("%Y-%m-%d")
            else:
                baru = next_due(plan["jadwal_berikutnya"], plan["frekuensi"])
                if baru:
                    plan["jadwal_berikutnya"] = baru.strftime("%Y-%m-%d")
            return plan
    return {}


def create_mock_maintenance_plan(
    *,
    objek_tipe: str,
    kategori: str,
    kegiatan: str,
    jenis: str,
    interval_nilai: int,
    interval_satuan: str,
    pelaksana_tipe: str,
    pic: str,
    asset_id: str = "",
    lokasi: str = "",
    ruangan: str = "",
    terakhir_dilakukan: str = "",
    jadwal_berikutnya: str = "",
    checklist: list[str] | None = None,
) -> dict[str, Any]:
    """Buat rencana maintenance baru berbasis aset nyata dari menu Aset."""
    clean_tipe = (objek_tipe or "Satu aset").strip()
    int_val = max(1, int(interval_nilai or 1))
    satuan = (interval_satuan or "bulan").strip().lower()
    last_clean = (terakhir_dilakukan or "").strip()

    if jadwal_berikutnya and jadwal_berikutnya.strip():
        next_iso = jadwal_berikutnya.strip()
    elif last_clean:
        next_dt = add_interval_clamped(last_clean, int_val, satuan)
        next_iso = next_dt.strftime("%Y-%m-%d")
    else:
        next_iso = date.today().strftime("%Y-%m-%d")

    is_single = clean_tipe.lower() in ("satu aset", "aset")
    if is_single:
        clean_aid = (asset_id or "").split("·")[0].strip().upper()
        matched_asset = next(
            (a for a in MOCK_ASSETS if str(a.get("id_aset", "")).strip().upper() == clean_aid),
            None,
        )
        if matched_asset is None:
            raise ValueError(f"Aset '{clean_aid or asset_id}' tidak ditemukan di menu Aset.")
        aid_final = str(matched_asset["id_aset"])
        nama_final = str(matched_asset.get("nama_aset") or aid_final)
        kat_chip = normalize_mock_maintenance_category(
            str(matched_asset.get("kategori") or kategori),
            nama_final,
        )
        loc_final = normalize_mock_location(matched_asset.get("lokasi"))
        rng_final = str((matched_asset.get("attributes") or {}).get("ruangan") or "").strip()
        unit_list = [aid_final]
        obj_teks = f"{aid_final} · {nama_final}"
        plan_obj_tipe = "aset"
        catatan_val = ""
    else:
        kat_filter = "" if clean_tipe.lower() == "lokasi" else kategori
        cat = get_mock_maintenance_assets_catalog(
            kategori=kat_filter,
            lokasi=lokasi,
            ruangan=ruangan,
        )
        matched_items = list(cat["items"])
        if not matched_items:
            raise ValueError(
                "Tidak ada aset yang cocok di menu Aset untuk kriteria kategori/lokasi/ruangan ini."
            )
        unit_list = [str(it["id_aset"]) for it in matched_items]
        if len(unit_list) == 1:
            it0 = matched_items[0]
            aid_final = str(it0["id_aset"])
            obj_teks = f"{aid_final} · {it0['nama_aset']}"
            kat_chip = str(it0["maintenance_category"])
            loc_final = str(it0["lokasi"])
            rng_final = str(it0["ruangan"])
            plan_obj_tipe = "aset"
            catatan_val = ""
        else:
            aid_final = ""
            loc_part = lokasi if lokasi and lokasi.lower() != "semua lokasi" else "Semua lokasi"
            rng_part = ruangan if ruangan and ruangan.lower() != "semua ruangan" else ""
            title_parts = [p for p in (kategori or "Aset", loc_part, rng_part) if p]
            obj_teks = " · ".join(title_parts)
            kat_chip = normalize_mock_maintenance_category(kategori)
            loc_final = loc_part
            rng_final = rng_part
            plan_obj_tipe = "kelompok"
            catatan_val = f"{len(unit_list)} unit"

    new_num = len(MOCK_MAINTENANCE_PLANS) + 1
    new_id = f"MP-{new_num:03d}"
    existing_ids = {str(p.get("id", "")) for p in MOCK_MAINTENANCE_PLANS}
    while new_id in existing_ids:
        new_num += 1
        new_id = f"MP-{new_num:03d}"

    record: dict[str, Any] = {
        "id": new_id,
        "objek_tipe": plan_obj_tipe,
        "objek_asset_id": aid_final,
        "objek_teks": obj_teks,
        "kategori_chip": kat_chip,
        "lokasi": loc_final,
        "ruangan": rng_final,
        "jumlah_unit": len(unit_list),
        "unit_list": unit_list,
        "jenis": jenis or "Preventif",
        "kegiatan": kegiatan.strip() or f"Maintenance {kat_chip}",
        "frekuensi": f"Tiap {int_val} {satuan}",
        "interval_nilai": int_val,
        "interval_satuan": satuan,
        "hitung_dari": "tanggal_selesai",
        "terakhir_dilakukan": last_clean,
        "terakhir_hasil": format_date_short_id(last_clean) if last_clean else "",
        "jadwal_berikutnya": next_iso,
        "pelaksana_tipe": pelaksana_tipe or "Internal",
        "pic": pic or "Ridho",
        "checklist": list(checklist or ["Cek kondisi fisik", "Uji operasional"]),
        "catatan": catatan_val,
    }
    MOCK_MAINTENANCE_PLANS.insert(0, record)
    return deepcopy(record)


def action_buat_jadwal_massal(
    kategori: str,
    kegiatan: str,
    jenis: str,
    frekuensi: str,
    tgl_mulai: str,
    pic: str,
) -> None:
    """Buat jadwal maintenance secara massal untuk seluruh aset nyata pada kategori tertentu."""
    for asset in MOCK_ASSETS:
        if match_mock_maintenance_category(
            str(asset.get("kategori") or ""),
            kategori,
            str(asset.get("nama_aset") or ""),
        ):
            aid = str(asset.get("id_aset", ""))
            nama = str(asset.get("nama_aset", ""))
            MOCK_MAINTENANCE_PLANS.append(
                {
                    "id": f"MP-{len(MOCK_MAINTENANCE_PLANS) + 1:03d}",
                    "objek_tipe": "aset",
                    "objek_asset_id": aid,
                    "objek_teks": f"{aid} · {nama}" if nama else aid,
                    "kategori_chip": normalize_mock_maintenance_category(
                        str(asset.get("kategori") or ""),
                        nama,
                    ),
                    "lokasi": normalize_mock_location(asset.get("lokasi")),
                    "ruangan": str((asset.get("attributes") or {}).get("ruangan") or "").strip(),
                    "jumlah_unit": 1,
                    "unit_list": [aid],
                    "kegiatan": kegiatan,
                    "jenis": jenis,
                    "frekuensi": frekuensi,
                    "terakhir_dilakukan": "",
                    "terakhir_hasil": "",
                    "jadwal_berikutnya": tgl_mulai,
                    "pic": pic,
                    "catatan": "",
                }
            )


__all__ = [
    "MAINTENANCE_CATEGORY_TO_ASSET_CATEGORIES",
    "MAINTENANCE_TEMPLATES",
    "MASTER_ROOMS_BY_LOCATION",
    "MOCK_MAINTENANCE_LOGS",
    "MOCK_MAINTENANCE_PLANS",
    "MOCK_REPAIR_TICKETS",
    "action_buat_jadwal_massal",
    "action_tandai_selesai",
    "calculate_plan_status",
    "create_mock_maintenance_plan",
    "format_date_short_id",
    "get_mock_asset_maintenance_summary",
    "get_mock_maintenance_assets_catalog",
    "match_mock_maintenance_category",
    "normalize_mock_maintenance_category",
    "query_maintenance_logs",
    "query_maintenance_plans",
]
