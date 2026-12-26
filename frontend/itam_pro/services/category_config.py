"""
Pusat Konfigurasi Kategori Aset ITAM Pro (Single Source of Truth).
Mengatur slug, prefix ID, field atribut khusus, kolom tabel, tab, dan menu sidebar.
"""

from typing import Literal, NotRequired, Required, TypedDict

from itam_pro.components.tables.data_table import ColumnDef
from itam_pro.components.tables.filter_bar import ColumnToggleOption
from itam_pro.services.mock.master_data import (
    MASTER_MERK_MONITOR,
)

FieldType = Literal["text", "number", "select", "multiselect", "date"]

CUSTOM_COLUMN_TYPES: list[str] = ["Teks", "Angka", "Tanggal", "Rupiah"]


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
    "PC": "PC",
    "Server": "SRV",
    "Laptop": "LTP",
    "Monitor": "MON",
    "Keyboard & Mouse": "KBM",
    "Keyboard": "KBM",
    "Mouse": "KBM",
    "SSD & HDD": "SSD",
    "SSD": "SSD",
    "HDD": "SSD",
    "SSD/HDD": "SSD",
    "RAM": "RAM",
    "UPS": "UPS",
    "AC": "AC",
    "CCTV": "CCTV",
    "Kendaraan": "KND",
    "Mobil": "KND",
    "Motor": "KND",
    "Furnitur": "FUR",
    "Meja": "FUR",
    "Kursi": "FUR",
    "Lemari": "FUR",
    "Jaringan": "NET",
    "Router": "NET",
    "Switch": "NET",
    "Router/Switch": "NET",
    "Access Point": "NET",
    "Aset lain": "AST",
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
        "options": ["HDMI", "VGA", "DVI"],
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

SSD_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk_ukuran",
        "label": "Merk serta Ukuran SSD/HDD",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "tipe_memori",
        "label": "Tipe SSD/HDD",
        "type": "select",
        "options": ["SATA", "M.2"],
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
]

RAM_FIELDS: list[CategoryFieldDef] = [
    {
        "key": "merk_ukuran",
        "label": "Merk serta Ukuran RAM",
        "type": "text",
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
    {
        "key": "tipe_memori",
        "label": "Tipe RAM",
        "type": "select",
        "options": ["DDR3", "DDR4", "DDR5"],
        "required": True,
        "show_in_list": True,
        "filterable": True,
    },
]

SSD_RAM_FIELDS = SSD_FIELDS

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
        "subtitle": "Inventaris Komputer Operasional, Server, dan Backup.",
        "add_button_label": "+ Tambah Komputer",
        "pinned": True,
        "included_categories": ["Komputer", "PC", "Server"],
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
        "tab_field": "jenis",
        "tab_options": ["Operasional", "Server", "Backup"],
        "fields": KOMPUTER_FIELDS,
    },
    "laptop": {
        "slug": "laptop",
        "code": "LTP",
        "name": "Laptop",
        "subtitle": "Inventaris unit Laptop operasional.",
        "add_button_label": "+ Tambah Laptop",
        "pinned": True,
        "included_categories": ["Laptop"],
        "view_columns": [
            "id_aset",
            "digunakan_oleh",
            "os",
            "merk",
            "lokasi",
            "catatan",
        ],
        "fields": LAPTOP_FIELDS,
    },
    "monitor": {
        "slug": "monitor",
        "code": "MON",
        "name": "Monitor",
        "subtitle": "Inventaris unit Monitor yang digunakan dan backup.",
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
        "subtitle": "Inventaris perangkat Keyboard dan Mouse.",
        "add_button_label": "+ Tambah KBM",
        "pinned": True,
        "included_categories": ["Keyboard & Mouse", "Keyboard", "Mouse"],
        "view_columns": ["merk", "digunakan_oleh", "lokasi", "catatan"],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": KBM_FIELDS,
    },
    "ssd-hdd": {
        "slug": "ssd-hdd",
        "code": "SSD",
        "name": "SSD & HDD",
        "subtitle": "Inventaris media penyimpanan SSD dan HDD.",
        "add_button_label": "+ Tambah SSD/HDD",
        "pinned": True,
        "included_categories": ["SSD & HDD", "SSD", "HDD", "SSD/HDD"],
        "view_columns": [
            "merk_ukuran",
            "tipe_memori",
            "sn_pid",
            "digunakan_oleh",
            "lokasi",
            "catatan",
        ],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": SSD_FIELDS,
    },
    "ram": {
        "slug": "ram",
        "code": "RAM",
        "name": "RAM",
        "subtitle": "Inventaris modul memori RAM.",
        "add_button_label": "+ Tambah RAM",
        "pinned": True,
        "included_categories": ["RAM"],
        "view_columns": [
            "merk_ukuran",
            "digunakan_oleh",
            "tipe_memori",
            "catatan",
        ],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": RAM_FIELDS,
    },
    "ups": {
        "slug": "ups",
        "code": "UPS",
        "name": "UPS",
        "subtitle": "Inventaris perangkat cadangan daya UPS.",
        "add_button_label": "+ Tambah UPS",
        "pinned": True,
        "included_categories": ["UPS"],
        "view_columns": [
            "id_aset",
            "merk",
            "jenis_aki",
            "kapasitas_watt",
            "id_pc_terhubung",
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
        "subtitle": "Inventaris unit pendingin ruangan (AC).",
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
        "code": "CCTV",
        "name": "CCTV",
        "subtitle": "Inventaris titik kamera pengawas CCTV.",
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
        "subtitle": "Inventaris kendaraan operasional Motor dan Mobil.",
        "add_button_label": "+ Tambah Kendaraan",
        "pinned": True,
        "included_categories": ["Kendaraan", "Mobil", "Motor"],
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
        "subtitle": "Inventaris Meja, Kursi, dan Lemari.",
        "add_button_label": "+ Tambah Furnitur",
        "pinned": True,
        "included_categories": ["Furnitur", "Meja", "Kursi", "Lemari"],
        "view_columns": [
            "jenis_furnitur",
            "digunakan_oleh",
            "kondisi",
            "lokasi",
            "catatan",
        ],
        "tab_field": "status",
        "tab_options": ["Digunakan", "Tidak Digunakan"],
        "fields": FURNITUR_FIELDS,
    },
    "jaringan": {
        "slug": "jaringan",
        "code": "NET",
        "name": "Jaringan",
        "subtitle": "Inventaris perangkat jaringan, router, switch, dan AP.",
        "add_button_label": "+ Tambah Jaringan",
        "pinned": True,
        "included_categories": [
            "Jaringan",
            "Router",
            "Switch",
            "Router/Switch",
            "Access Point",
        ],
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
        "subtitle": "Tabel kustom untuk aset di luar 12 menu utama.",
        "add_button_label": "+ Tambah Aset Kustom",
        "pinned": True,
        "included_categories": ["Lainnya", "Aset lain"],
        "view_columns": [
            "kategori_kustom",
            "nama_aset",
            "ringkasan_kolom_kustom",
            "lokasi",
            "catatan",
        ],
        "fields": [],
    },
}


