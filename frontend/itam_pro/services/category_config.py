"""
Pusat Konfigurasi Kategori Aset ITAM Pro (Single Source of Truth).
Mengatur slug, prefix ID, field atribut khusus, kolom tabel, tab, dan menu sidebar.
"""

from typing import Literal, NotRequired, Required, TypedDict

from itam_pro.components.tables.data_table import ColumnDef
from itam_pro.components.tables.filter_bar import ColumnToggleOption
from itam_pro.services.mock.master_data import (
    MASTER_KONEKTIVITAS_MONITOR,
    MASTER_MERK_MONITOR,
)

FieldType = Literal["text", "number", "select", "multiselect", "date"]


class CategoryFieldDef(TypedDict, total=False):
    key: Required[str]
    name: NotRequired[str]
    label: Required[str]
    type: Required[FieldType]
    unit: NotRequired[str]
    options: NotRequired[list[str]]
    required: Required[bool]
    show_in_list: Required[bool]
    filterable: Required[bool]
    placeholder: NotRequired[str]


class CategoryConfig(TypedDict, total=False):
    slug: Required[str]
    code: Required[str]
    name: Required[str]
    subtitle: Required[str]
    add_button_label: Required[str]
    pinned: Required[bool]
    included_categories: Required[list[str]]
    view_columns: Required[list[str]]
    tab_field: NotRequired[str]
    tab_options: NotRequired[list[str]]
    fields: Required[list[CategoryFieldDef]]


CATEGORY_PREFIX_MAP: dict[str, str] = {
    "Komputer": "PC",
    "Laptop": "LPT",
    "Monitor": "MON",
    "Keyboard & Mouse": "KBM",
    "SSD & HDD": "SSD",
    "RAM": "RAM",
    "UPS": "UPS",
    "AC": "AC",
    "CCTV": "CTV",
    "Kendaraan": "KND",
    "Furnitur": "FUR",
    "Jaringan": "NET",
    "Lainnya": "AST",
}

DEFAULT_VIEW_COLUMNS: list[str] = [
    "id_aset",
    "nama_aset",
    "kategori",
    "sn_pid",
    "kepemilikan",
    "lokasi",
    "kondisi",
    "status",
    "digunakan_oleh",
    "tanggal_masuk_gudang",
    "tanggal_keluar_gudang",
]


KOMPUTER_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "os",
        "label": "Operasi System",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "ram",
        "label": "RAM",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "vga",
        "label": "VGA",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "cpu",
        "label": "Processor",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "mainboard",
        "label": "Mainboard",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "hdd_ssd",
        "label": "SSD/HDD",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": False,
    },
]

LAPTOP_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "os",
        "label": "Operasi System",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "merk",
        "label": "Merk Laptop",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": True,
    },
]

MONITOR_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk",
        "label": "Merk Monitor",
        "type": "select",
        "options": MASTER_MERK_MONITOR,
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "ukuran_layar",
        "label": "Ukuran Layar",
        "type": "number",
        "unit": 'inci (")',
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "konektivitas",
        "label": "Konektivitas",
        "type": "multiselect",
        "options": MASTER_KONEKTIVITAS_MONITOR,
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
]

KBM_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk",
        "label": "Merk",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
]

SSD_RAM_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk_ukuran",
        "label": "Merk & Kapasitas",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "tipe_memori",
        "label": "Tipe",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
        "placeholder": "Contoh: SATA/M.2 atau DDR4/DDR5",
    },
]

UPS_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk",
        "label": "Merk UPS",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "jenis_aki",
        "label": "Kategori Aki",
        "type": "select",
        "options": ["Satu Aki", "Dua Aki"],
        "required": True,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "kapasitas_watt",
        "label": "Kapasitas (Watt)",
        "type": "number",
        "unit": "W",
        "required": True,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "id_pc_terhubung",
        "label": "ID PC",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": False,
    },
]

AC_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk",
        "label": "Merk AC",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "ruangan",
        "label": "Ruangan",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": False,
    },
]

CCTV_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk",
        "label": "Merk CCTV",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "ruangan",
        "label": "Ruangan",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": False,
    },
]

