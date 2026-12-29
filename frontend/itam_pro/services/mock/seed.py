"""
Unified Mock Database ITAM Pro (Tahap 6c-1).
Seluruh aset disimpan dalam satu tabel `MOCK_ASSETS` dengan field `attributes` (dict JSON)
dan `parent_asset_id`.
"""

import csv
import io
import os
import re
from copy import deepcopy
from datetime import UTC, date, datetime
from typing import Any

from itam_pro.services.category_config import (
    CUSTOM_COLUMN_TYPES,
    get_config_by_slug,
    get_prefix_for_category,
)

_BULAN_ID = [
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


def format_tanggal_id(iso_date: str) -> str:
    """Ubah YYYY-MM-DD menjadi '10 Nov 2025' atau '—' jika kosong."""
    if not iso_date or iso_date == "—":
        return "—"
    if any(b in iso_date for b in _BULAN_ID[1:]):
        return iso_date
    try:
        dt = datetime.strptime(iso_date.strip(), "%Y-%m-%d")
        return f"{dt.day:02d} {_BULAN_ID[dt.month]} {dt.year}"
    except ValueError:
        return iso_date


def format_ukuran_layar(val: Any) -> str:
    """Format angka ukuran layar menjadi berakhiran tanda kutip inci (mis. 24\")."""
    s = str(val or "").strip().replace('"', "")
    if not s or s == "—":
        return "—"
    return f'{s}"'


SEED_IDS: dict[str, str] = {
    "PC_IT_TIO": "PC-0001",
    "PC_FIN_01": "PC-0002",
    "PC_CS_TRX": "PC-0003",
    "PC_BACKUP_01": "PC-0004",
    "SRV_PROXMOX_01": "SRV-0001",
    "SRV_ZABBIX_02": "SRV-0002",
    "MON_LG_01": "MON-0001",
    "MON_DELL_02": "MON-0002",
    "MON_SAM_03": "MON-0003",
    "MON_AOC_04": "MON-0004",
    "MON_HP_05": "MON-0005",
    "UPS_APC_01": "UPS-0001",
    "UPS_ICA_02": "UPS-0002",
    "RTR_CORE_01": "RTR-0001",
    "SSD_SAM_01": "SSD-0001",
}


MOCK_ASSETS: list[dict[str, Any]] = [
    # --- KATEGORI PC & SERVER ---
    {
        "id_aset": "PC-0001",
        "nama_aset": "PC-IT-TIO",
        "kategori": "PC",
        "sn_pid": "SN-PC-2025-001",
        "tanggal_masuk_gudang": "2025-01-10",
        "tanggal_keluar_gudang": "2025-01-12",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 14",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "Suryo Adji (IT & QA)",
        "catatan": "Workstation utama pengembangan & monitoring",
        "parent_asset_id": None,
        "attributes": {
            "jenis": "Operasional",
            "os": "Windows 11 Pro",
            "ram": "16 GB DDR4",
            "vga": "NVIDIA GTX 1650 4GB",
            "cpu": "Intel Core i5-12400F",
            "mainboard": "MSI PRO H610M-E",
            "hdd_ssd": "SSD NVMe 512 GB",
            "monitor": 'LG 24" (MON-0001)',
            "keyboard": "Logitech K120",
            "mouse": "Logitech B100",
        },
    },
    {
        "id_aset": "PC-0002",
        "nama_aset": "PC-FIN-01",
        "kategori": "PC",
        "sn_pid": "SN-PC-2025-002",
        "tanggal_masuk_gudang": "2025-02-03",
        "tanggal_keluar_gudang": "2025-02-05",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 14",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "Rina (Finance)",
        "catatan": "PC rekapitulasi invoice dan pajak",
        "parent_asset_id": None,
        "attributes": {
            "jenis": "Operasional",
            "os": "Windows 11 Pro",
            "ram": "16 GB DDR4",
            "vga": "Intel UHD 730",
            "cpu": "Intel Core i5-12400",
            "mainboard": "ASUS Prime H610M-K",
            "hdd_ssd": "SSD NVMe 512 GB",
            "monitor": 'Dell 24" (MON-0002)',
            "keyboard": "Logitech K120",
            "mouse": "Logitech B100",
        },
    },
    {
        "id_aset": "PC-0003",
        "nama_aset": "PC-CS-TRANSAKSI",
        "kategori": "PC",
        "sn_pid": "SN-PC-2024-019",
        "tanggal_masuk_gudang": "2024-08-14",
        "tanggal_keluar_gudang": "2024-08-15",
        "kepemilikan": "MBL",
        "lokasi": "Kantor Blok 13",
        "kondisi": "Bekas",
        "status": "Digunakan",
        "digunakan_oleh": "CS Shift Pagi/Malam",
        "catatan": "PC pemantauan transaksi pulsa",
        "parent_asset_id": None,
        "attributes": {
            "jenis": "Operasional",
            "os": "Windows 10 Pro",
            "ram": "8 GB DDR4",
            "vga": "Intel UHD 630",
            "cpu": "Intel Core i3-10105",
            "mainboard": "Gigabyte H410M",
            "hdd_ssd": "SSD SATA 256 GB",
            "monitor": 'Samsung 21,5" (MON-0003)',
            "keyboard": "Logitech K120",
            "mouse": "Logitech B100",
        },
    },
    {
        "id_aset": "PC-0004",
        "nama_aset": "PC-BACKUP-IT-01",
        "kategori": "PC",
        "sn_pid": "SN-PC-BKP-004",
        "tanggal_masuk_gudang": "2024-11-20",
        "tanggal_keluar_gudang": "",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 12",
        "kondisi": "Bekas",
        "status": "Backup",
        "digunakan_oleh": "Cadangan Operasional Blok 14",
        "catatan": "Siap pakai bila ada PC operasional bermasalah",
        "parent_asset_id": None,
        "attributes": {
            "jenis": "Backup",
            "os": "Windows 11 Pro",
            "ram": "8 GB DDR4",
            "vga": "Intel UHD 630",
            "cpu": "Intel Core i3-10100",
            "mainboard": "ASRock H510M-HDV",
            "hdd_ssd": "SSD SATA 256 GB",
            "monitor": "—",
            "keyboard": "Logitech K120",
            "mouse": "Logitech B100",
        },
    },
    # --- KATEGORI MONITOR ---
    {
        "id_aset": "MON-0001",
        "nama_aset": 'LG 24MK600M 24"',
        "kategori": "Monitor",
        "sn_pid": "SN-LG-24MK-001",
        "tanggal_masuk_gudang": "2025-01-10",
        "tanggal_keluar_gudang": "2025-01-12",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 14",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "Suryo Adji (IT & QA)",
        "catatan": "Monitor utama meja IT Support",
        "parent_asset_id": "PC-0001",
        "attributes": {
            "merk": "LG",
            "tipe_model": "24MK600M",
            "ukuran_layar": "24",
            "resolusi_layar": "1920 × 1080",
            "konektivitas": ["HDMI", "VGA"],
        },
    },
    {
        "id_aset": "MON-0002",
        "nama_aset": 'Dell UltraSharp U2422H 24"',
        "kategori": "Monitor",
        "sn_pid": "SN-DELL-U24-002",
        "tanggal_masuk_gudang": "2025-02-01",
        "tanggal_keluar_gudang": "2025-02-05",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 14",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "Rina (Finance)",
        "catatan": "Layar IPS kalibrasi warna",
        "parent_asset_id": "PC-0002",
        "attributes": {
            "merk": "Dell",
            "tipe_model": "UltraSharp U2422H",
            "ukuran_layar": "24",
            "resolusi_layar": "1920 × 1080",
            "konektivitas": ["HDMI", "DisplayPort", "USB-C"],
        },
    },
    {
        "id_aset": "MON-0003",
        "nama_aset": 'Samsung S22F350 21,5"',
        "kategori": "Monitor",
        "sn_pid": "SN-SAM-22F-003",
        "tanggal_masuk_gudang": "2024-08-10",
        "tanggal_keluar_gudang": "2024-08-15",
        "kepemilikan": "MBL",
        "lokasi": "Kantor Blok 13",
        "kondisi": "Bekas",
        "status": "Digunakan",
        "digunakan_oleh": "CS Shift Pagi/Malam",
        "catatan": "Kondisi normal",
        "parent_asset_id": "PC-0003",
        "attributes": {
            "merk": "Samsung",
            "tipe_model": "S22F350",
            "ukuran_layar": "21,5",
            "resolusi_layar": "1920 × 1080",
            "konektivitas": ["HDMI", "VGA"],
        },
    },
    {
        "id_aset": "MON-0004",
        "nama_aset": 'AOC 24G2SP 23,8"',
        "kategori": "Monitor",
        "sn_pid": "SN-AOC-24G-004",
        "tanggal_masuk_gudang": "2025-03-12",
        "tanggal_keluar_gudang": "2025-03-14",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 14",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "NOC Monitoring Wall",
        "catatan": "Display dashboard Grafana NOC",
        "parent_asset_id": None,
        "attributes": {
            "merk": "AOC",
            "tipe_model": "24G2SP",
            "ukuran_layar": "23,8",
            "resolusi_layar": "1920 × 1080",
            "konektivitas": ["HDMI", "DisplayPort", "VGA"],
        },
    },
    {
        "id_aset": "MON-0005",
        "nama_aset": 'HP P22v G4 21,5"',
        "kategori": "Monitor",
        "sn_pid": "SN-HP-P22V-005",
        "tanggal_masuk_gudang": "2024-10-05",
        "tanggal_keluar_gudang": "",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 12",
        "kondisi": "Bekas",
        "status": "Backup",
        "digunakan_oleh": "",
        "catatan": "Unit cadangan di rak gudang IT Blok 12",
        "parent_asset_id": None,
        "attributes": {
            "merk": "HP",
            "tipe_model": "P22v G4",
            "ukuran_layar": "21,5",
            "resolusi_layar": "1920 × 1080",
            "konektivitas": ["HDMI", "VGA"],
        },
    },
    # --- KATEGORI UPS & PERIFERAL LAINNYA ---
    {
        "id_aset": "UPS-001",
        "nama_aset": "UPS APC 650VA (Satu Aki)",
        "kategori": "UPS",
        "sn_pid": "SN-UPS-001",
        "tanggal_masuk_gudang": "2024-06-15",
        "tanggal_keluar_gudang": "2024-06-16",
        "kepemilikan": "XML",
        "lokasi": "Head Office (Blok 14)",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "Rak Server Utama Blok 14",
        "catatan": "Kapasitas 650VA",
        "parent_asset_id": None,
        "attributes": {
            "kapasitas_va": "650",
            "kapasitas_watt": "",
            "jenis_aki": "Satu Aki",
            "beban_perangkat": "",
        },
    },
    {
        "id_aset": "UPS-0002",
        "nama_aset": "ICA CE1200 1200VA",
        "kategori": "UPS",
        "sn_pid": "SN-ICA-1200-02",
        "tanggal_masuk_gudang": "2024-07-20",
        "tanggal_keluar_gudang": "2024-07-22",
        "kepemilikan": "MBL",
        "lokasi": "Kantor Blok 13",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "Meja Transaksi CS Blok 13",
        "catatan": "Kondisi baterai sehat",
        "parent_asset_id": None,
        "attributes": {},
    },
    {
        "id_aset": "RTR-0001",
        "nama_aset": "MikroTik CCR2004-16G-2S+",
        "kategori": "Router",
        "sn_pid": "SN-MTK-CCR2004",
        "tanggal_masuk_gudang": "2024-04-01",
        "tanggal_keluar_gudang": "2024-04-02",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 14",
        "kondisi": "Baru",
        "status": "Digunakan",
        "digunakan_oleh": "Core Gateway Antar Subnet",
        "catatan": "Dikelola via Winbox",
        "parent_asset_id": None,
        "attributes": {},
    },
    {
        "id_aset": "SSD-0001",
        "nama_aset": "Samsung 980 PRO NVMe 1TB",
        "kategori": "SSD",
        "sn_pid": "SN-SAM-980PRO-01",
        "tanggal_masuk_gudang": "2025-03-01",
        "tanggal_keluar_gudang": "",
        "kepemilikan": "XML",
        "lokasi": "Kantor Blok 12",
        "kondisi": "Baru",
        "status": "Backup",
        "digunakan_oleh": "",
        "catatan": "Stok cadangan pengganti disk server",
        "parent_asset_id": None,
        "attributes": {},
    },
]


def _load_real_77_assets_from_csv() -> list[dict[str, Any]]:
    """Memuat 77 aset nyata (33 PC + 16 Server + 4 Monitor + 24 UPS) dari docs/data/."""
    base_dir = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "docs", "data")
    if not os.path.exists(base_dir):
        base_dir = os.path.join(os.path.dirname(__file__), "..", "..", "..", "docs", "data")

    loaded: list[dict[str, Any]] = []
    srv_path = os.path.join(base_dir, "rekap_watt_server.csv")
    ups_path = os.path.join(base_dir, "rekap_ups_xml.csv")
    ip_path = os.path.join(base_dir, "ip_list_xml.csv")

    if not (os.path.exists(srv_path) and os.path.exists(ups_path) and os.path.exists(ip_path)):
        return []

    # 1. 16 Server dari rekap_watt_server.csv
    with open(srv_path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            nama_srv = (row.get("ID SERVER") or "").strip()
            if not nama_srv or nama_srv.upper().startswith("ESTIMASI"):
                continue
            idx_srv = sum(1 for x in loaded if x["kategori"] == "Server") + 1
            is_bkp = "BACKUP" in nama_srv.upper()
            loaded.append(
                {
                    "id_aset": f"SRV-{idx_srv:03d}",
                    "nama_aset": nama_srv,
                    "kategori": "Server",
                    "sn_pid": "—",
                    "tanggal_masuk_gudang": "2025-01-10",
                    "tanggal_keluar_gudang": "" if is_bkp else "2025-01-12",
                    "kepemilikan": "XML",
                    "lokasi": "Head Office (Blok 14)",
                    "kondisi": "Baik",
                    "status": "Cadangan" if is_bkp else "Digunakan",
                    "digunakan_oleh": "—",
                    "catatan": "Server Fisik",
                    "parent_asset_id": None,
                    "purchase_item_id": 1 if idx_srv <= 8 else None,
                    "terkait_chips": (
                        ["UPS 1", "IP 1", "VM 3"] if not is_bkp else ["UPS 1", "IP 1"]
                    ),
                    "attributes": {
                        "jenis": "Backup" if is_bkp else "Server",
                        "os": (
                            "Proxmox VE 8.2" if "VM" in nama_srv.upper() else "Windows Server 2022"
                        ),
                        "cpu": (row.get("MODEL PROSESOR (CPU)") or "").strip(),
                        "vga": (row.get("KARTU GRAFIS (GPU)") or "").strip(),
                        "ram": (row.get("KONFIGURASI RAM") or "").strip(),
                        "hdd_ssd": (row.get("KONFIGURASI PENYIMPANAN") or "").strip(),
                        "tdp_total_w": (row.get("TOTAL TDP (W)") or "0").strip(),
                        "psu_min_w": (row.get("PSU MINIMUM (W)") or "0").strip(),
                        "psu_rekomendasi_w": (row.get("PSU REKOMENDASI (W)") or "0").strip(),
                    },
                }
            )

    # 2. 33 PC Operasional dari ip_list_xml.csv
    with open(ip_path, encoding="utf-8-sig") as f:
        raw_rows = list(csv.reader(f))
        pc_num = 0
        for r in raw_rows[2:]:
            if len(r) > 8 and r[8].strip():
                user_name = r[7].strip()
                pc_num += 1
                code = f"PC-{pc_num:03d}"
                has_mon = code in ("PC-003", "PC-016", "PC-001")
                chips = ["Monitor 1", "IP 1"]
                if code == "PC-003":
                    chips.append("Kredensial 2")
                loaded.append(
                    {
                        "id_aset": code,
                        "nama_aset": f"PC {user_name}".strip(),
                        "kategori": "PC",
                        "sn_pid": f"SN-PC-{pc_num:03d}",
                        "tanggal_masuk_gudang": "2025-03-10",
                        "tanggal_keluar_gudang": "2025-03-12",
                        "kepemilikan": "XML",
                        "lokasi": "Head Office",
                        "kondisi": "Baik",
                        "status": "Digunakan",
                        "digunakan_oleh": user_name,
                        "catatan": f"Workstation {user_name}",
                        "parent_asset_id": None,
                        "purchase_item_id": 1 if pc_num <= 16 else None,
                        "terkait_chips": chips if has_mon else ["IP 1"],
                        "attributes": {
                            "jenis": "Operasional",
                            "os": "Windows 11 Pro",
                            "cpu": "Intel Core i5-12400",
                            "ram": "16GB DDR4",
                            "vga": "Intel UHD Graphics 730",
                            "hdd_ssd": "SSD NVMe 512GB",
                            "mainboard": "ASUS Prime H610M",
                            "monitor": (
                                '24" FHD (MON-001)'
                                if code == "PC-003"
                                else ('24" FHD' if has_mon else "—")
                            ),
                        },
                    }
                )

    # 3. 4 Monitor (3 terpasang di PC, 1 Cadangan di Gudang sesuai Artboard 10)
    mon_defs = [
        (
            "MON-001",
            'Samsung S24D330 24"',
            "Samsung",
            "S24D330",
            "Terpasang di PC-003",
            "Head Office",
            "Digunakan",
            "PC-003",
            ["PC 1"],
        ),
        (
            "MON-002",
            'Samsung S24D330 24"',
            "Samsung",
            "S24D330",
            "Terpasang di PC-016",
            "Head Office",
            "Digunakan",
            "PC-016",
            ["PC 1"],
        ),
        (
            "MON-003",
            'Samsung S24D330 24"',
            "Samsung",
            "S24D330",
            "Terpasang di PC-001",
            "Head Office",
            "Digunakan",
            "PC-001",
            ["PC 1"],
        ),
        ("MON-004", 'LG 24MR400-B 24"', "LG", "24MR400-B", "—", "Gudang", "Cadangan", None, []),
    ]
    for m_id, m_nama, m_merk, m_tipe, m_user, m_lok, m_st, m_parent, m_chips in mon_defs:
        loaded.append(
            {
                "id_aset": m_id,
                "nama_aset": m_nama,
                "kategori": "Monitor",
                "sn_pid": f"SN-{m_id}",
                "tanggal_masuk_gudang": "2025-04-01",
                "tanggal_keluar_gudang": "2025-04-02" if m_st == "Digunakan" else "",
                "kepemilikan": "XML",
                "lokasi": m_lok,
                "kondisi": "Baik",
                "status": m_st,
                "digunakan_oleh": m_user,
                "catatan": "Monitor 24 inch FHD",
                "parent_asset_id": m_parent,
                "purchase_item_id": 1,
                "terkait_chips": m_chips,
                "attributes": {
                    "merk": m_merk,
                    "tipe_model": m_tipe,
                    "ukuran_layar": "24",
                    "resolusi_layar": "1920 × 1080",
                    "konektivitas": ["HDMI", "VGA"],
                },
            }
        )

    # 4. 24 UPS dari rekap_ups_xml.csv
    with open(ups_path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            raw_id = (row.get("ID UPS") or "").strip().replace(" ", "")
            if not raw_id:
                continue
            merk = (row.get("MERK UPS") or "").strip()
            aki = (row.get("KATEGORI AKI") or "").strip()
            va_raw = (
                "".join(ch for ch in (row.get("KAPASITAS (VA/WATT)") or "") if ch.isdigit())
                or "650"
            )
            st_ops = (row.get("STATUS OPERASIONAL") or "").strip().upper()
            id_srv = (row.get("ID SERVER") or "").strip()
            is_used = st_ops == "DIGUNAKAN"
            penempatan = (
                f"Menyuplai {id_srv}" if (is_used and id_srv and id_srv != "BACKUP") else "—"
            )
            loaded.append(
                {
                    "id_aset": raw_id,
                    "nama_aset": f"UPS {merk} {va_raw}VA ({aki.title()})",
                    "kategori": "UPS",
                    "sn_pid": f"SN-{raw_id}",
                    "tanggal_masuk_gudang": "2025-06-15",
                    "tanggal_keluar_gudang": "2025-06-16" if is_used else "",
                    "kepemilikan": "XML",
                    "lokasi": "Head Office (Blok 14)" if is_used else "Gudang",
                    "kondisi": "Baru",
                    "status": "Digunakan" if is_used else "Cadangan",
                    "digunakan_oleh": penempatan,
                    "catatan": f"Kapasitas {va_raw}VA",
                    "parent_asset_id": None,
                    "purchase_item_id": 1 if len(loaded) % 2 == 0 else None,
                    "terkait_chips": ["Server 1"] if is_used and id_srv else [],
                    "attributes": {
                        "merk": merk,
                        "kapasitas_va": va_raw,
                        "kapasitas_watt": "",
                        "jenis_aki": aki.title(),
                        "beban_perangkat": id_srv,
                    },
                }
            )
    return loaded


def _load_server_csv() -> list[dict[str, Any]]:
    """Kompatibilitas pemuat CSV server untuk unit test."""
    return [a for a in _load_real_77_assets_from_csv() if a.get("kategori") == "Server"]


_CSV_77_ASSETS = _load_real_77_assets_from_csv()
if _CSV_77_ASSETS:
    MOCK_ASSETS.clear()
    MOCK_ASSETS.extend(_CSV_77_ASSETS)

_ARTBOARD_12_COMPONENTS: list[dict[str, Any]] = [
    {
        "id_aset": "RAM-014",
        "nama_aset": "RAM DDR4 8 GB",
        "kategori": "RAM",
        "sn_pid": "SN-RAM-014",
        "tanggal_masuk_gudang": "2025-06-01",
        "tanggal_keluar_gudang": "2025-06-02",
        "kepemilikan": "XML",
        "lokasi": "Head Office",
        "kondisi": "Baik",
        "status": "Digunakan",
        "digunakan_oleh": "Terpasang di PC-003",
        "catatan": "Modul RAM Slot 1",
        "parent_asset_id": "PC-003",
        "purchase_item_id": 1,
        "terkait_chips": ["PC 1"],
        "attributes": {
            "tipe": "DDR4",
            "kapasitas_gb": 8,
            "slot": "DIMM 1",
            "dipasang_sejak": "Jun 2025",
            "data_status": "Kosong",
        },
    },
    {
        "id_aset": "RAM-015",
        "nama_aset": "RAM DDR4 8 GB",
        "kategori": "RAM",
        "sn_pid": "SN-RAM-015",
        "tanggal_masuk_gudang": "2025-06-01",
        "tanggal_keluar_gudang": "2025-06-02",
        "kepemilikan": "XML",
        "lokasi": "Head Office",
        "kondisi": "Baik",
        "status": "Digunakan",
        "digunakan_oleh": "Terpasang di PC-003",
        "catatan": "Modul RAM Slot 2",
        "parent_asset_id": "PC-003",
        "purchase_item_id": 1,
        "terkait_chips": ["PC 1"],
        "attributes": {
            "tipe": "DDR4",
            "kapasitas_gb": 8,
            "slot": "DIMM 2",
            "dipasang_sejak": "Jun 2025",
            "data_status": "Kosong",
        },
    },
    {
        "id_aset": "SSD-009",
        "nama_aset": "SSD NVMe 512 GB",
        "kategori": "SSD",
        "sn_pid": "SN-SSD-009",
        "tanggal_masuk_gudang": "2025-06-01",
        "tanggal_keluar_gudang": "2025-06-02",
        "kepemilikan": "XML",
        "lokasi": "Head Office",
        "kondisi": "Baik",
        "status": "Digunakan",
        "digunakan_oleh": "Terpasang di PC-003",
        "catatan": "NVMe OS Boot Drive",
        "parent_asset_id": "PC-003",
        "purchase_item_id": 1,
        "terkait_chips": ["PC 1"],
        "attributes": {
            "tipe": "NVMe",
            "kapasitas_gb": 512,
            "slot": "M.2",
            "dipasang_sejak": "Jun 2025",
            "data_status": "Berisi data",
        },
    },
    {
        "id_aset": "RAM-021",
        "nama_aset": "RAM DDR4 - 8 GB",
        "kategori": "RAM",
        "sn_pid": "SN-RAM-021",
        "tanggal_masuk_gudang": "2025-07-10",
        "tanggal_keluar_gudang": "",
        "kepemilikan": "XML",
        "lokasi": "Gudang",
        "kondisi": "Baru",
        "status": "Cadangan",
        "digunakan_oleh": "Cadangan - Gudang",
        "catatan": "Siap pakai",
        "parent_asset_id": None,
        "purchase_item_id": 1,
        "terkait_chips": [],
        "attributes": {
            "tipe": "DDR4",
            "kapasitas_gb": 8,
            "slot": "DIMM 1",
            "dipasang_sejak": "-",
            "data_status": "Kosong",
        },
    },
    {
        "id_aset": "SSD-012",
        "nama_aset": "SSD SATA - 480 GB",
        "kategori": "SSD",
        "sn_pid": "SN-SSD-012",
        "tanggal_masuk_gudang": "2025-07-12",
        "tanggal_keluar_gudang": "",
        "kepemilikan": "XML",
        "lokasi": "Gudang",
        "kondisi": "Baik",
        "status": "Cadangan",
        "digunakan_oleh": "Cadangan - Gudang",
        "catatan": "Berisi data, belum di-wipe",
        "parent_asset_id": None,
        "purchase_item_id": 1,
        "terkait_chips": [],
        "attributes": {
            "tipe": "SATA",
            "kapasitas_gb": 480,
            "slot": "SATA 1",
            "dipasang_sejak": "-",
            "data_status": "Berisi data",
        },
    },
]
MOCK_ASSETS.extend(_ARTBOARD_12_COMPONENTS)


# Counter sekuensial per prefix agar ID Aset tidak pernah dipakai ulang
_PREFIX_COUNTERS: dict[str, int] = {
    "PC": 33,
    "SRV": 16,
    "LTP": 0,
    "MON": 4,
    "KBM": 0,
    "SSD": 12,
    "RAM": 21,
    "UPS": 24,
    "AC": 0,
    "CCTV": 0,
    "KND": 0,
    "FUR": 0,
    "NET": 0,
    "AST": 0,
}

# Penyimpanan definisi tabel kustom menu Lainnya di mode mock
MOCK_CUSTOM_TABLES: list[dict[str, Any]] = []
_CUSTOM_TABLE_COUNTER: int = 0
_CUSTOM_COLUMN_TYPE_MAP: dict[str, str] = {t.lower(): t for t in CUSTOM_COLUMN_TYPES}


def slugify_custom_key(label: str, fallback: str = "kolom") -> str:
    """Konversi label kolom/tabel kustom menjadi key snake_case."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", (label or "").strip().lower()).strip("_")
    return cleaned or fallback


def normalize_custom_column_type(raw_type: str) -> str:
    """Validasi tipe kolom tabel kustom (Teks, Angka, Tanggal, Rupiah)."""
    cleaned = (raw_type or "").strip().lower()
    if cleaned not in _CUSTOM_COLUMN_TYPE_MAP:
        raise ValueError(
            f"Tipe kolom '{raw_type}' tidak valid. "
            f"Pilih salah satu: {', '.join(CUSTOM_COLUMN_TYPES)}"
        )
    return _CUSTOM_COLUMN_TYPE_MAP[cleaned]


def normalize_custom_location(raw: Any) -> str:
    """Normalisasi lokasi untuk item tabel kustom tanpa mengisi nilai default diam-diam."""
    cleaned = str(raw or "").strip()
    if not cleaned or cleaned in ("-", "—"):
        return ""
    return normalize_mock_location(cleaned)


def validate_and_coerce_custom_values(
    columns: list[dict[str, Any]],
    raw_values: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validasi dan konversi nilai tiap kolom kustom sesuai tipe (Teks, Angka, Tanggal, Rupiah)."""
    incoming = dict(raw_values or {})
    col_by_key: dict[str, dict[str, Any]] = {}
    for col_def in columns:
        key = str(col_def.get("key") or "").strip()
        if key:
            col_by_key[key] = col_def

    normalized: dict[str, Any] = {}
    matched_raw_keys: set[str] = set()

    for key, col_def in col_by_key.items():
        label = str(col_def.get("label") or key).strip()
        col_type = normalize_custom_column_type(str(col_def.get("type") or "Teks"))
        raw_val: Any = None
        if key in incoming:
            raw_val = incoming[key]
            matched_raw_keys.add(key)
        else:
            for rk, rv in incoming.items():
                if rk.strip().lower() == label.lower():
                    raw_val = rv
                    matched_raw_keys.add(rk)
                    break

        if raw_val is None or (isinstance(raw_val, str) and not raw_val.strip()):
            normalized[key] = ""
            continue

        if col_type == "Teks":
            normalized[key] = str(raw_val).strip()
        elif col_type == "Angka":
            if isinstance(raw_val, bool):
                raise ValueError(f"Kolom '{label}' harus berupa angka")
            if isinstance(raw_val, (int, float)):
                normalized[key] = int(raw_val) if float(raw_val).is_integer() else float(raw_val)
            else:
                txt = str(raw_val).strip().replace(",", ".")
                try:
                    num = float(txt)
                except ValueError as exc:
                    raise ValueError(f"Kolom '{label}' harus berupa angka") from exc
                normalized[key] = int(num) if num.is_integer() else num
        elif col_type == "Rupiah":
            if isinstance(raw_val, bool):
                raise ValueError(f"Kolom '{label}' harus berupa nominal Rupiah")
            if isinstance(raw_val, (int, float)):
                if raw_val < 0:
                    raise ValueError(f"Kolom '{label}' tidak boleh negatif")
                normalized[key] = round(raw_val)
            else:
                txt = re.sub(r"(?i)rp\.?", "", str(raw_val)).strip()
                txt = txt.replace(" ", "").replace(".", "")
                if "," in txt:
                    txt = txt.split(",", 1)[0]
                if not txt or not re.fullmatch(r"\d+", txt):
                    raise ValueError(f"Kolom '{label}' harus berupa nominal Rupiah valid")
                normalized[key] = int(txt)
        elif col_type == "Tanggal":
            if isinstance(raw_val, date):
                normalized[key] = raw_val.isoformat()
            else:
                txt = str(raw_val).strip()
                try:
                    parsed_dt = date.fromisoformat(txt[:10])
                except ValueError as exc:
                    raise ValueError(
                        f"Kolom '{label}' harus berupa tanggal valid (YYYY-MM-DD)"
                    ) from exc
                normalized[key] = parsed_dt.isoformat()

    for rk, rv in incoming.items():
        if rk not in matched_raw_keys and rk not in normalized:
            normalized[rk] = rv

    return normalized


def format_custom_value_display(col_type: str, val: Any) -> str:
    """Format nilai kolom kustom untuk ditampilkan pada tabel, drawer, dan CSV."""
    if val is None or (isinstance(val, str) and not val.strip()):
        return ""
    clean_type = (col_type or "Teks").strip().lower()
    if clean_type == "rupiah":
        try:
            amount = round(float(val))
            return "Rp " + f"{amount:,}".replace(",", ".")
        except (TypeError, ValueError):
            return str(val).strip()
    if clean_type == "tanggal":
        return format_tanggal_id(str(val))
    return str(val).strip()


def build_custom_summary(
    columns: list[dict[str, Any]],
    custom_values: dict[str, Any],
) -> str:
    """Bangun ringkasan teks kolom kustom untuk tampilan di daftar induk Semua Aset."""
    parts: list[str] = []
    for col_def in columns:
        key = str(col_def.get("key") or "")
        label = str(col_def.get("label") or key)
        col_type = str(col_def.get("type") or "Teks")
        disp = format_custom_value_display(col_type, custom_values.get(key))
        if disp:
            parts.append(f"{label}: {disp}")
    return " | ".join(parts) if parts else "—"


def extract_semantic_custom_fields(
    columns: list[dict[str, Any]],
    custom_values: dict[str, Any],
) -> dict[str, Any]:
    """Ekstrak nilai kolom semantik (Nama, Lokasi, Keterangan) bila tersedia pada tabel."""
    nama_key: str | None = None
    lokasi_key: str | None = None
    ket_key: str | None = None
    first_nonempty = ""

    for col_def in columns:
        key = str(col_def.get("key") or "").strip()
        lbl_low = str(col_def.get("label") or key).strip().lower()
        key_low = key.lower()
        val_str = str(custom_values.get(key, "") or "").strip()
        if not first_nonempty and val_str:
            first_nonempty = val_str
        if nama_key is None and (
            lbl_low in ("nama", "nama barang", "nama aset", "nama item")
            or key_low in ("nama", "nama_barang", "nama_aset", "nama_item")
        ):
            nama_key = key
        if lokasi_key is None and ("lokasi" in lbl_low or "lokasi" in key_low):
            lokasi_key = key
        if ket_key is None and (
            "keterangan" in lbl_low
            or "catatan" in lbl_low
            or "keterangan" in key_low
            or "catatan" in key_low
        ):
            ket_key = key

    return {
        "has_nama_col": nama_key is not None,
        "nama": str(custom_values.get(nama_key, "") or "").strip() if nama_key else "",
        "first_nonempty": first_nonempty,
        "has_lokasi_col": lokasi_key is not None,
        "lokasi": str(custom_values.get(lokasi_key, "") or "").strip() if lokasi_key else "",
        "has_keterangan_col": ket_key is not None,
        "keterangan": str(custom_values.get(ket_key, "") or "").strip() if ket_key else "",
    }


def _find_mock_custom_table(table_id: int | None) -> dict[str, Any] | None:
    if table_id is None:
        return None
    for tbl in MOCK_CUSTOM_TABLES:
        if int(tbl.get("id", -1)) == table_id:
            return tbl
    return None


def _count_mock_custom_table_items(table_id: int) -> int:
    cnt = 0
    for asset in MOCK_ASSETS:
        tid = asset.get("custom_table_id")
        if tid is None:
            tid = (asset.get("attributes") or {}).get("custom_table_id")
        if tid is not None and int(tid) == table_id:
            cnt += 1
    return cnt


def _resolve_mock_columns_def(
    raw_columns: list[dict[str, Any]],
    existing_columns: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    if not raw_columns:
        raise ValueError("Minimal harus ada satu kolom pada tabel kustom")
    seen_labels: set[str] = set()
    used_keys: set[str] = set()
    for old_col in existing_columns or []:
        k_old = str(old_col.get("key") or "").strip()
        l_old = str(old_col.get("label") or "").strip()
        if k_old:
            used_keys.add(k_old)
        if l_old:
            seen_labels.add(l_old.lower())

    resolved: list[dict[str, str]] = []
    for raw_c in raw_columns:
        label = str(raw_c.get("label") or "").strip()
        if not label:
            raise ValueError("Nama kolom tidak boleh kosong")
        lbl_low = label.lower()
        if lbl_low in seen_labels:
            raise ValueError(f"Kolom '{label}' sudah ada pada tabel ini")
        seen_labels.add(lbl_low)
        col_type = normalize_custom_column_type(str(raw_c.get("type") or "Teks"))
        base_key = slugify_custom_key(str(raw_c.get("key") or label), fallback="kolom")
        key = base_key
        suffix = 2
        while key in used_keys:
            key = f"{base_key}_{suffix}"
            suffix += 1
        used_keys.add(key)
        resolved.append({"key": key, "label": label, "type": col_type})
    return resolved


def list_mock_custom_tables() -> list[dict[str, Any]]:
    """Kembalikan daftar seluruh definisi tabel kustom mock beserta jumlah barisnya."""
    result: list[dict[str, Any]] = []
    for tbl in MOCK_CUSTOM_TABLES:
        copied = deepcopy(tbl)
        copied["item_count"] = _count_mock_custom_table_items(int(copied["id"]))
        result.append(copied)
    return result


def create_mock_custom_table(
    nama: str,
    columns: list[dict[str, Any]],
) -> dict[str, Any]:
    """Buat definisi tabel kustom baru di data mock."""
    global _CUSTOM_TABLE_COUNTER
    clean_nama = (nama or "").strip()
    if not clean_nama:
        raise ValueError("Nama tabel tidak boleh kosong")
    for existing in MOCK_CUSTOM_TABLES:
        if str(existing.get("nama") or "").strip().lower() == clean_nama.lower():
            raise ValueError(f"Tabel dengan nama '{clean_nama}' sudah ada")

    resolved_cols = _resolve_mock_columns_def(columns)
    max_existing_id = max((int(t.get("id", 0)) for t in MOCK_CUSTOM_TABLES), default=0)
    _CUSTOM_TABLE_COUNTER = max(_CUSTOM_TABLE_COUNTER, max_existing_id) + 1
    new_id = _CUSTOM_TABLE_COUNTER

    used_slugs = {str(t.get("slug") or "") for t in MOCK_CUSTOM_TABLES}
    base_slug = slugify_custom_key(clean_nama, fallback="tabel")
    slug = base_slug
    suffix = 2
    while slug in used_slugs:
        slug = f"{base_slug}_{suffix}"
        suffix += 1

    now_iso = datetime.now(UTC).isoformat()
    table_rec: dict[str, Any] = {
        "id": new_id,
        "slug": slug,
        "nama": clean_nama,
        "columns": resolved_cols,
        "item_count": 0,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    MOCK_CUSTOM_TABLES.append(table_rec)
    return deepcopy(table_rec)


def add_mock_custom_table_column(
    table_id: int,
    label: str,
    col_type: str = "Teks",
) -> dict[str, Any]:
    """Tambah kolom baru ke tabel kustom mock tanpa mengubah data lama."""
    tbl = _find_mock_custom_table(table_id)
    if tbl is None:
        raise ValueError("Tabel kustom tidak ditemukan")

    existing_cols = list(tbl.get("columns") or [])
    new_cols = _resolve_mock_columns_def(
        [{"label": label, "type": col_type}],
        existing_columns=existing_cols,
    )
    tbl["columns"] = [*existing_cols, *new_cols]
    tbl["updated_at"] = datetime.now(UTC).isoformat()
    out = deepcopy(tbl)
    out["item_count"] = _count_mock_custom_table_items(int(tbl["id"]))
    return out


def update_mock_custom_table(
    table_id: int,
    nama: str | None = None,
    columns: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Perbarui nama atau daftar kolom tabel kustom mock tanpa menghilangkan data."""
    tbl = _find_mock_custom_table(table_id)
    if tbl is None:
        raise ValueError("Tabel kustom tidak ditemukan")

    item_cnt = _count_mock_custom_table_items(int(tbl["id"]))

    if nama is not None:
        clean_nama = nama.strip()
        if not clean_nama:
            raise ValueError("Nama tabel tidak boleh kosong")
        for existing in MOCK_CUSTOM_TABLES:
            if (
                int(existing.get("id", -1)) != int(tbl["id"])
                and str(existing.get("nama") or "").strip().lower() == clean_nama.lower()
            ):
                raise ValueError(f"Tabel dengan nama '{clean_nama}' sudah ada")
        tbl["nama"] = clean_nama
        for asset in MOCK_ASSETS:
            tid = asset.get("custom_table_id")
            if tid is None:
                tid = (asset.get("attributes") or {}).get("custom_table_id")
            if tid is not None and int(tid) == int(tbl["id"]):
                attrs = dict(asset.get("attributes") or {})
                attrs["kategori_kustom"] = clean_nama
                asset["attributes"] = attrs

    if columns is not None:
        old_keys = {str(c.get("key") or "") for c in (tbl.get("columns") or []) if c.get("key")}
        new_defs = _resolve_mock_columns_def(columns)
        new_keys = {c["key"] for c in new_defs}
        if item_cnt > 0 and not old_keys.issubset(new_keys):
            raise ValueError(
                "Kolom lama tidak boleh dihapus pada tabel yang sudah berisi data. "
                "Tambahkan kolom baru tanpa menghapus kolom lama."
            )
        tbl["columns"] = new_defs

    tbl["updated_at"] = datetime.now(UTC).isoformat()
    out = deepcopy(tbl)
    out["item_count"] = item_cnt
    return out


def delete_mock_custom_table(table_id: int) -> dict[str, Any]:
    """Hapus definisi tabel kustom mock hanya jika sudah kosong."""
    for idx, tbl in enumerate(MOCK_CUSTOM_TABLES):
        if int(tbl.get("id", -1)) == table_id:
            item_cnt = _count_mock_custom_table_items(int(tbl["id"]))
            if item_cnt > 0:
                raise ValueError(
                    f"Tabel '{tbl['nama']}' masih berisi {item_cnt} data dan tidak bisa dihapus. "
                    "Hapus seluruh item di dalamnya terlebih dahulu."
                )
            removed = MOCK_CUSTOM_TABLES.pop(idx)
            return {"status": "ok", "id": int(removed["id"]), "nama": str(removed["nama"])}
    raise ValueError("Tabel kustom tidak ditemukan")


_LEGACY_BLOK14_SET: set[str] = {
    "head office (blok 14)",
    "head office (office blok 14)",
}


def normalize_mock_location(raw: Any) -> str:
    """Samakan alias Blok 14 ke Blok 14; pertahankan Head Office dan Gudang."""
    cleaned = str(raw or "").strip()
    if not cleaned:
        return ""
    low = cleaned.lower()
    if low in _LEGACY_BLOK14_SET:
        return "Blok 14"
    return cleaned


def _location_matches_filter(item_lokasi: str, filter_lokasi: str) -> bool:
    item_norm = normalize_mock_location(item_lokasi).lower()
    filter_norm = normalize_mock_location(filter_lokasi).lower()
    if item_norm == filter_norm:
        return True
    alias_groups = {
        "blok 12": {
            "blok 12",
            "kantor blok 12",
            "mess (mess blok 12)",
            "office 437 (office blok 12)",
        },
        "blok 13": {"blok 13", "kantor blok 13", "white house (office blok 13)"},
        "blok 14": {
            "blok 14",
            "kantor blok 14",
            "head office (blok 14)",
            "head office (office blok 14)",
        },
        "ruko konter": {"ruko konter", "konter (ruko rinjani)"},
    }
    if filter_norm in alias_groups:
        return item_norm in alias_groups[filter_norm]
    return False


def _status_matches_filter(item_status: str, filter_status: str) -> bool:
    st_item = (item_status or "").strip().lower()
    st_f = (filter_status or "").strip().lower()
    if st_f in ("tidak digunakan", "cadangan", "backup"):
        return st_item in ("tidak digunakan", "cadangan", "backup")
    if st_f in ("perbaikan", "dalam perbaikan"):
        return st_item in ("perbaikan", "dalam perbaikan")
    return st_item == st_f


def _tab_matches(item: dict[str, Any], tab_field: str, tab_opt: str) -> bool:
    if tab_opt == "Semua":
        return True
    item_val = str(item.get(tab_field, "")).strip()
    if tab_field == "status":
        if tab_opt == "Digunakan":
            return item_val.lower() == "digunakan"
        if tab_opt == "Tidak Digunakan":
            return item_val.lower() != "digunakan"
    return item_val == tab_opt


def get_mock_computer_ids() -> list[str]:
    """Kembalikan daftar terurut ID Komputer (PC & SRV) untuk dropdown RAM, SSD/HDD, & UPS."""
    ids = {
        str(a.get("id_aset", "")).strip()
        for a in MOCK_ASSETS
        if str(a.get("kategori", "")).strip().lower() in ("komputer", "pc", "server")
        and str(a.get("id_aset", "")).strip()
    }
    return sorted(ids)


def _extract_ups_merk_from_name(nama_aset: str) -> str:
    """Ekstrak merk UPS dari nama aset lama jika atribut merk kosong."""
    text = (nama_aset or "").strip()
    if not text or text in ("-", "—"):
        return ""
    tokens = text.split()
    if tokens and tokens[0].upper() == "UPS":
        tokens = tokens[1:]
    for tok in tokens:
        clean_tok = tok.strip("(),-")
        if clean_tok and not any(ch.isdigit() for ch in clean_tok):
            return clean_tok
    return ""


def peek_next_asset_id(kategori: str, jenis: str = "") -> str:
    """Lihat kandidat ID Aset berikutnya (3 digit) untuk ditampilkan pada preview form."""
    prefix = get_prefix_for_category(kategori, jenis=jenis)
    current = _PREFIX_COUNTERS.get(prefix, 0)
    for item in MOCK_ASSETS:
        code = str(item.get("id_aset", ""))
        if code.startswith(f"{prefix}-"):
            num_part = code.split("-", 1)[1]
            if num_part.isdigit():
                current = max(current, int(num_part))
    _PREFIX_COUNTERS[prefix] = current
    return f"{prefix}-{current + 1:03d}"


def allocate_next_asset_id(kategori: str, jenis: str = "") -> str:
    """Alokasikan ID Aset baru secara permanen (tidak akan dipakai ulang)."""
    next_id = peek_next_asset_id(kategori, jenis=jenis)
    prefix = get_prefix_for_category(kategori, jenis=jenis)
    _PREFIX_COUNTERS[prefix] = _PREFIX_COUNTERS.get(prefix, 0) + 1
    return next_id


_MAINTENANCE_LOCKED_ATTRS = frozenset(
    {
        "terakhir_cleaning",
        "cleaning_berikutnya",
        "terakhir_service",
        "service_berikutnya",
        "has_maintenance_records",
    }
)


def _clean_date_attr_value(raw: Any) -> str:
    """Normalisasi atribut tanggal manual AC/Kendaraan ke ISO YYYY-MM-DD atau string kosong."""
    if raw is None:
        return ""
    text = str(raw).strip()
    if not text or text in ("-", "—"):
        return ""
    parsed = _parse_date_value(text)
    return parsed.isoformat() if parsed is not None else text


def flatten_asset_row(asset: dict[str, Any]) -> dict[str, Any]:
    """Ratakan dict `attributes` ke level atas untuk konsumsi `reusable_data_table`."""
    row = deepcopy(asset)
    attrs: dict[str, Any] = dict(row.get("attributes") or {})
    row["attributes"] = attrs
    for k, v in attrs.items():
        if k == "konektivitas":
            row[k] = list(v) if isinstance(v, list) else []
        elif k == "custom_values":
            row[k] = deepcopy(v) if isinstance(v, dict) else {}
        elif k == "custom_table_id":
            row[k] = int(v) if v not in (None, "", "—") else None
        else:
            row[k] = v if (v is not None and str(v).strip() != "") else "—"

    kat = str(row.get("kategori", ""))
    st = str(row.get("status", "Digunakan"))
    if kat == "Server":
        row["jenis"] = "Backup" if st in ("Cadangan", "Backup") else "Server"
    elif kat in ("Komputer", "PC"):
        row["jenis"] = (
            attrs.get("jenis")
            or ("Backup" if st in ("Cadangan", "Backup") else "Operasional")
        )

    row["lokasi"] = normalize_mock_location(row.get("lokasi")) or "—"
    row["sn_pid"] = row.get("sn_pid") or "—"
    row["digunakan_oleh"] = row.get("digunakan_oleh") or "—"
    row["catatan"] = row.get("catatan") or "—"
    if kat == "UPS":
        raw_merk = str(attrs.get("merk") or "").strip()
        nama_aset = str(row.get("nama_aset") or "")
        row["merk"] = raw_merk or _extract_ups_merk_from_name(nama_aset) or "—"
    row["merk_ukuran"] = (
        attrs.get("merk_ukuran")
        or row.get("nama_aset")
        or "—"
    )
    row["tipe_memori"] = (
        attrs.get("tipe_memori") or attrs.get("tipe") or "—"
    )
    row["jenis_aki"] = attrs.get("jenis_aki") or "Satu Aki"
    raw_watt = attrs.get("kapasitas_watt")
    raw_va = attrs.get("kapasitas_va")
    if raw_watt is not None and str(raw_watt).strip() not in ("", "—", "-"):
        row["kapasitas_watt"] = raw_watt
    elif raw_va is not None and str(raw_va).strip() not in ("", "—", "-"):
        row["kapasitas_watt"] = raw_va
    else:
        row["kapasitas_watt"] = "—"
    row["id_pc_terhubung"] = (
        attrs.get("id_pc_terhubung")
        or attrs.get("beban_perangkat")
        or row.get("parent_asset_id")
        or "—"
    )
    kat_low = kat.strip().lower()
    tag_u = str(row.get("id_aset") or "").strip().upper()
    has_maint_records = False
    if kat_low in ("ac", "kendaraan", "mobil", "motor") and tag_u:
        last_map, next_map, has_any = _get_mock_maintenance_dates({tag_u})
        has_maint_records = tag_u in has_any
        last_dt = last_map.get(tag_u)
        next_dt = next_map.get(tag_u)
        rel_last_iso = last_dt.isoformat() if isinstance(last_dt, date) else ""
        rel_next_iso = next_dt.isoformat() if isinstance(next_dt, date) else ""
    else:
        rel_last_iso = ""
        rel_next_iso = ""

    terakhir_cleaning_iso = (
        rel_last_iso
        if has_maint_records
        else _clean_date_attr_value(attrs.get("terakhir_cleaning"))
    )
    cleaning_berikutnya_iso = (
        rel_next_iso
        if has_maint_records
        else _clean_date_attr_value(attrs.get("cleaning_berikutnya"))
    )
    terakhir_service_iso = (
        rel_last_iso
        if has_maint_records
        else _clean_date_attr_value(attrs.get("terakhir_service"))
    )
    service_berikutnya_iso = (
        rel_next_iso
        if has_maint_records
        else _clean_date_attr_value(attrs.get("service_berikutnya"))
    )

    row["has_maintenance_records"] = has_maint_records
    if kat_low == "ac":
        attrs["has_maintenance_records"] = has_maint_records
        attrs["terakhir_cleaning"] = terakhir_cleaning_iso
        attrs["cleaning_berikutnya"] = cleaning_berikutnya_iso
    elif kat_low in ("kendaraan", "mobil", "motor"):
        attrs["has_maintenance_records"] = has_maint_records
        attrs["terakhir_service"] = terakhir_service_iso
        attrs["service_berikutnya"] = service_berikutnya_iso

    row["terakhir_cleaning"] = (
        format_tanggal_id(terakhir_cleaning_iso) if terakhir_cleaning_iso else "—"
    )
    row["cleaning_berikutnya"] = (
        format_tanggal_id(cleaning_berikutnya_iso) if cleaning_berikutnya_iso else "—"
    )
    row["ruangan"] = attrs.get("ruangan") or "—"
    row["jenis_kendaraan"] = attrs.get("jenis_kendaraan") or kat or "—"
    row["merk_tipe"] = attrs.get("merk_tipe") or row.get("nama_aset") or "—"
    row["plat_nomor"] = (
        attrs.get("plat_nomor") or attrs.get("nomor_polisi") or "—"
    )
    pajak_1 = str(attrs.get("pajak_tahunan") or attrs.get("masa_pajak") or "").strip()
    pajak_5 = str(attrs.get("pajak_5tahunan") or attrs.get("masa_stnk") or "").strip()
    if pajak_1 and pajak_5:
        row["masa_berlaku_pajak"] = (
            f"{format_tanggal_id(pajak_1)} / {format_tanggal_id(pajak_5)}"
        )
    elif pajak_1:
        row["masa_berlaku_pajak"] = format_tanggal_id(pajak_1)
    elif pajak_5:
        row["masa_berlaku_pajak"] = format_tanggal_id(pajak_5)
    else:
        row["masa_berlaku_pajak"] = "—"
    row["terakhir_service"] = (
        format_tanggal_id(terakhir_service_iso) if terakhir_service_iso else "—"
    )
    row["service_berikutnya"] = (
        format_tanggal_id(service_berikutnya_iso) if service_berikutnya_iso else "—"
    )
    row["jenis_furnitur"] = attrs.get("jenis_furnitur") or kat or "—"
    row["jenis_perangkat"] = attrs.get("jenis_perangkat") or kat or "—"
    row["ip_ssid"] = attrs.get("ip_ssid") or "—"
    raw_ct_id = row.get("custom_table_id")
    if raw_ct_id is None:
        raw_ct_id = attrs.get("custom_table_id")
    ct_id_int = int(raw_ct_id) if raw_ct_id not in (None, "", "—") else None
    raw_cv = row.get("custom_values")
    if not isinstance(raw_cv, dict):
        raw_cv = attrs.get("custom_values") if isinstance(attrs.get("custom_values"), dict) else {}
    ct_obj = _find_mock_custom_table(ct_id_int)
    ct_name = (
        str(ct_obj["nama"])
        if ct_obj is not None
        else str(attrs.get("kategori_kustom") or "").strip()
    )
    row["custom_table_id"] = ct_id_int
    row["custom_table_name"] = ct_name
    row["custom_values"] = deepcopy(raw_cv)
    row["kategori_kustom"] = ct_name or "Umum"
    if ct_obj is not None:
        row["ringkasan_kolom_kustom"] = build_custom_summary(
            list(ct_obj.get("columns") or []),
            raw_cv,
        )
    else:
        row["ringkasan_kolom_kustom"] = attrs.get("ringkasan_kolom_kustom") or "—"
    row["terkait_chips"] = list(row.get("terkait_chips") or [])
    row["tanggal_masuk_display"] = format_tanggal_id(
        str(row.get("tanggal_masuk_gudang", ""))
    )
    row["tanggal_keluar_display"] = format_tanggal_id(
        str(row.get("tanggal_keluar_gudang", ""))
    )
    if "ukuran_layar" in attrs:
        row["ukuran_layar_display"] = format_ukuran_layar(
            attrs.get("ukuran_layar")
        )
    else:
        row["ukuran_layar_display"] = "—"
    return row


def find_sn_duplicate(sn_pid: str, exclude_id: str = "") -> str | None:
    """Kembalikan id_aset yang sudah memakai sn_pid serupa, atau None jika belum ada."""
    cleaned = sn_pid.strip()
    if not cleaned or cleaned in ("-", "—"):
        return None
    for item in MOCK_ASSETS:
        if item["id_aset"] == exclude_id:
            continue
        existing = str(item.get("sn_pid", "")).strip()
        if existing and existing not in ("-", "—") and existing.lower() == cleaned.lower():
            return str(item["id_aset"])
    return None


def get_mock_category_counts() -> dict[str, int]:
    """Hitung jumlah unit untuk 13 Kategori Aset Baru (mendukung data lama)."""
    from itam_pro.services.category_config import CATEGORY_CONFIGS

    counts: dict[str, int] = {"all": len(MOCK_ASSETS)}
    for slug, cfg in CATEGORY_CONFIGS.items():
        inc = set(cfg["included_categories"])
        counts[slug] = sum(1 for a in MOCK_ASSETS if a.get("kategori") in inc)
    counts["pc"] = counts.get("komputer", 0)
    counts["server"] = sum(
        1 for a in MOCK_ASSETS if a.get("kategori") == "Server"
    )
    return counts


_GROUP_CATEGORY_MAP: dict[str, tuple[str, ...]] = {
    "perangkat-it": ("PC", "Laptop", "Server", "Monitor", "UPS"),
    "komponen-periferal": ("RAM", "SSD", "HDD", "SSD/HDD", "VGA", "PSU", "Keyboard", "Mouse"),
    "jaringan": ("Router", "Router/Switch", "Access Point", "CCTV", "Jaringan"),
    "kendaraan": ("Mobil", "Motor", "Kendaraan"),
    "peralatan-kantor": ("AC",),
    "furnitur": ("Meja", "Kursi", "Lemari", "Furnitur"),
    "lainnya": ("Lainnya", "Aset lain"),
}


def _is_warranty_expiring(asset: dict[str, Any], days: int = 30) -> bool:
    """True jika aset punya garansi_sampai yang berakhir dalam <= N hari."""
    raw_due = str(asset.get("garansi_sampai") or "").strip()
    if not raw_due or raw_due in ("-", "—"):
        return False
    try:
        due = date.fromisoformat(raw_due[:10])
    except ValueError:
        return False
    return 0 <= (due - date.today()).days <= days


_MONTH_NAME_TO_NUM: dict[str, int] = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "mei": 5,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "agu": 8,
    "ags": 8,
    "aug": 8,
    "sep": 9,
    "okt": 10,
    "oct": 10,
    "nov": 11,
    "des": 12,
    "dec": 12,
}


def _parse_date_value(raw: Any) -> date | None:
    """Parse tanggal dari date, ISO YYYY-MM-DD, atau DD MMM YYYY."""
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    if not text or text in ("-", "—"):
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        pass
    parts = text.split()
    if len(parts) == 3:
        try:
            day = int(parts[0])
            month = _MONTH_NAME_TO_NUM.get(parts[1][:3].lower())
            year = int(parts[2])
            if month:
                return date(year, month, day)
        except ValueError:
            return None
    return None


def _clean_kpi_text(val: Any) -> str:
    s = str(val or "").strip()
    return "" if s in ("-", "—") else s


def _format_location_names(locations: set[str]) -> str:
    """Format himpunan nama blok menjadi teks alami (mis. 'Blok 12 & Blok 14')."""
    order = {"Blok 12": 1, "Blok 13": 2, "Blok 14": 3, "Ruko Konter": 4}
    cleaned = sorted(
        {loc.strip() for loc in locations if loc and loc.strip() not in ("", "-", "—")},
        key=lambda x: (order.get(x, 99), x.lower()),
    )
    if not cleaned:
        return "—"
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} & {cleaned[1]}"
    return f"{', '.join(cleaned[:-1])} & {cleaned[-1]}"


def _get_mock_maintenance_dates(
    asset_ids: set[str],
) -> tuple[dict[str, date], dict[str, date], set[str]]:
    """Ambil tanggal terakhir (realisasi selesai terbaru) & berikutnya (jadwal terbuka terdekat)."""
    if not asset_ids:
        return {}, {}, set()
    try:
        from itam_pro.services.mock.maintenance_mock import (
            get_mock_asset_maintenance_summary,
        )
    except Exception:
        return {}, {}, set()

    maint_summary = get_mock_asset_maintenance_summary(asset_ids)
    last_map: dict[str, date] = {}
    next_map: dict[str, date] = {}
    has_any: set[str] = set()
    for tag_u, info in maint_summary.items():
        if info.get("has_records"):
            has_any.add(tag_u)
        if isinstance(info.get("last_date"), date):
            last_map[tag_u] = info["last_date"]
        if isinstance(info.get("next_date"), date):
            next_map[tag_u] = info["next_date"]
    return last_map, next_map, has_any


def compute_mock_category_kpi(
    slug: str,
    today: date | None = None,
) -> dict[str, Any]:
    """Hitung KPI Cards untuk 13 menu aset dari SELURUH data kategori (tanpa filter/paginasi)."""
    clean_slug = (slug or "").strip().lower()
    cfg = get_config_by_slug(clean_slug) if clean_slug else None
    if not cfg:
        return {"count": 0}

    ref_today = today or date.today()
    included = set(cfg["included_categories"])
    base_items = [flatten_asset_row(a) for a in MOCK_ASSETS if a.get("kategori") in included]
    total = len(base_items)

    if clean_slug == "komputer":
        ops = sum(1 for r in base_items if r.get("jenis") == "Operasional")
        srv = sum(1 for r in base_items if r.get("jenis") == "Server")
        bkp = sum(1 for r in base_items if r.get("jenis") == "Backup")
        pct = round((ops / total) * 100) if total > 0 else 0
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL UNIT KOMPUTER",
            "hero_val": str(total),
            "hero_sub": "seluruh PC, Server & Backup",
            "hero_pct": pct,
            "hero_pct_cap": "operasional",
            "hero_link": "Lihat semua PC →",
            "count": 3,
            "c1_label": "PC OPERASIONAL",
            "c1_val": str(ops),
            "c1_sub": "digunakan kerja harian",
            "c1_val_tone": "default",
            "c2_label": "UNIT SERVER",
            "c2_val": str(srv),
            "c2_sub": "server fisik aktif",
            "c2_val_tone": "default",
            "c3_label": "TOTAL PC BACKUP",
            "c3_val": str(bkp),
            "c3_sub": "unit cadangan siap pakai",
            "c3_val_tone": "default",
        }

    if clean_slug == "laptop":
        users: list[str] = []
        seen_users: set[str] = set()
        locs: set[str] = set()
        for r in base_items:
            u = _clean_kpi_text(r.get("digunakan_oleh"))
            if u and u.lower() not in seen_users:
                seen_users.add(u.lower())
                users.append(u)
            loc = normalize_mock_location(r.get("lokasi"))
            if _clean_kpi_text(loc):
                locs.add(loc)
        pct = round((len(users) / total) * 100) if total > 0 else 0
        if not users:
            user_sub = "belum ada pemegang"
        elif len(users) <= 3:
            user_sub = ", ".join(users)
        else:
            user_sub = f"{', '.join(users[:3])} +{len(users) - 3} lainnya"
        loc_display = _format_location_names(locs)
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL UNIT",
            "hero_val": str(total),
            "hero_sub": "unit laptop terdaftar",
            "hero_pct": pct,
            "hero_pct_cap": "aktif",
            "hero_link": "Lihat semua Laptop →",
            "count": 2,
            "c1_label": "PENGGUNA AKTIF",
            "c1_val": str(len(users)),
            "c1_sub": user_sub,
            "c1_val_tone": "default",
            "c2_label": "LOKASI PENEMPATAN",
            "c2_val": loc_display,
            "c2_sub": f"{len(locs)} area blok" if locs else "belum ada lokasi",
            "c2_val_tone": "default",
            "c3_label": "",
            "c3_val": "",
            "c3_sub": "",
            "c3_val_tone": "default",
        }

    if clean_slug == "monitor":
        used = sum(1 for r in base_items if str(r.get("status", "")).lower() == "digunakan")
        bkp = total - used
        pct = round((used / total) * 100) if total > 0 else 0
        port_counts: dict[str, int] = {}
        for r in base_items:
            raw_kon = r.get("konektivitas")
            ports = list(raw_kon) if isinstance(raw_kon, list) else []
            unique_ports = {
                str(x).strip().upper(): str(x).strip() for x in ports if str(x).strip()
            }
            for p in unique_ports.values():
                p_norm = "HDMI" if p.upper() == "HDMI" else p
                port_counts[p_norm] = port_counts.get(p_norm, 0) + 1
        port_priority = {"HDMI": 0, "VGA": 1, "DVI": 2, "DisplayPort": 3, "USB-C": 4}
        if port_counts:
            top_port, top_cnt = sorted(
                port_counts.items(),
                key=lambda kv: (-kv[1], port_priority.get(kv[0], 99), kv[0]),
            )[0]
            kon_sub = f"mendukung {top_port}"
        else:
            top_cnt = 0
            kon_sub = "belum ada data port"
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL MONITOR",
            "hero_val": str(total),
            "hero_sub": "keseluruhan unit monitor",
            "hero_pct": pct,
            "hero_pct_cap": "digunakan",
            "hero_link": "Lihat semua Monitor →",
            "count": 3,
            "c1_label": "MONITOR DIGUNAKAN",
            "c1_val": str(used),
            "c1_sub": "status Digunakan",
            "c1_val_tone": "default",
            "c2_label": "STOK BACKUP",
            "c2_val": str(bkp),
            "c2_sub": "tidak digunakan / backup",
            "c2_val_tone": "default",
            "c3_label": "KONEKTIVITAS UTAMA",
            "c3_val": str(top_cnt),
            "c3_sub": kon_sub,
            "c3_val_tone": "default",
        }

    if clean_slug in ("keyboard-mouse", "ssd-hdd", "ram", "ups"):
        used = sum(1 for r in base_items if str(r.get("status", "")).lower() == "digunakan")
        bkp = total - used
        pct = round((used / total) * 100) if total > 0 else 0
        cfg_map = {
            "keyboard-mouse": (
                "TOTAL PERANGKAT",
                "set/unit Keyboard & Mouse",
                "digunakan",
                "Lihat semua KBM →",
                "SEDANG DIGUNAKAN",
                "berstatus Digunakan",
                "STOK BACKUP",
                "cadangan pergantian cepat",
            ),
            "ssd-hdd": (
                "TOTAL PENYIMPANAN",
                "total unit penyimpanan",
                "terpasang",
                "Lihat semua Penyimpanan →",
                "TERPASANG DI PC",
                "terhubung ke ID Komputer",
                "STOK BACKUP (KOSONG)",
                "tersedia di blok / gudang",
            ),
            "ram": (
                "TOTAL KEPING RAM",
                "keseluruhan keping terdaftar",
                "terpasang",
                "Lihat semua RAM →",
                "RAM TERPASANG",
                "berstatus Digunakan pada PC",
                "STOK BACKUP",
                "tidak digunakan / backup",
            ),
            "ups": (
                "TOTAL UNIT UPS",
                "keseluruhan perangkat UPS",
                "aktif",
                "Lihat semua UPS →",
                "UPS AKTIF (TERHUBUNG PC)",
                "berstatus Digunakan",
                "STOK UPS BACKUP",
                "tidak digunakan / backup",
            ),
        }
        hl, hs, hpc, hlnk, c1l, c1s, c2l, c2s = cfg_map[clean_slug]
        return {
            "slug": clean_slug,
            "hero_label": hl,
            "hero_val": str(total),
            "hero_sub": hs,
            "hero_pct": pct,
            "hero_pct_cap": hpc,
            "hero_link": hlnk,
            "count": 2,
            "c1_label": c1l,
            "c1_val": str(used),
            "c1_sub": c1s,
            "c1_val_tone": "default",
            "c2_label": c2l,
            "c2_val": str(bkp),
            "c2_sub": c2s,
            "c2_val_tone": "default",
            "c3_label": "",
            "c3_val": "",
            "c3_sub": "",
            "c3_val_tone": "default",
        }

    if clean_slug == "ac":
        tags = {str(r.get("id_aset", "")).strip().upper() for r in base_items if r.get("id_aset")}
        _, next_maint_map, has_maint_set = _get_mock_maintenance_dates(tags)
        soon = 0
        overdue = 0
        for r in base_items:
            tag_u = str(r.get("id_aset", "")).strip().upper()
            attrs = r.get("attributes") or {}
            next_dt = (
                next_maint_map.get(tag_u)
                if tag_u in has_maint_set
                else _parse_date_value(
                    attrs.get("cleaning_berikutnya") or r.get("cleaning_berikutnya")
                )
            )
            if next_dt is None:
                continue
            diff = (next_dt - ref_today).days
            if diff < 0:
                overdue += 1
            elif 0 <= diff <= 14:
                soon += 1
        on_track_pct = round(((total - overdue) / total) * 100) if total > 0 else 0
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL UNIT AC",
            "hero_val": str(total),
            "hero_sub": "seluruh gedung / ruko",
            "hero_pct": on_track_pct,
            "hero_pct_cap": "tepat jadwal",
            "hero_link": "Lihat semua AC →",
            "count": 2,
            "c1_label": "PERLU CLEANING SEGERA",
            "c1_val": str(soon),
            "c1_sub": "jatuh tempo 0-14 hari",
            "c1_val_tone": "warning" if soon > 0 else "default",
            "c2_label": "TERLAMBAT CLEANING (OVERDUE)",
            "c2_val": str(overdue),
            "c2_sub": "melewati jadwal cleaning",
            "c2_val_tone": "danger" if overdue > 0 else "default",
            "c3_label": "",
            "c3_val": "",
            "c3_sub": "",
            "c3_val_tone": "default",
        }

    if clean_slug == "cctv":
        aktif = 0
        perbaikan = 0
        rusak = 0
        for r in base_items:
            st_low = str(r.get("status", "")).strip().lower()
            if st_low in ("aktif", "digunakan"):
                aktif += 1
            elif "perbaikan" in st_low:
                perbaikan += 1
            elif "rusak" in st_low:
                rusak += 1
        pct = round((aktif / total) * 100) if total > 0 else 0
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL KAMERA CCTV",
            "hero_val": str(total),
            "hero_sub": "titik kamera terdaftar",
            "hero_pct": pct,
            "hero_pct_cap": "aktif",
            "hero_link": "Lihat semua CCTV →",
            "count": 3,
            "c1_label": "STATUS AKTIF",
            "c1_val": str(aktif),
            "c1_sub": "beroperasi normal",
            "c1_val_tone": "default",
            "c2_label": "DALAM PERBAIKAN",
            "c2_val": str(perbaikan),
            "c2_sub": "sedang ditangani",
            "c2_val_tone": "warning" if perbaikan > 0 else "default",
            "c3_label": "STATUS RUSAK",
            "c3_val": str(rusak),
            "c3_sub": "prioritas penanganan",
            "c3_val_tone": "danger" if rusak > 0 else "default",
        }

    if clean_slug == "kendaraan":
        tags = {str(r.get("id_aset", "")).strip().upper() for r in base_items if r.get("id_aset")}
        last_maint_map, next_maint_map, has_maint_set = _get_mock_maintenance_dates(tags)
        tax_candidates: list[tuple[date, str, str]] = []
        next_srv_candidates: list[tuple[date, str]] = []
        last_srv_candidates: list[tuple[date, str]] = []
        safe_tax_units = 0

        for r in base_items:
            tag_u = str(r.get("id_aset", "")).strip().upper()
            attrs = r.get("attributes") or {}
            plat = (
                _clean_kpi_text(attrs.get("plat_nomor") or attrs.get("nomor_polisi"))
                or _clean_kpi_text(r.get("plat_nomor"))
                or _clean_kpi_text(r.get("sn_pid"))
                or str(r.get("id_aset", ""))
            )
            dt_1 = _parse_date_value(attrs.get("pajak_tahunan") or attrs.get("masa_pajak"))
            dt_5 = _parse_date_value(attrs.get("pajak_5tahunan") or attrs.get("masa_stnk"))
            unit_taxes: list[date] = []
            if dt_1 is not None:
                tax_candidates.append((dt_1, plat, "Tahunan"))
                unit_taxes.append(dt_1)
            if dt_5 is not None:
                tax_candidates.append((dt_5, plat, "5 Tahunan"))
                unit_taxes.append(dt_5)
            if not unit_taxes or min((d - ref_today).days for d in unit_taxes) > 30:
                safe_tax_units += 1

            next_srv = (
                next_maint_map.get(tag_u)
                if tag_u in has_maint_set
                else _parse_date_value(
                    attrs.get("service_berikutnya") or r.get("service_berikutnya")
                )
            )
            last_srv = (
                last_maint_map.get(tag_u)
                if tag_u in has_maint_set
                else _parse_date_value(attrs.get("terakhir_service") or r.get("terakhir_service"))
            )
            if next_srv is not None:
                next_srv_candidates.append((next_srv, plat))
            if last_srv is not None:
                last_srv_candidates.append((last_srv, plat))

        if tax_candidates:
            tax_candidates.sort(key=lambda t: (t[0], t[1]))
            nearest_dt, nearest_plat, nearest_kind = tax_candidates[0]
            diff = (nearest_dt - ref_today).days
            if diff < 0:
                tax_val = f"Terlambat {abs(diff)} Hari"
                tax_tone = "danger"
            elif diff == 0:
                tax_val = "Jatuh Tempo Hari Ini"
                tax_tone = "danger"
            elif diff <= 30:
                tax_val = f"{diff} Hari Lagi"
                tax_tone = "danger"
            else:
                tax_val = f"Aman {diff} Hari Lagi"
                tax_tone = "default"
            tax_date_label = format_tanggal_id(nearest_dt.isoformat())
            tax_sub = f"{nearest_plat} · {nearest_kind} ({tax_date_label})"
        else:
            tax_val = "—"
            tax_sub = "belum ada data pajak"
            tax_tone = "default"

        if next_srv_candidates:
            next_srv_candidates.sort(key=lambda t: (t[0], t[1]))
            ns_dt, ns_plat = next_srv_candidates[0]
            ns_val = format_tanggal_id(ns_dt.isoformat())
            ns_sub = f"{ns_plat} · bengkel berikutnya"
            ns_tone = "danger" if ns_dt < ref_today else "default"
        else:
            ns_val = "—"
            ns_sub = "bengkel berikutnya"
            ns_tone = "default"

        if last_srv_candidates:
            last_srv_candidates.sort(key=lambda t: (t[0], t[1]), reverse=True)
            ls_dt, ls_plat = last_srv_candidates[0]
            ls_val = format_tanggal_id(ls_dt.isoformat())
            ls_sub = f"{ls_plat} · terakhir masuk bengkel"
        else:
            ls_val = "—"
            ls_sub = "terakhir masuk bengkel"

        pct = round((safe_tax_units / total) * 100) if total > 0 else 0
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL KENDARAAN",
            "hero_val": str(total),
            "hero_sub": "mobil & motor operasional",
            "hero_pct": pct,
            "hero_pct_cap": "pajak aman",
            "hero_link": "Lihat semua Kendaraan →",
            "count": 3,
            "c1_label": "STATUS PAJAK",
            "c1_val": tax_val,
            "c1_sub": tax_sub,
            "c1_val_tone": tax_tone,
            "c2_label": "JADWAL SERVICE BERIKUTNYA",
            "c2_val": ns_val,
            "c2_sub": ns_sub,
            "c2_val_tone": ns_tone,
            "c3_label": "TERAKHIR SERVICE",
            "c3_val": ls_val,
            "c3_sub": ls_sub,
            "c3_val_tone": "default",
        }

    if clean_slug == "furnitur":
        baik = 0
        rusak_ringan = 0
        rusak_berat = 0
        for r in base_items:
            kd_low = str(r.get("kondisi", "")).strip().lower()
            if kd_low in ("baik", "baru", "normal"):
                baik += 1
            elif kd_low == "rusak ringan" or kd_low == "perlu servis":
                rusak_ringan += 1
            elif "rusak" in kd_low:
                rusak_berat += 1
        rusak_total = rusak_ringan + rusak_berat
        pct = round((baik / total) * 100) if total > 0 else 0
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL FURNITUR",
            "hero_val": str(total),
            "hero_sub": "Meja, Kursi & Lemari",
            "hero_pct": pct,
            "hero_pct_cap": "kondisi baik",
            "hero_link": "Lihat semua Furnitur →",
            "count": 2,
            "c1_label": "KONDISI BAIK",
            "c1_val": str(baik),
            "c1_sub": f"{pct}% layak pakai",
            "c1_val_tone": "default",
            "c2_label": "PERLU PERBAIKAN / GANTI",
            "c2_val": str(rusak_total),
            "c2_sub": f"{rusak_ringan} rusak ringan · {rusak_berat} rusak berat",
            "c2_val_tone": (
                "danger"
                if rusak_berat > 0
                else ("warning" if rusak_ringan > 0 else "default")
            ),
            "c3_label": "",
            "c3_val": "",
            "c3_sub": "",
            "c3_val_tone": "default",
        }

    if clean_slug == "jaringan":
        with_ip = 0
        b12 = 0
        b13 = 0
        b14 = 0
        ruko = 0
        rak_server = 0
        for r in base_items:
            if _clean_kpi_text(r.get("ip_ssid")):
                with_ip += 1
            loc = normalize_mock_location(r.get("lokasi"))
            if loc == "Blok 12":
                b12 += 1
            elif loc == "Blok 13":
                b13 += 1
            elif loc == "Blok 14":
                b14 += 1
            elif loc == "Ruko Konter" or "ruko" in loc.lower():
                ruko += 1
            ruangan = _clean_kpi_text(r.get("ruangan"))
            if "rak server" in ruangan.lower():
                rak_server += 1
        gedung = b12 + b13 + b14
        pct = round((with_ip / total) * 100) if total > 0 else 0
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL PERANGKAT JARINGAN",
            "hero_val": str(total),
            "hero_sub": "router, switch & access point",
            "hero_pct": pct,
            "hero_pct_cap": "ber-IP",
            "hero_link": "Lihat semua Jaringan →",
            "count": 3,
            "c1_label": "MEMILIKI IP / SSID",
            "c1_val": str(with_ip),
            "c1_sub": "dikonfigurasi aktif",
            "c1_val_tone": "default",
            "c2_label": "SEBARAN AREA GEDUNG",
            "c2_val": f"{gedung} Gedung · {ruko} Ruko",
            "c2_sub": f"Blok 12 ({b12}), 13 ({b13}), 14 ({b14}) vs Ruko ({ruko})",
            "c2_val_tone": "default",
            "c3_label": "TITIK PENEMPATAN UTAMA",
            "c3_val": str(rak_server),
            "c3_sub": "perangkat di area Rak Server",
            "c3_val_tone": "default",
        }

    if clean_slug == "lainnya":
        ordered_tables = sorted(
            MOCK_CUSTOM_TABLES,
            key=lambda t: (str(t.get("created_at") or ""), int(t.get("id", 0))),
            reverse=True,
        )
        table_by_id = {int(t["id"]): t for t in MOCK_CUSTOM_TABLES}
        latest_cat = str(ordered_tables[0]["nama"]) if ordered_tables else "—"

        complete_count = 0
        for r in base_items:
            has_note = bool(_clean_kpi_text(r.get("catatan")))
            has_loc = bool(_clean_kpi_text(r.get("lokasi")))
            if not (has_note or has_loc):
                cv = r.get("custom_values")
                if isinstance(cv, dict):
                    tid = r.get("custom_table_id")
                    tbl = table_by_id.get(int(tid)) if tid is not None else None
                    lbl_map = {
                        str(c.get("key") or ""): str(c.get("label") or "").lower()
                        for c in (tbl.get("columns") or [] if tbl else [])
                    }
                    for k, v in cv.items():
                        if not _clean_kpi_text(v):
                            continue
                        k_low = str(k).strip().lower()
                        lbl_low = lbl_map.get(k, k_low)
                        if any(
                            word in k_low or word in lbl_low
                            for word in ("keterangan", "catatan", "lokasi")
                        ):
                            has_note = True
                            break
            if has_note or has_loc:
                complete_count += 1

        complete_pct = round((complete_count / total) * 100) if total > 0 else 0
        return {
            "slug": clean_slug,
            "hero_label": "TOTAL KATEGORI KUSTOM",
            "hero_val": str(len(MOCK_CUSTOM_TABLES)),
            "hero_sub": "tabel kustom terdaftar",
            "hero_pct": complete_pct,
            "hero_pct_cap": "data lengkap",
            "hero_link": "Lihat semua Lainnya →",
            "count": 3,
            "c1_label": "TOTAL KESELURUHAN ITEM",
            "c1_val": str(total),
            "c1_sub": "baris data di semua tabel kustom",
            "c1_val_tone": "default",
            "c2_label": "KATEGORI TERBARU",
            "c2_val": latest_cat,
            "c2_sub": "tabel kustom terbaru ditambahkan",
            "c2_val_tone": "default",
            "c3_label": "KELENGKAPAN DATA",
            "c3_val": str(complete_count),
            "c3_sub": f"{complete_pct}% memiliki lokasi atau keterangan",
            "c3_val_tone": "default",
        }

    return {"count": 0}


_EXPORT_COL_SPECS: dict[str, tuple[str, str]] = {
    "id_aset": ("id_aset", "ID ASET"),
    "nama_aset": ("nama_aset", "NAMA ASET"),
    "kategori": ("kategori", "KATEGORI"),
    "sn_pid": ("sn_pid", "NOMOR SERI"),
    "digunakan_oleh": ("digunakan_oleh", "PENGGUNA"),
    "lokasi": ("lokasi", "LOKASI"),
    "status": ("status", "STATUS"),
    "kondisi": ("kondisi", "KONDISI"),
    "catatan": ("catatan", "KETERANGAN"),
    "os": ("os", "OPERASI SYSTEM"),
    "ram": ("ram", "RAM"),
    "vga": ("vga", "VGA"),
    "cpu": ("cpu", "PROCESSOR"),
    "mainboard": ("mainboard", "MAINBOARD"),
    "hdd_ssd": ("hdd_ssd", "SSD/HDD"),
    "merk": ("merk", "MERK"),
    "ukuran_layar": ("ukuran_layar_display", "UKURAN LAYAR"),
    "konektivitas": ("konektivitas", "KONEKTIVITAS"),
    "merk_ukuran": ("merk_ukuran", "MERK SERTA KAPASITAS"),
    "tipe_memori": ("tipe_memori", "TIPE"),
    "jenis_aki": ("jenis_aki", "KATEGORI AKI"),
    "kapasitas_watt": ("kapasitas_watt", "KAPASITAS (WATT)"),
    "id_pc_terhubung": ("id_pc_terhubung", "ID PC"),
    "terakhir_cleaning": ("terakhir_cleaning", "TERAKHIR CLEANING"),
    "cleaning_berikutnya": ("cleaning_berikutnya", "CLEANING BERIKUTNYA"),
    "ruangan": ("ruangan", "RUANGAN"),
    "jenis_kendaraan": ("jenis_kendaraan", "JENIS KENDARAAN"),
    "merk_tipe": ("merk_tipe", "MERK & TIPE"),
    "plat_nomor": ("plat_nomor", "PLAT NOMOR"),
    "pajak_tahunan": ("masa_berlaku_pajak", "MASA BERLAKU PAJAK"),
    "terakhir_service": ("terakhir_service", "TERAKHIR SERVICE"),
    "service_berikutnya": ("service_berikutnya", "SERVICE BERIKUTNYA"),
    "jenis_furnitur": ("jenis_furnitur", "JENIS FURNITUR"),
    "jenis_perangkat": ("jenis_perangkat", "JENIS PERANGKAT"),
    "ip_ssid": ("ip_ssid", "IP ADDRESS / SSID"),
    "kategori_kustom": ("kategori_kustom", "TABEL / KATEGORI KUSTOM"),
    "ringkasan_kolom_kustom": ("ringkasan_kolom_kustom", "DATA KOLOM KUSTOM"),
}

_EXPORT_COLUMNS_BY_SLUG_TAB: dict[tuple[str, str], list[str]] = {
    ("komputer", "Operasional"): [
        "id_aset",
        "digunakan_oleh",
        "os",
        "ram",
        "vga",
        "cpu",
        "mainboard",
        "hdd_ssd",
        "lokasi",
        "catatan",
    ],
    ("komputer", "Server"): [
        "id_aset",
        "nama_aset",
        "os",
        "ram",
        "vga",
        "cpu",
        "mainboard",
        "hdd_ssd",
        "lokasi",
        "catatan",
    ],
    ("komputer", "Backup"): [
        "id_aset",
        "ram",
        "vga",
        "cpu",
        "mainboard",
        "hdd_ssd",
        "lokasi",
        "catatan",
    ],
    ("laptop", ""): ["id_aset", "digunakan_oleh", "os", "merk", "lokasi", "catatan"],
    ("monitor", "Digunakan"): [
        "id_aset",
        "merk",
        "sn_pid",
        "ukuran_layar",
        "konektivitas",
        "digunakan_oleh",
        "lokasi",
        "catatan",
    ],
    ("monitor", "Tidak Digunakan"): [
        "id_aset",
        "merk",
        "sn_pid",
        "ukuran_layar",
        "konektivitas",
        "lokasi",
        "catatan",
    ],
    ("keyboard-mouse", "Digunakan"): ["id_aset", "merk", "digunakan_oleh", "lokasi", "catatan"],
    ("keyboard-mouse", "Tidak Digunakan"): ["id_aset", "merk", "lokasi", "catatan"],
    ("ssd-hdd", "Digunakan"): [
        "id_aset",
        "merk_ukuran",
        "tipe_memori",
        "sn_pid",
        "digunakan_oleh",
        "lokasi",
        "catatan",
    ],
    ("ssd-hdd", "Tidak Digunakan"): [
        "id_aset",
        "merk_ukuran",
        "tipe_memori",
        "sn_pid",
        "lokasi",
        "catatan",
    ],
    ("ram", "Digunakan"): [
        "id_aset",
        "merk_ukuran",
        "digunakan_oleh",
        "tipe_memori",
        "lokasi",
        "catatan",
    ],
    ("ram", "Tidak Digunakan"): [
        "id_aset",
        "merk_ukuran",
        "tipe_memori",
        "lokasi",
        "catatan",
    ],
    ("ups", "Digunakan"): [
        "id_aset",
        "merk",
        "jenis_aki",
        "kapasitas_watt",
        "id_pc_terhubung",
        "lokasi",
        "catatan",
    ],
    ("ups", "Tidak Digunakan"): [
        "id_aset",
        "merk",
        "jenis_aki",
        "kapasitas_watt",
        "lokasi",
        "catatan",
    ],
    ("ac", ""): [
        "id_aset",
        "merk",
        "terakhir_cleaning",
        "cleaning_berikutnya",
        "lokasi",
        "ruangan",
        "catatan",
    ],
    ("cctv", ""): ["id_aset", "merk", "lokasi", "ruangan", "status", "catatan"],
    ("kendaraan", ""): [
        "id_aset",
        "jenis_kendaraan",
        "merk_tipe",
        "plat_nomor",
        "pajak_tahunan",
        "terakhir_service",
        "service_berikutnya",
        "lokasi",
        "catatan",
    ],
    ("furnitur", "Digunakan"): [
        "id_aset",
        "jenis_furnitur",
        "digunakan_oleh",
        "kondisi",
        "lokasi",
        "catatan",
    ],
    ("furnitur", "Tidak Digunakan"): [
        "id_aset",
        "jenis_furnitur",
        "kondisi",
        "lokasi",
        "catatan",
    ],
    ("jaringan", ""): [
        "id_aset",
        "jenis_perangkat",
        "merk_tipe",
        "sn_pid",
        "ip_ssid",
        "lokasi",
        "ruangan",
        "catatan",
    ],
    ("lainnya", ""): [
        "id_aset",
        "kategori_kustom",
        "nama_aset",
        "ringkasan_kolom_kustom",
        "lokasi",
        "catatan",
    ],
}

_DEFAULT_EXPORT_BY_SLUG: dict[str, list[str]] = {
    "komputer": _EXPORT_COLUMNS_BY_SLUG_TAB[("komputer", "Operasional")],
    "laptop": _EXPORT_COLUMNS_BY_SLUG_TAB[("laptop", "")],
    "monitor": _EXPORT_COLUMNS_BY_SLUG_TAB[("monitor", "Digunakan")],
    "keyboard-mouse": _EXPORT_COLUMNS_BY_SLUG_TAB[("keyboard-mouse", "Digunakan")],
    "ssd-hdd": _EXPORT_COLUMNS_BY_SLUG_TAB[("ssd-hdd", "Digunakan")],
    "ram": _EXPORT_COLUMNS_BY_SLUG_TAB[("ram", "Digunakan")],
    "ups": _EXPORT_COLUMNS_BY_SLUG_TAB[("ups", "Digunakan")],
    "ac": _EXPORT_COLUMNS_BY_SLUG_TAB[("ac", "")],
    "cctv": _EXPORT_COLUMNS_BY_SLUG_TAB[("cctv", "")],
    "kendaraan": _EXPORT_COLUMNS_BY_SLUG_TAB[("kendaraan", "")],
    "furnitur": _EXPORT_COLUMNS_BY_SLUG_TAB[("furnitur", "Digunakan")],
    "jaringan": _EXPORT_COLUMNS_BY_SLUG_TAB[("jaringan", "")],
    "lainnya": _EXPORT_COLUMNS_BY_SLUG_TAB[("lainnya", "")],
}


def _get_mock_export_columns(slug: str, tab: str = "") -> list[tuple[str, str]]:
    clean_slug = (slug or "").strip().lower()
    clean_tab = (tab or "").strip()
    if (clean_slug, clean_tab) in _EXPORT_COLUMNS_BY_SLUG_TAB:
        col_keys = _EXPORT_COLUMNS_BY_SLUG_TAB[(clean_slug, clean_tab)]
    elif clean_slug in _DEFAULT_EXPORT_BY_SLUG:
        col_keys = _DEFAULT_EXPORT_BY_SLUG[clean_slug]
    else:
        col_keys = [
            "id_aset",
            "nama_aset",
            "kategori",
            "digunakan_oleh",
            "lokasi",
            "status",
            "kondisi",
            "sn_pid",
            "catatan",
        ]

    header_overrides: dict[tuple[str, str], str] = {
        ("komputer", "id_aset"): "ID ASET KOMPUTER",
        ("komputer", "digunakan_oleh"): "USER / PENGGUNA",
        ("komputer", "nama_aset"): "NAMA SERVER",
        ("laptop", "id_aset"): "ID ASET LAPTOP",
        ("laptop", "merk"): "MERK LAPTOP",
        ("monitor", "id_aset"): "ID ASET MONITOR",
        ("monitor", "merk"): "MERK MONITOR",
        ("ssd-hdd", "digunakan_oleh"): "DIGUNAKAN (ID ASET KOMPUTER)",
        ("ram", "merk_ukuran"): "MERK SERTA UKURAN RAM",
        ("ram", "digunakan_oleh"): "DIGUNAKAN (ID PC)",
        ("ram", "tipe_memori"): "TIPE RAM",
        ("ups", "id_aset"): "ID ASET UPS",
        ("ups", "merk"): "MERK UPS",
        ("ac", "merk"): "MERK AC",
        ("cctv", "merk"): "MERK CCTV",
        ("kendaraan", "merk_tipe"): "MERK TIPE KENDARAAN",
        ("furnitur", "digunakan_oleh"): "DIGUNAKAN (USER)",
        ("jaringan", "merk_tipe"): "MERK & TIPE MODEL",
        ("jaringan", "ruangan"): "RUANGAN / TITIK PENEMPATAN",
    }

    result: list[tuple[str, str]] = []
    for k in col_keys:
        attr_key, default_hdr = _EXPORT_COL_SPECS.get(k, (k, k.replace("_", " ").upper()))
        hdr = header_overrides.get((clean_slug, k), default_hdr)
        result.append((attr_key, hdr))
    return result


def _sanitize_mock_csv_cell(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        text = ", ".join(str(x).strip() for x in val if str(x).strip())
    else:
        text = str(val)
    if len(text) > 1 and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def export_mock_assets_csv(filters: dict[str, Any]) -> tuple[bytes, str]:
    """Hasilkan file CSV untuk seluruh baris sesuai filter dengan kolom khusus kategori."""
    slug = str(filters.get("category") or filters.get("slug") or "").strip().lower()
    tab = str(filters.get("tab") or "").strip()
    all_res = query_mock_assets(
        filters=filters,
        page=1,
        page_size=max(len(MOCK_ASSETS) + 10, 10000),
    )
    rows = all_res.get("items", [])

    active_ct: dict[str, Any] | None = None
    if slug == "lainnya":
        raw_ct_id = filters.get("custom_table_id")
        if raw_ct_id not in (None, "", "Semua", "all"):
            try:
                active_ct = _find_mock_custom_table(int(str(raw_ct_id).strip()))
            except ValueError:
                active_ct = None
        if active_ct is None and tab and tab not in ("Semua", "all"):
            for ct in MOCK_CUSTOM_TABLES:
                if str(ct["id"]) == tab or str(ct["nama"]).lower() == tab.lower():
                    active_ct = ct
                    break

    buf = io.StringIO()
    writer = csv.writer(buf)

    if active_ct is not None:
        ct_cols = list(active_ct.get("columns") or [])
        writer.writerow(
            ["ID ASET", *[str(c.get("label") or c.get("key") or "").upper() for c in ct_cols]]
        )
        for it in rows:
            cv = it.get("custom_values") if isinstance(it.get("custom_values"), dict) else {}
            writer.writerow(
                [
                    _sanitize_mock_csv_cell(it.get("id_aset", "")),
                    *[
                        _sanitize_mock_csv_cell(
                            format_custom_value_display(
                                str(c.get("type") or "Teks"),
                                cv.get(str(c.get("key") or ""), ""),
                            )
                        )
                        for c in ct_cols
                    ],
                ]
            )
        file_suffix = str(active_ct.get("slug") or "lainnya")
    else:
        cols = _get_mock_export_columns(slug, tab=tab)
        writer.writerow([hdr for _, hdr in cols])
        for it in rows:
            writer.writerow(
                [_sanitize_mock_csv_cell(it.get(attr_key, "")) for attr_key, _ in cols]
            )
        file_suffix = slug.replace("-", "_") if slug else "semua"

    filename = f"Export_Aset_{file_suffix}_ITAM_Pro.csv"
    return buf.getvalue().encode("utf-8-sig"), filename


def query_mock_assets(
    filters: dict[str, Any],
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    """Query terpusat untuk `/assets` dan `/assets?category=[slug]`."""
    slug = str(filters.get("category") or filters.get("slug") or "").strip().lower()
    group_key = str(filters.get("group", "")).strip().lower()
    search = str(filters.get("search", "")).strip().lower()
    tab_value = str(filters.get("tab", "")).strip()
    pengguna = str(filters.get("pengguna", "")).strip().lower()
    warranty = str(filters.get("warranty", "")).strip().lower()
    no_purchase = int(filters.get("no_purchase") or 0)
    sort_by = str(filters.get("sort_by", "")).strip()
    sort_dir = str(filters.get("sort_dir", "asc")).strip().lower()

    cfg = get_config_by_slug(slug) if slug else None
    allowed_group_cats = _GROUP_CATEGORY_MAP.get(group_key) if group_key else None

    base_items: list[dict[str, Any]] = []
    for raw in MOCK_ASSETS:
        if cfg and raw.get("kategori") not in cfg["included_categories"]:
            continue
        if allowed_group_cats is not None and raw.get("kategori") not in allowed_group_cats:
            continue
        base_items.append(flatten_asset_row(raw))

    # Hitung jumlah per tab sebelum filter tab diterapkan
    tab_counts: dict[str, int] = {}
    if cfg and cfg.get("tab_field"):
        t_field = cfg["tab_field"]
        for opt in cfg.get("tab_options", []):
            tab_counts[opt] = sum(1 for item in base_items if _tab_matches(item, t_field, opt))
    elif slug == "lainnya":
        for ct in MOCK_CUSTOM_TABLES:
            ct_id = int(ct["id"])
            ct_cnt = sum(1 for item in base_items if item.get("custom_table_id") == ct_id)
            tab_counts[str(ct_id)] = ct_cnt
            tab_counts[str(ct["nama"])] = ct_cnt

    target_ct_id: int | None = None
    if slug == "lainnya":
        raw_ct_id = filters.get("custom_table_id")
        if raw_ct_id not in (None, "", "Semua", "all"):
            try:
                target_ct_id = int(str(raw_ct_id).strip())
            except ValueError:
                target_ct_id = None
        if target_ct_id is None and tab_value and tab_value not in ("Semua", "all"):
            for ct in MOCK_CUSTOM_TABLES:
                if str(ct["id"]) == tab_value or str(ct["nama"]).lower() == tab_value.lower():
                    target_ct_id = int(ct["id"])
                    break

    filtered: list[dict[str, Any]] = []
    for item in base_items:
        if cfg and cfg.get("tab_field") and tab_value and tab_value != "Semua":
            t_field = cfg["tab_field"]
            if not _tab_matches(item, t_field, tab_value):
                continue
        if slug == "lainnya" and target_ct_id is not None:
            if item.get("custom_table_id") != target_ct_id:
                continue

        if pengguna and pengguna not in str(item.get("digunakan_oleh", "")).lower():
            continue

        if no_purchase == 1 and item.get("purchase_item_id"):
            continue

        if warranty == "expiring" and not _is_warranty_expiring(item, days=30):
            continue

        if search:
            cv_vals = item.get("custom_values")
            cv_str = (
                " ".join(str(v) for v in cv_vals.values())
                if isinstance(cv_vals, dict)
                else ""
            )
            haystack = " ".join(
                [
                    str(item.get("id_aset", "")),
                    str(item.get("nama_aset", "")),
                    str(item.get("kategori", "")),
                    str(item.get("sn_pid", "")),
                    str(item.get("digunakan_oleh", "")),
                    str(item.get("lokasi", "")),
                    str(item.get("catatan", "")),
                    str(item.get("custom_table_name", "")),
                    cv_str,
                    " ".join(str(v) for v in (item.get("attributes") or {}).values()),
                ]
            ).lower()
            if search not in haystack:
                continue

        # Filter atribut inti
        status_f = str(filters.get("status", "")).strip()
        if status_f.lower() in ("attention", "perlu_perhatian"):
            if item.get("status") not in (
                "Dalam Perbaikan",
                "Rusak",
                "Perbaikan",
            ) and item.get("kondisi") not in (
                "Perlu Servis",
                "Rusak",
                "Rusak Ringan",
                "Rusak Berat",
            ):
                continue

        core_ok = True
        for core_key in ("kategori", "kepemilikan", "lokasi", "kondisi", "status"):
            if core_key == "status" and status_f.lower() in ("attention", "perlu_perhatian"):
                continue
            f_val = str(filters.get(core_key, "")).strip()
            if not f_val:
                continue
            item_val_str = str(item.get(core_key, ""))
            if core_key == "lokasi":
                if not _location_matches_filter(item_val_str, f_val):
                    core_ok = False
                    break
            elif core_key == "status":
                if not _status_matches_filter(item_val_str, f_val):
                    core_ok = False
                    break
            elif item_val_str != f_val:
                core_ok = False
                break

        if core_ok:
            # Filter atribut dinamis per kategori
            attr_match = True
            attr_filters: dict[str, str] = filters.get("attr_filters") or {}
            for ak, aval in attr_filters.items():
                if not aval:
                    continue
                item_val = item.get(ak)
                if ak == "ukuran_layar":
                    if format_ukuran_layar(item_val) != aval and str(item_val) != aval:
                        attr_match = False
                        break
                elif isinstance(item_val, list):
                    if aval not in item_val:
                        attr_match = False
                        break
                elif str(item_val or "") != aval:
                    attr_match = False
                    break

            if attr_match:
                filtered.append(item)

    if sort_by:
        reverse = sort_dir == "desc"

        def _sort_key(x: dict[str, Any]) -> Any:
            val = x.get(sort_by, "")
            if sort_by == "ukuran_layar":
                try:
                    return float(str(val).replace('"', "").replace(",", "."))
                except ValueError:
                    return 0.0
            return str(val).lower()

        filtered.sort(key=_sort_key, reverse=reverse)

    total = len(filtered)
    start = max(0, (page - 1) * page_size)
    paginated = filtered[start : start + page_size]

    cat_counts = get_mock_category_counts()
    total_all = len(MOCK_ASSETS)
    in_use_cnt = sum(1 for a in MOCK_ASSETS if a.get("status") == "Digunakan")
    in_use_pct = round((in_use_cnt / total_all) * 100) if total_all > 0 else 0
    warranty_cnt = sum(1 for a in MOCK_ASSETS if _is_warranty_expiring(a, days=30))
    unlinked_cnt = sum(
        1 for a in MOCK_ASSETS if not a.get("purchase_item_id") and not a.get("purchase_id")
    )
    attention_cnt = sum(
        1
        for a in MOCK_ASSETS
        if a.get("status") in ("Dalam Perbaikan", "Rusak", "Perbaikan")
        or a.get("kondisi") in ("Perlu Servis", "Rusak", "Rusak Ringan", "Rusak Berat")
    )
    return {
        "items": paginated,
        "total": total,
        "page": page,
        "page_size": page_size,
        "tab_counts": tab_counts,
        "category_counts": cat_counts,
        "category_kpi": compute_mock_category_kpi(slug),
        "custom_tables": list_mock_custom_tables() if slug == "lainnya" else [],
        "group_counts": cat_counts,
        "subcategory_counts": {
            "pc": cat_counts.get("komputer", 0) + cat_counts.get("laptop", 0),
            "server": cat_counts.get("server", 0),
            "monitor": cat_counts.get("monitor", 0),
            "ups": cat_counts.get("ups", 0),
        },
        "summary": {
            "total": total_all,
            "digunakan": in_use_cnt,
            "in_use_percent": in_use_pct,
            "perlu_perhatian": attention_cnt,
            "garansi_segera_habis": warranty_cnt,
            "belum_terhubung_pembelian": unlinked_cnt,
        },
    }


def create_mock_assets(
    payload: dict[str, Any],
    count: int = 1,
) -> list[dict[str, Any]]:
    """Buat 1 atau N aset baru beserta `attributes` spesifikasinya."""
    created: list[dict[str, Any]] = []
    kategori = str(payload.get("kategori", "Lainnya"))
    attrs = deepcopy(payload.get("attributes") or {})
    attrs.pop("has_maintenance_records", None)
    for m_key in (
        "terakhir_cleaning",
        "cleaning_berikutnya",
        "terakhir_service",
        "service_berikutnya",
    ):
        if m_key in attrs:
            attrs[m_key] = _clean_date_attr_value(attrs[m_key])
    jenis_hint = str(attrs.get("jenis") or "")

    if kategori == "Server":
        attrs["jenis"] = "Server"
        jenis_hint = "Server"

    nama_aset = str(payload.get("nama_aset", "")).strip()
    if kategori == "Monitor" and not nama_aset:
        merk = str(attrs.get("merk", "")).strip()
        tipe = str(attrs.get("tipe_model", "")).strip()
        ukuran = format_ukuran_layar(attrs.get("ukuran_layar", ""))
        nama_aset = f"{merk} {tipe} {ukuran}".strip()

    lokasi_val = str(payload.get("lokasi", "")).strip()
    catatan_val = str(payload.get("catatan", "")).strip()
    raw_ct_id = payload.get("custom_table_id")
    if raw_ct_id is None:
        raw_ct_id = attrs.get("custom_table_id")
    ct_id_int = int(raw_ct_id) if raw_ct_id not in (None, "", "—") else None
    coerced_cv: dict[str, Any] = {}

    if kategori.strip().lower() == "lainnya" and ct_id_int is not None:
        ct_obj = _find_mock_custom_table(ct_id_int)
        if ct_obj is None:
            raise ValueError("Tabel kustom tidak ditemukan")
        raw_cv = payload.get("custom_values")
        if raw_cv is None and isinstance(attrs.get("custom_values"), dict):
            raw_cv = attrs.get("custom_values")
        coerced_cv = validate_and_coerce_custom_values(
            list(ct_obj.get("columns") or []),
            raw_cv if isinstance(raw_cv, dict) else {},
        )
        sem = extract_semantic_custom_fields(list(ct_obj.get("columns") or []), coerced_cv)
        nama_aset = (
            sem["nama"]
            if (sem["has_nama_col"] and sem["nama"])
            else (nama_aset or sem["first_nonempty"] or str(ct_obj["nama"]))
        )
        lokasi_val = (
            normalize_custom_location(sem["lokasi"])
            if sem["has_lokasi_col"]
            else normalize_custom_location(lokasi_val)
        )
        catatan_val = sem["keterangan"] if sem["has_keterangan_col"] else catatan_val
        attrs["custom_table_id"] = ct_id_int
        attrs["kategori_kustom"] = str(ct_obj["nama"])
        attrs["custom_values"] = deepcopy(coerced_cv)
        attrs["ringkasan_kolom_kustom"] = build_custom_summary(
            list(ct_obj.get("columns") or []),
            coerced_cv,
        )

    for _ in range(max(1, count)):
        new_id = allocate_next_asset_id(kategori, jenis=jenis_hint)
        record: dict[str, Any] = {
            "id_aset": new_id,
            "nama_aset": nama_aset,
            "kategori": kategori,
            "custom_table_id": ct_id_int,
            "custom_values": deepcopy(coerced_cv),
            "sn_pid": str(payload.get("sn_pid", "")).strip(),
            "tanggal_masuk_gudang": str(payload.get("tanggal_masuk_gudang", "")).strip(),
            "tanggal_keluar_gudang": str(payload.get("tanggal_keluar_gudang", "")).strip(),
            "kepemilikan": str(payload.get("kepemilikan", "")).strip(),
            "lokasi": lokasi_val,
            "kondisi": str(payload.get("kondisi", "")).strip(),
            "status": str(payload.get("status", "")).strip(),
            "digunakan_oleh": str(payload.get("digunakan_oleh", "")).strip(),
            "catatan": catatan_val,
            "parent_asset_id": payload.get("parent_asset_id"),
            "attributes": deepcopy(attrs),
        }
        MOCK_ASSETS.insert(0, record)
        created.append(flatten_asset_row(record))
    return created


def update_mock_asset(
    asset_id: str,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    """Perbarui satu record aset dan `attributes`-nya tanpa mengubah field lain diam-diam."""
    for idx, item in enumerate(MOCK_ASSETS):
        if item["id_aset"] == asset_id:
            kategori = (
                str(payload["kategori"])
                if "kategori" in payload and payload["kategori"] is not None
                else str(item["kategori"])
            )
            orig_attrs = deepcopy(item.get("attributes") or {})
            if "attributes" in payload and isinstance(payload["attributes"], dict):
                attrs = deepcopy(payload["attributes"])
            else:
                attrs = deepcopy(orig_attrs)
            attrs.pop("has_maintenance_records", None)

            tag_u = str(item.get("id_aset") or "").strip().upper()
            kat_check = kategori.strip().lower()
            maint_locked = False
            if kat_check in ("ac", "kendaraan", "mobil", "motor") and tag_u:
                _, _, has_any = _get_mock_maintenance_dates({tag_u})
                maint_locked = tag_u in has_any

            for m_key in (
                "terakhir_cleaning",
                "cleaning_berikutnya",
                "terakhir_service",
                "service_berikutnya",
            ):
                if maint_locked:
                    if m_key in orig_attrs:
                        attrs[m_key] = orig_attrs[m_key]
                    else:
                        attrs.pop(m_key, None)
                elif m_key in attrs:
                    attrs[m_key] = _clean_date_attr_value(attrs[m_key])

            raw_nama = payload.get("nama_aset")
            nama_aset = (
                str(raw_nama).strip()
                if raw_nama is not None and str(raw_nama).strip() != ""
                else str(item.get("nama_aset", "")).strip()
            )
            lokasi_val = (
                str(payload["lokasi"]).strip()
                if "lokasi" in payload
                else str(item.get("lokasi", ""))
            )
            catatan_val = (
                str(payload["catatan"]).strip()
                if "catatan" in payload
                else str(item.get("catatan", ""))
            )

            existing_ct_id = item.get("custom_table_id")
            if existing_ct_id is None:
                existing_ct_id = (item.get("attributes") or {}).get("custom_table_id")
            target_ct_raw = (
                payload["custom_table_id"]
                if "custom_table_id" in payload
                else existing_ct_id
            )
            target_ct_id = (
                int(target_ct_raw) if target_ct_raw not in (None, "", "—") else None
            )

            existing_cv = item.get("custom_values")
            if not isinstance(existing_cv, dict):
                existing_cv = (
                    dict((item.get("attributes") or {}).get("custom_values") or {})
                    if isinstance((item.get("attributes") or {}).get("custom_values"), dict)
                    else {}
                )
            final_cv = deepcopy(existing_cv)

            incoming_cv = payload.get("custom_values")
            if incoming_cv is None and isinstance(payload.get("attributes"), dict):
                if "custom_values" in payload["attributes"]:
                    incoming_cv = payload["attributes"]["custom_values"]

            if kategori.strip().lower() == "lainnya" and target_ct_id is not None and (
                incoming_cv is not None or "custom_table_id" in payload
            ):
                ct_obj = _find_mock_custom_table(target_ct_id)
                if ct_obj is None:
                    raise ValueError("Tabel kustom tidak ditemukan")
                merged_raw = dict(existing_cv)
                if isinstance(incoming_cv, dict):
                    merged_raw.update(incoming_cv)
                final_cv = validate_and_coerce_custom_values(
                    list(ct_obj.get("columns") or []),
                    merged_raw,
                )
                sem = extract_semantic_custom_fields(
                    list(ct_obj.get("columns") or []),
                    final_cv,
                )
                nama_aset = (
                    sem["nama"]
                    if (sem["has_nama_col"] and sem["nama"])
                    else (nama_aset or sem["first_nonempty"] or str(ct_obj["nama"]))
                )
                lokasi_val = (
                    normalize_custom_location(sem["lokasi"])
                    if sem["has_lokasi_col"]
                    else normalize_custom_location(lokasi_val)
                )
                catatan_val = (
                    sem["keterangan"] if sem["has_keterangan_col"] else catatan_val
                )
                attrs["custom_table_id"] = target_ct_id
                attrs["kategori_kustom"] = str(ct_obj["nama"])
                attrs["custom_values"] = deepcopy(final_cv)
                attrs["ringkasan_kolom_kustom"] = build_custom_summary(
                    list(ct_obj.get("columns") or []),
                    final_cv,
                )

            updated: dict[str, Any] = {
                **item,
                "nama_aset": nama_aset,
                "kategori": kategori,
                "sn_pid": (
                    str(payload["sn_pid"]).strip()
                    if "sn_pid" in payload
                    else str(item.get("sn_pid", ""))
                ),
                "tanggal_masuk_gudang": (
                    str(payload["tanggal_masuk_gudang"]).strip()
                    if "tanggal_masuk_gudang" in payload
                    else str(item.get("tanggal_masuk_gudang", ""))
                ),
                "tanggal_keluar_gudang": (
                    str(payload["tanggal_keluar_gudang"]).strip()
                    if "tanggal_keluar_gudang" in payload
                    else str(item.get("tanggal_keluar_gudang", ""))
                ),
                "kepemilikan": (
                    str(payload["kepemilikan"]).strip()
                    if "kepemilikan" in payload
                    else str(item.get("kepemilikan", ""))
                ),
                "lokasi": lokasi_val,
                "kondisi": (
                    str(payload["kondisi"]).strip()
                    if "kondisi" in payload
                    else str(item.get("kondisi", ""))
                ),
                "status": (
                    str(payload["status"]).strip()
                    if "status" in payload
                    else str(item.get("status", ""))
                ),
                "digunakan_oleh": (
                    str(payload["digunakan_oleh"]).strip()
                    if "digunakan_oleh" in payload
                    else str(item.get("digunakan_oleh", ""))
                ),
                "catatan": catatan_val,
                "attributes": attrs,
            }
            if (
                "custom_table_id" in item
                or "custom_table_id" in payload
                or target_ct_id is not None
            ):
                updated["custom_table_id"] = target_ct_id
            if (
                "custom_values" in item
                or "custom_values" in payload
                or incoming_cv is not None
                or (
                    kategori.strip().lower() == "lainnya"
                    and target_ct_id is not None
                )
            ):
                updated["custom_values"] = deepcopy(final_cv)
            MOCK_ASSETS[idx] = updated
            return flatten_asset_row(updated)
    return None


def delete_mock_asset(asset_id: str) -> bool:
    """Hapus satu unit aset dari `MOCK_ASSETS` (ID Aset tidak dipakai ulang)."""
    for idx, item in enumerate(MOCK_ASSETS):
        if item["id_aset"] == asset_id:
            MOCK_ASSETS.pop(idx)
            return True
    return False


__all__ = [
    "MOCK_ASSETS",
    "MOCK_CUSTOM_TABLES",
    "SEED_IDS",
    "add_mock_custom_table_column",
    "allocate_next_asset_id",
    "build_custom_summary",
    "compute_mock_category_kpi",
    "create_mock_assets",
    "create_mock_custom_table",
    "delete_mock_asset",
    "delete_mock_custom_table",
    "export_mock_assets_csv",
    "extract_semantic_custom_fields",
    "find_sn_duplicate",
    "flatten_asset_row",
    "format_custom_value_display",
    "format_tanggal_id",
    "format_ukuran_layar",
    "get_mock_category_counts",
    "get_mock_computer_ids",
    "list_mock_custom_tables",
    "normalize_custom_column_type",
    "normalize_custom_location",
    "normalize_mock_location",
    "peek_next_asset_id",
    "query_mock_assets",
    "slugify_custom_key",
    "update_mock_asset",
    "update_mock_custom_table",
    "validate_and_coerce_custom_values",
]