DEFAULT_HIDDEN_COLUMNS_BY_SLUG: dict[str, list[str]] = {
    slug: [] for slug in CATEGORY_CONFIGS
}
DEFAULT_HIDDEN_COLUMNS_BY_SLUG[""] = []

_SUBTAB_COLUMNS: dict[tuple[str, str], list[str]] = {
    ("komputer", "Operasional"): [
        "id_aset",
        "digunakan_oleh",
        "os",
        "ram",
        "vga",
        "cpu",
        "mainboard",
        "hdd_ssd",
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
    ],
    ("komputer", "Backup"): [
        "id_aset",
        "ram",
        "vga",
        "cpu",
        "mainboard",
        "hdd_ssd",
    ],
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
    ("keyboard-mouse", "Digunakan"): [
        "merk",
        "digunakan_oleh",
        "lokasi",
        "catatan",
    ],
    ("keyboard-mouse", "Tidak Digunakan"): ["merk", "lokasi", "catatan"],
    ("ssd-hdd", "Digunakan"): [
        "merk_ukuran",
        "tipe_memori",
        "sn_pid",
        "digunakan_oleh",
        "lokasi",
        "catatan",
    ],
    ("ssd-hdd", "Tidak Digunakan"): [
        "merk_ukuran",
        "tipe_memori",
        "sn_pid",
        "lokasi",
        "catatan",
    ],
    ("ram", "Digunakan"): [
        "merk_ukuran",
        "digunakan_oleh",
        "tipe_memori",
        "catatan",
    ],
    ("ram", "Tidak Digunakan"): [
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
    ("furnitur", "Digunakan"): [
        "jenis_furnitur",
        "digunakan_oleh",
        "kondisi",
        "lokasi",
        "catatan",
    ],
    ("furnitur", "Tidak Digunakan"): [
        "jenis_furnitur",
        "kondisi",
        "lokasi",
        "catatan",
    ],
}


def get_prefix_for_category(kategori: str, jenis: str = "") -> str:
    """Kembalikan kode prefix resmi untuk kategori aset sesuai Keputusan 1."""
    clean_kat = (kategori or "").strip()
    clean_jenis = (jenis or "").strip().lower()
    if clean_kat.lower() in ("komputer", "pc") and clean_jenis == "server":
        return "SRV"
    if clean_kat in CATEGORY_PREFIX_MAP:
        return CATEGORY_PREFIX_MAP[clean_kat]
    for key, prefix in CATEGORY_PREFIX_MAP.items():
        if key.lower() == clean_kat.lower():
            return prefix
    return "AST"


def get_config_by_slug(slug: str) -> CategoryConfig | None:
    """Ambil konfigurasi kategori berdasarkan slug route."""
    return CATEGORY_CONFIGS.get(slug.lower().strip())


def get_config_for_category_name(kategori: str) -> CategoryConfig | None:
    """Cari konfigurasi berdasarkan nama kategori aset."""
    for cfg in CATEGORY_CONFIGS.values():
        if kategori in cfg["included_categories"]:
            return cfg
    return None


def get_pinned_categories() -> list[CategoryConfig]:
    """Kembalikan daftar kategori dengan pinned=True untuk dirender di Sidebar."""
    return [cfg for cfg in CATEGORY_CONFIGS.values() if cfg["pinned"]]


def build_table_columns_for_slug(
    slug: str,
    sub_tab: str = "",
) -> list[ColumnDef]:
    """Bangun kolom data_table sesuai menu aset dan sub-kategori (tab) aktif."""
    clean_slug = slug.lower().strip()
    cfg = get_config_by_slug(clean_slug)
    if (clean_slug, sub_tab) in _SUBTAB_COLUMNS:
        col_keys = _SUBTAB_COLUMNS[(clean_slug, sub_tab)]
    elif cfg:
        col_keys = cfg["view_columns"]
    else:
        col_keys = [
            "id_aset",
            "nama_aset",
            "kategori",
            "digunakan_oleh",
            "lokasi",
            "status",
            "catatan",
        ]

    id_header = {
        "komputer": "ID ASET KOMPUTER",
        "laptop": "ID ASET LAPTOP",
        "monitor": "ID ASET MONITOR",
        "ups": "ID ASET UPS",
    }.get(clean_slug, "ID ASET")

    user_header = {
        "komputer": "USER / PENGGUNA",
        "ssd-hdd": "DIGUNAKAN (ID ASET KOMPUTER)",
        "ram": "DIGUNAKAN (ID PC)",
        "furnitur": "DIGUNAKAN (USER)",
    }.get(clean_slug, "PENGGUNA")

    nama_header = "NAMA SERVER" if clean_slug == "komputer" else "NAMA ASET"
    sn_header = "NOMOR SERI" if clean_slug else "SN / PID"
    merk_header = {
        "laptop": "MERK LAPTOP",
        "monitor": "MERK MONITOR",
        "ups": "MERK UPS",
        "ac": "MERK AC",
        "cctv": "MERK CCTV",
    }.get(clean_slug, "MERK")
    merk_tipe_header = (
        "MERK & TIPE MODEL"
        if clean_slug == "jaringan"
        else ("MERK TIPE KENDARAAN" if clean_slug == "kendaraan" else "MERK & TIPE")
    )
    ruangan_header = (
        "RUANGAN / TITIK PENEMPATAN" if clean_slug == "jaringan" else "RUANGAN"
    )
    merk_ukuran_header = (
        "MERK SERTA UKURAN RAM"
        if clean_slug == "ram"
        else "MERK SERTA KAPASITAS"
    )
    tipe_header = "TIPE RAM" if clean_slug == "ram" else "TIPE"

    col_map: dict[str, ColumnDef] = {
        "id_aset": {
            "key": "id_aset",
            "header": id_header,
            "width": "135px",
            "render_type": "mono_blue",
            "sticky_left": True,
            "sortable": True,
            "sort_key": "id_aset",
        },
        "nama_aset": {
            "key": "nama_aset",
            "header": nama_header,
            "width": "210px",
            "render_type": "bold",
            "sortable": True,
        },
        "kategori": {
            "key": "kategori",
            "header": "KATEGORI",
            "width": "125px",
            "render_type": "badge",
        },
        "sn_pid": {
            "key": "sn_pid",
            "header": sn_header,
            "width": "150px",
            "render_type": "text",
        },
        "digunakan_oleh": {
            "key": "digunakan_oleh",
            "header": user_header,
            "width": "200px",
            "render_type": "text",
        },
        "lokasi": {
            "key": "lokasi",
            "header": "LOKASI",
            "width": "150px",
            "render_type": "text",
        },
        "status": {
            "key": "status",
            "header": "STATUS",
            "width": "135px",
            "render_type": "status_badge",
        },
        "kondisi": {
            "key": "kondisi",
            "header": "KONDISI",
            "width": "135px",
            "render_type": "condition_badge",
        },
        "catatan": {
            "key": "catatan",
            "header": "KETERANGAN",
            "width": "190px",
            "render_type": "text",
        },
        "os": {
            "key": "os",
            "header": "OPERASI SYSTEM",
            "width": "155px",
            "render_type": "text",
        },
        "ram": {
            "key": "ram",
            "header": "RAM",
            "width": "130px",
            "render_type": "text",
        },
        "vga": {
            "key": "vga",
            "header": "VGA",
            "width": "145px",
            "render_type": "text",
        },
        "cpu": {
            "key": "cpu",
            "header": "PROCESSOR",
            "width": "165px",
            "render_type": "text",
        },
        "mainboard": {
            "key": "mainboard",
            "header": "MAINBOARD",
            "width": "160px",
            "render_type": "text",
        },
        "hdd_ssd": {
            "key": "hdd_ssd",
            "header": "SSD/HDD",
            "width": "150px",
            "render_type": "text",
        },
        "merk": {
            "key": "merk",
            "header": merk_header,
            "width": "140px",
            "render_type": "text",
        },
        "ukuran_layar": {
            "key": "ukuran_layar_display",
            "header": "UKURAN LAYAR",
            "width": "120px",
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
            "header": merk_ukuran_header,
            "width": "185px",
            "render_type": "bold",
        },
        "tipe_memori": {
            "key": "tipe_memori",
            "header": tipe_header,
            "width": "120px",
            "render_type": "text",
        },
        "jenis_aki": {
            "key": "jenis_aki",
            "header": "KATEGORI AKI",
            "width": "135px",
            "render_type": "text",
        },
        "kapasitas_watt": {
            "key": "kapasitas_watt",
            "header": "KAPASITAS (WATT)",
            "width": "145px",
            "render_type": "text",
        },
        "id_pc_terhubung": {
            "key": "id_pc_terhubung",
            "header": "ID PC",
            "width": "140px",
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
            "width": "170px",
            "render_type": "text",
        },
        "ruangan": {
            "key": "ruangan",
            "header": ruangan_header,
            "width": "195px",
            "render_type": "text",
        },
        "jenis_kendaraan": {
            "key": "jenis_kendaraan",
            "header": "JENIS KENDARAAN",
            "width": "140px",
            "render_type": "badge",
        },
        "merk_tipe": {
            "key": "merk_tipe",
            "header": merk_tipe_header,
            "width": "185px",
            "render_type": "bold",
        },
        "plat_nomor": {
            "key": "plat_nomor",
            "header": "PLAT NOMOR",
            "width": "130px",
            "render_type": "mono_blue",
        },
        "pajak_tahunan": {
            "key": "masa_berlaku_pajak",
            "header": "MASA BERLAKU PAJAK",
            "width": "185px",
            "render_type": "text",
        },
        "terakhir_service": {
            "key": "terakhir_service",
            "header": "TERAKHIR SERVICE",
            "width": "155px",
            "render_type": "text",
        },
        "service_berikutnya": {
            "key": "service_berikutnya",
            "header": "SERVICE BERIKUTNYA",
            "width": "165px",
            "render_type": "text",
        },
        "jenis_furnitur": {
            "key": "jenis_furnitur",
            "header": "JENIS FURNITUR",
            "width": "145px",
            "render_type": "badge",
        },
        "jenis_perangkat": {
            "key": "jenis_perangkat",
            "header": "JENIS PERANGKAT",
            "width": "150px",
            "render_type": "badge",
        },
        "ip_ssid": {
            "key": "ip_ssid",
            "header": "IP ADDRESS / SSID",
            "width": "155px",
            "render_type": "text",
        },
        "kategori_kustom": {
            "key": "kategori_kustom",
            "header": "TABEL / KATEGORI KUSTOM",
            "width": "175px",
            "render_type": "badge",
        },
        "ringkasan_kolom_kustom": {
            "key": "ringkasan_kolom_kustom",
            "header": "DATA KOLOM KUSTOM",
            "width": "240px",
            "render_type": "text",
        },
    }

    result: list[ColumnDef] = []
    for k in col_keys:
        if k in col_map:
            result.append(col_map[k])
        else:
            result.append(
                {
                    "key": k,
                    "header": k.replace("_", " ").upper(),
                    "width": "150px",
                    "render_type": "text",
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
    "CUSTOM_COLUMN_TYPES",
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