KENDARAAN_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "jenis_kendaraan",
        "label": "Jenis Kendaraan",
        "type": "select",
        "options": ["Motor", "Mobil"],
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "merk_tipe",
        "label": "Merk & Tipe",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "plat_nomor",
        "label": "Plat Nomor",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "pajak_tahunan",
        "label": "Pajak Tahunan",
        "type": "date",
        "required": True,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "pajak_5tahunan",
        "label": "Pajak 5 Tahunan",
        "type": "date",
        "required": True,
        "show_in_list": False,
        "filterable": False,
    },
]

FURNITUR_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "jenis_furnitur",
        "label": "Jenis Furnitur",
        "type": "select",
        "options": ["Meja", "Kursi", "Lemari"],
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
]

JARINGAN_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "jenis_perangkat",
        "label": "Jenis Perangkat",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "merk_tipe",
        "label": "Merk & Tipe",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "ip_ssid",
        "label": "IP Address / SSID",
        "type": "text",
        "required": False,
        "show_in_list": True,
        "filterable": False,
    },
    {
        "key": "ruangan",
        "label": "Ruangan / Penempatan",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": False,
    },
]

CATEGORY_CONFIGS: dict[str, CategoryConfig] = {
    "komputer": {
        "slug": "komputer",
        "code": "PC",
        "name": "Komputer",
        "subtitle": "Daftar unit Komputer",
        "add_button_label": "+ Tambah Komputer",
        "pinned": True,
        "included_categories": ["Komputer"],
        "view_columns": [
            "id_aset",
            "digunakan_oleh",
            "os",
            "ram",
            "vga",
            "cpu",
            "mainboard",
            "hdd_ssd",
        ],
        "tab_field": "kategori_sub",
        "tab_options": ["Operasional", "Server", "Backup"],
        "fields": KOMPUTER_FIELDS,
    },
    "laptop": {
        "slug": "laptop",
        "code": "LPT",
        "name": "Laptop",
        "subtitle": "Daftar unit Laptop",
        "add_button_label": "+ Tambah Laptop",
        "pinned": True,
        "included_categories": ["Laptop"],
        "view_columns": ["id_aset", "digunakan_oleh", "os", "merk", "lokasi", "catatan"],
        "fields": LAPTOP_FIELDS,
    },
    "monitor": {
        "slug": "monitor",
        "code": "MON",
        "name": "Monitor",
        "subtitle": "Daftar unit Monitor",
        "add_button_label": "+ Tambah Monitor",
        "pinned": True,
        "included_categories": ["Monitor"],
        "view_columns": [
            "id_aset",
            "merk",
            "sn_pid",
            "ukuran_layar",
            "konektivitas",
            "digunakan_oleh",
            "lokasi",
            "catatan",
        ],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": MONITOR_FIELDS,
    },
    "keyboard-mouse": {
        "slug": "keyboard-mouse",
        "code": "KBM",
        "name": "Keyboard & Mouse",
        "subtitle": "Daftar Keyboard dan Mouse",
        "add_button_label": "+ Tambah KBM",
        "pinned": True,
        "included_categories": ["Keyboard & Mouse"],
        "view_columns": ["merk", "digunakan_oleh", "lokasi", "catatan"],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": KBM_FIELDS,
    },
    "ssd-hdd": {
        "slug": "ssd-hdd",
        "code": "SSD",
        "name": "SSD & HDD",
        "subtitle": "Daftar penyimpanan",
        "add_button_label": "+ Tambah SSD/HDD",
        "pinned": True,
        "included_categories": ["SSD & HDD"],
        "view_columns": ["merk_ukuran", "sn_pid", "digunakan_oleh", "lokasi", "catatan"],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": SSD_RAM_FIELDS,
    },
    "ram": {
        "slug": "ram",
        "code": "RAM",
        "name": "RAM",
        "subtitle": "Daftar keping RAM",
        "add_button_label": "+ Tambah RAM",
        "pinned": True,
        "included_categories": ["RAM"],
        "view_columns": ["merk_ukuran", "digunakan_oleh", "tipe_memori", "lokasi", "catatan"],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": SSD_RAM_FIELDS,
    },
    "ups": {
        "slug": "ups",
        "code": "UPS",
        "name": "UPS",
        "subtitle": "Daftar perangkat UPS",
        "add_button_label": "+ Tambah UPS",
        "pinned": True,
        "included_categories": ["UPS"],
        "view_columns": [
            "id_aset",
            "merk",
            "jenis_aki",
            "kapasitas_watt",
            "id_pc_terhubung",
            "lokasi",
            "catatan",
        ],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": UPS_FIELDS,
    },
    "ac": {
        "slug": "ac",
        "code": "AC",
        "name": "AC",
        "subtitle": "Daftar unit pendingin ruangan",
        "add_button_label": "+ Tambah AC",
        "pinned": True,
        "included_categories": ["AC"],
        "view_columns": [
            "merk",
            "terakhir_cleaning",
            "cleaning_berikutnya",
            "lokasi",
            "ruangan",
            "catatan",
        ],
        "fields": AC_FIELDS,
    },
    "cctv": {
        "slug": "cctv",
        "code": "CTV",
        "name": "CCTV",
        "subtitle": "Daftar kamera pengawas",
        "add_button_label": "+ Tambah CCTV",
        "pinned": True,
        "included_categories": ["CCTV"],
        "view_columns": ["merk", "lokasi", "ruangan", "status", "catatan"],
        "fields": CCTV_FIELDS,
    },
    "kendaraan": {
        "slug": "kendaraan",
        "code": "KND",
        "name": "Kendaraan",
        "subtitle": "Daftar kendaraan operasional",
        "add_button_label": "+ Tambah Kendaraan",
        "pinned": True,
        "included_categories": ["Kendaraan"],
        "view_columns": [
            "jenis_kendaraan",
            "merk_tipe",
            "plat_nomor",
            "pajak_tahunan",
            "terakhir_service",
            "service_berikutnya",
            "catatan",
        ],
        "fields": KENDARAAN_FIELDS,
    },
    "furnitur": {
        "slug": "furnitur",
        "code": "FUR",
        "name": "Furnitur",
        "subtitle": "Daftar inventaris furnitur",
        "add_button_label": "+ Tambah Furnitur",
        "pinned": True,
        "included_categories": ["Furnitur"],
        "view_columns": ["jenis_furnitur", "digunakan_oleh", "kondisi", "lokasi", "catatan"],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": FURNITUR_FIELDS,
    },
    "jaringan": {
        "slug": "jaringan",
        "code": "NET",
        "name": "Jaringan",
        "subtitle": "Daftar perangkat jaringan",
        "add_button_label": "+ Tambah Jaringan",
        "pinned": True,
        "included_categories": ["Jaringan"],
        "view_columns": [
            "jenis_perangkat",
            "merk_tipe",
            "sn_pid",
            "ip_ssid",
            "lokasi",
            "ruangan",
            "catatan",
        ],
        "fields": JARINGAN_FIELDS,
    },
    "lainnya": {
        "slug": "lainnya",
        "code": "AST",
        "name": "Lainnya",
        "subtitle": "Daftar aset kustom lainnya",
        "add_button_label": "+ Tambah Kustom",
        "pinned": True,
        "included_categories": ["Lainnya"],
        "view_columns": ["nama_aset", "lokasi", "catatan"],
        "fields": [],
    },
}


