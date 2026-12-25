"""
Daftar Master ITAM Pro (Single Source of Truth).
Nantinya disinkronkan dengan tabel master di Backend PostgreSQL.
"""

MASTER_KATEGORI: list[str] = [
    "Komputer",
    "Laptop",
    "Monitor",
    "Keyboard & Mouse",
    "SSD & HDD",
    "RAM",
    "UPS",
    "AC",
    "CCTV",
    "Kendaraan",
    "Furnitur",
    "Jaringan",
    "Lainnya",
]

MASTER_KEPEMILIKAN: list[str] = [
    "XML",
    "MBL",
]

MASTER_LOKASI: list[str] = [
    "Blok 12",
    "Blok 13",
    "Blok 14",
    "Ruko Konter",
]

MASTER_KONDISI: list[str] = [
    "Baru",
    "Baik",
    "Rusak Ringan",
    "Rusak Berat",
]

MASTER_KONDISI_FURNITUR: list[str] = [
    "Baik",
    "Rusak Ringan",
    "Rusak Berat",
]

MASTER_STATUS: list[str] = [
    "Digunakan",
    "Tidak Digunakan",
    "Aktif",
    "Perbaikan",
    "Rusak",
]

MASTER_STATUS_CCTV: list[str] = [
    "Aktif",
    "Perbaikan",
    "Rusak",
]

MASTER_STATUS_TABBED: list[str] = [
    "Digunakan",
    "Tidak Digunakan",
]

MASTER_JENIS_PC: list[str] = [
    "Operasional",
    "Server",
    "Backup",
]

MASTER_MERK_MONITOR: list[str] = [
    "LG",
    "Dell",
    "Samsung",
    "AOC",
    "HP",
]

MASTER_UKURAN_MONITOR: list[str] = [
    '18,5"',
    '19"',
    '21,5"',
    '23,8"',
    '24"',
    '27"',
]

MASTER_RESOLUSI_MONITOR: list[str] = [
    "1366 × 768",
    "1600 × 900",
    "1920 × 1080",
    "2560 × 1440",
]

MASTER_KONEKTIVITAS_MONITOR: list[str] = [
    "HDMI",
    "VGA",
    "DisplayPort",
    "DVI",
    "USB-C",
]

MASTER_STATUS_MONITOR: list[str] = [
    "Digunakan",
    "Backup",
]


# [TERBUKA]: Diisi setelah verifikasi fisik dari pemilik data (11C)
VM_HOST_ASSETS: list[dict] = []


def get_all_master_options() -> dict[str, list[str]]:
    """Kembalikan seluruh daftar opsi master untuk kebutuhan State dan Form."""
    return {
        "kategori": list(MASTER_KATEGORI),
        "kepemilikan": list(MASTER_KEPEMILIKAN),
        "lokasi": list(MASTER_LOKASI),
        "kondisi": list(MASTER_KONDISI),
        "kondisi_furnitur": list(MASTER_KONDISI_FURNITUR),
        "status": list(MASTER_STATUS),
        "status_cctv": list(MASTER_STATUS_CCTV),
        "status_tabbed": list(MASTER_STATUS_TABBED),
        "jenis_pc": list(MASTER_JENIS_PC),
        "merk_monitor": list(MASTER_MERK_MONITOR),
        "ukuran_monitor": list(MASTER_UKURAN_MONITOR),
        "resolusi_monitor": list(MASTER_RESOLUSI_MONITOR),
        "konektivitas_monitor": list(MASTER_KONEKTIVITAS_MONITOR),
        "status_monitor": list(MASTER_STATUS_MONITOR),
    }


__all__ = [
    "MASTER_JENIS_PC",
    "MASTER_KATEGORI",
    "MASTER_KEPEMILIKAN",
    "MASTER_KONDISI",
    "MASTER_KONDISI_FURNITUR",
    "MASTER_KONEKTIVITAS_MONITOR",
    "MASTER_LOKASI",
    "MASTER_MERK_MONITOR",
    "MASTER_RESOLUSI_MONITOR",
    "MASTER_STATUS",
    "MASTER_STATUS_CCTV",
    "MASTER_STATUS_MONITOR",
    "MASTER_STATUS_TABBED",
    "MASTER_UKURAN_MONITOR",
    "VM_HOST_ASSETS",
    "get_all_master_options",
]