DEFAULT_HIDDEN_COLUMNS_BY_SLUG: dict[str, list[str]] = {
    slug: [] for slug in CATEGORY_CONFIGS.keys()
}
DEFAULT_HIDDEN_COLUMNS_BY_SLUG[""] = []


def get_prefix_for_category(kategori: str) -> str:
    """Kembalikan kode prefix 3 huruf untuk kategori tertentu."""
    return CATEGORY_PREFIX_MAP.get(kategori, "AST")


def get_config_by_slug(slug: str) -> CategoryConfig | None:
    """Ambil konfigurasi kategori berdasarkan slug route."""
    return CATEGORY_CONFIGS.get(slug.lower().strip())


def get_config_for_category_name(kategori: str) -> CategoryConfig | None:
    """Cari konfigurasi berdasarkan nama kategori aset (mis. 'PC' atau 'Server' -> pc)."""
    for cfg in CATEGORY_CONFIGS.values():
        if kategori in cfg["included_categories"]:
            return cfg
    return None


def get_pinned_categories() -> list[CategoryConfig]:
    """Kembalikan daftar kategori dengan pinned=True untuk dirender di Sidebar."""
    return [cfg for cfg in CATEGORY_CONFIGS.values() if cfg["pinned"]]


def build_table_columns_for_slug(slug: str) -> list[ColumnDef]:
    """Bangun kolom data_table dinamis berdasarkan view_columns di konfigurasi kategori."""
    cfg = get_config_by_slug(slug)
    col_keys = cfg["view_columns"] if cfg else DEFAULT_VIEW_COLUMNS

    col_map: dict[str, ColumnDef] = {
        "id_aset": {
            "key": "id_aset",
            "header": "ASET ID",
            "width": "115px",
            "render_type": "mono_blue",
            "sticky_left": True,
            "sortable": True,
            "sort_key": "id_aset",
        },
        "nama_aset": {
            "key": "nama_aset",
            "header": "NAMA ASET",
            "width": "210px",
            "render_type": "bold",
            "sortable": True,
        },
        "kategori": {
            "key": "kategori",
            "header": "KATEGORI",
            "width": "120px",
            "render_type": "badge",
        },
        "sn_pid": {"key": "sn_pid", "header": "SN / PID", "width": "150px", "render_type": "text"},
        "digunakan_oleh": {
            "key": "digunakan_oleh",
            "header": "PENGGUNA / PENEMPATAN",
            "width": "200px",
            "render_type": "text",
        },
        "lokasi": {"key": "lokasi", "header": "LOKASI", "width": "150px", "render_type": "text"},
        "status": {
            "key": "status",
            "header": "STATUS",
            "width": "140px",
            "render_type": "status_badge",
        },
        "kondisi": {
            "key": "kondisi",
            "header": "KONDISI",
            "width": "130px",
            "render_type": "condition_badge",
        },
        "catatan": {
            "key": "catatan",
            "header": "KETERANGAN",
            "width": "180px",
            "render_type": "text",
        },
        "os": {"key": "os", "header": "OS", "width": "140px", "render_type": "text"},
        "ram": {"key": "ram", "header": "RAM", "width": "120px", "render_type": "text"},
        "vga": {"key": "vga", "header": "VGA", "width": "140px", "render_type": "text"},
        "cpu": {"key": "cpu", "header": "PROCESSOR", "width": "160px", "render_type": "text"},
        "mainboard": {
            "key": "mainboard",
            "header": "MAINBOARD",
            "width": "160px",
            "render_type": "text",
        },
        "hdd_ssd": {"key": "hdd_ssd", "header": "STORAGE", "width": "150px", "render_type": "text"},
        "merk": {"key": "merk", "header": "MERK", "width": "130px", "render_type": "text"},
        "ukuran_layar": {
            "key": "ukuran_layar_display",
            "header": "UKURAN",
            "width": "100px",
            "render_type": "text",
        },
        "konektivitas": {
            "key": "konektivitas",
            "header": "KONEKTIVITAS",
            "width": "160px",
            "render_type": "chips",
        },
        "merk_ukuran": {
            "key": "merk_ukuran",
            "header": "MERK & KAPASITAS",
            "width": "170px",
            "render_type": "text",
        },
        "tipe_memori": {
            "key": "tipe_memori",
            "header": "TIPE",
            "width": "110px",
            "render_type": "text",
        },
        "jenis_aki": {
            "key": "jenis_aki",
            "header": "JENIS AKI",
            "width": "130px",
            "render_type": "text",
        },
        "kapasitas_watt": {
            "key": "kapasitas_watt",
            "header": "KAPASITAS (W)",
            "width": "140px",
            "render_type": "inline_number",
        },
        "id_pc_terhubung": {
            "key": "id_pc_terhubung",
            "header": "ID PC",
            "width": "130px",
            "render_type": "mono_blue",
        },
        "terakhir_cleaning": {
            "key": "terakhir_cleaning",
            "header": "TERAKHIR CLEANING",
            "width": "160px",
            "render_type": "text",
        },
        "cleaning_berikutnya": {
            "key": "cleaning_berikutnya",
            "header": "CLEANING BERIKUTNYA",
            "width": "160px",
            "render_type": "text",
        },
        "ruangan": {"key": "ruangan", "header": "RUANGAN", "width": "150px", "render_type": "text"},
        "jenis_kendaraan": {
            "key": "jenis_kendaraan",
            "header": "JENIS",
            "width": "120px",
            "render_type": "text",
        },
        "merk_tipe": {
            "key": "merk_tipe",
            "header": "MERK & TIPE",
            "width": "170px",
            "render_type": "text",
        },
        "plat_nomor": {
            "key": "plat_nomor",
            "header": "PLAT NOMOR",
            "width": "130px",
            "render_type": "text",
        },
        "pajak_tahunan": {
            "key": "pajak_tahunan",
            "header": "PAJAK TAHUNAN",
            "width": "150px",
            "render_type": "text",
        },
        "terakhir_service": {
            "key": "terakhir_service",
            "header": "TERAKHIR SERVICE",
            "width": "160px",
            "render_type": "text",
        },
        "service_berikutnya": {
            "key": "service_berikutnya",
            "header": "SERVICE BERIKUTNYA",
            "width": "160px",
            "render_type": "text",
        },
        "jenis_furnitur": {
            "key": "jenis_furnitur",
            "header": "JENIS FURNITUR",
            "width": "140px",
            "render_type": "text",
        },
        "jenis_perangkat": {
            "key": "jenis_perangkat",
            "header": "JENIS PERANGKAT",
            "width": "150px",
            "render_type": "text",
        },
        "ip_ssid": {
            "key": "ip_ssid",
            "header": "IP / SSID",
            "width": "140px",
            "render_type": "text",
        },
    }

    result: list[ColumnDef] = []
    for k in col_keys:
        if k in col_map:
            result.append(col_map[k])
        else:
            # Fallback untuk field tak terdaftar
            result.append(
                {
                    "key": k,
                    "header": k.replace("_", " ").upper(),
                    "width": "150px",
                    "render_type": "text",
                }
            )

    # Selalu sisipkan tombol Aksi di ujung kanan
    result.append(
        {
            "key": "aksi",
            "header": "",
            "width": "60px",
            "render_type": "action_menu",
            "sticky_right": True,
        }
    )
    return result


def build_column_toggle_options(slug: str) -> list[ColumnToggleOption]:
    """Kembalikan daftar kolom yang dapat disembunyikan/ditampilkan via 'Atur kolom'."""
    cols = build_table_columns_for_slug(slug)
    return [
        {"key": c["key"], "label": str(c["header"])}
        for c in cols
        if not c.get("sticky_left", False)
    ]


__all__ = [
    "AC_FIELDS",
    "CATEGORY_CONFIGS",
    "CATEGORY_PREFIX_MAP",
    "CCTV_FIELDS",
    "DEFAULT_HIDDEN_COLUMNS_BY_SLUG",
    "DEFAULT_VIEW_COLUMNS",
    "FURNITUR_FIELDS",
    "JARINGAN_FIELDS",
    "KBM_FIELDS",
    "KENDARAAN_FIELDS",
    "KOMPUTER_FIELDS",
    "LAPTOP_FIELDS",
    "MONITOR_FIELDS",
    "SSD_RAM_FIELDS",
    "UPS_FIELDS",
    "CategoryConfig",
    "CategoryFieldDef",
    "FieldType",
    "build_column_toggle_options",
    "build_table_columns_for_slug",
    "get_config_by_slug",
    "get_config_for_category_name",
    "get_pinned_categories",
    "get_prefix_for_category",
]
