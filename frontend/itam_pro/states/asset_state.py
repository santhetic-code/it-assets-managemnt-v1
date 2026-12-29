"""
State Generik Inventaris Aset ITAM Pro (Tahap 6c-1).
Menangani halaman `/assets` (Semua Aset) dan `/assets/c/[slug]` (View Kategori)
berdasarkan konfigurasi di `services/category_config.py`.
Dioptimalkan dengan @rx.var(cache=True) & O(1) short-circuit lookup.
"""

import json
import math
from datetime import date
from typing import Any, TypedDict

import reflex as rx

from itam_pro.config import USE_MOCK
from itam_pro.services.api_client import api_client
from itam_pro.services.category_config import (
    CATEGORY_CONFIGS,
    CUSTOM_COLUMN_TYPES,
    DEFAULT_HIDDEN_COLUMNS_BY_SLUG,
    CategoryFieldDef,
    get_config_by_slug,
    get_config_for_category_name,
)
from itam_pro.services.mock.master_data import (
    MASTER_JENIS_PC,
    MASTER_KATEGORI,
    MASTER_KEPEMILIKAN,
    MASTER_KONDISI,
    MASTER_KONEKTIVITAS_MONITOR,
    MASTER_LOKASI,
    MASTER_MERK_MONITOR,
    MASTER_RESOLUSI_MONITOR,
    MASTER_STATUS,
    MASTER_STATUS_CCTV,
    MASTER_STATUS_TABBED,
    MASTER_UKURAN_MONITOR,
)
from itam_pro.services.mock.seed import (
    _extract_ups_merk_from_name,
    build_custom_summary,
    compute_mock_category_kpi,
    extract_semantic_custom_fields,
    format_custom_value_display,
    format_ukuran_layar,
    normalize_custom_location,
    validate_and_coerce_custom_values,
)
from itam_pro.services.router_utils import get_current_params, get_current_raw_path


class CustomTableRowDef(TypedDict):
    id_aset: str
    nama_aset: str
    cells: list[str]


_LEGACY_BLOK14_LOCATIONS: set[str] = {
    "head office (blok 14)",
    "head office (office blok 14)",
}


def _to_plain(val: Any) -> Any:
    """Konversi rekursif dict/list agar bebas dari proxy state Reflex."""
    if isinstance(val, dict):
        return {str(k): _to_plain(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_to_plain(v) for v in val]
    return val


_MAINTENANCE_DATE_ATTRS = frozenset(
    {
        "terakhir_cleaning",
        "cleaning_berikutnya",
        "terakhir_service",
        "service_berikutnya",
    }
)

_MONTH_ID_TO_NUM: dict[str, int] = {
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


def _clean_display(val: Any) -> str:
    """Bersihkan nilai placeholder tampilan ('—', '-') menjadi string kosong."""
    if val is None:
        return ""
    text = str(val).strip()
    return "" if text in ("—", "-") else text


def _to_iso_date_str(val: Any) -> str:
    """Konversi nilai tanggal (ISO atau DD MMM YYYY) ke YYYY-MM-DD untuk input form."""
    cleaned = _clean_display(val)
    if not cleaned:
        return ""
    try:
        return date.fromisoformat(cleaned[:10]).isoformat()
    except ValueError:
        pass
    parts = cleaned.split()
    if len(parts) == 3:
        try:
            day = int(parts[0])
            month = _MONTH_ID_TO_NUM.get(parts[1][:3].lower())
            year = int(parts[2])
            if month:
                return date(year, month, day).isoformat()
        except ValueError:
            return cleaned
    return cleaned


def _parse_ups_pc_list(raw: Any) -> list[str]:
    """Ubah string/list ID PC pada UPS menjadi daftar unik terurut tanpa kehilangan nilai lama."""
    if isinstance(raw, list):
        items = [str(x).strip() for x in raw]
    else:
        cleaned = _clean_display(raw)
        if not cleaned or cleaned.upper() == "BACKUP":
            return []
        items = [p.strip() for p in cleaned.split(",")]
    result: list[str] = []
    for entry in items:
        if entry and entry not in ("-", "—") and entry not in result:
            result.append(entry)
    return result


_DEFAULT_SIDEBAR_COUNTS: dict[str, int] = {
    "all": 0,
    "komputer": 0,
    "laptop": 0,
    "monitor": 0,
    "keyboard-mouse": 0,
    "ssd-hdd": 0,
    "ram": 0,
    "ups": 0,
    "ac": 0,
    "cctv": 0,
    "kendaraan": 0,
    "furnitur": 0,
    "jaringan": 0,
    "lainnya": 0,
}

_EMPTY_CATEGORY_KPI: dict[str, Any] = {
    "slug": "",
    "hero_label": "",
    "hero_val": "0",
    "hero_sub": "",
    "hero_pct": 0,
    "hero_pct_cap": "",
    "hero_link": "",
    "count": 0,
    "c1_label": "",
    "c1_val": "",
    "c1_sub": "",
    "c1_val_tone": "default",
    "c2_label": "",
    "c2_val": "",
    "c2_sub": "",
    "c2_val_tone": "default",
    "c3_label": "",
    "c3_val": "",
    "c3_sub": "",
    "c3_val_tone": "default",
}


class AssetState(rx.State):
    """State tunggal untuk seluruh tampilan inventaris aset dan DynamicForm."""

    # Konteks kelompok utama & subkategori saat ini
    active_group: str = "all"
    current_slug: str = ""
    active_kpi_card: str = "total"  # "total" | "attention" | "warranty" | "no_purchase"
    is_loading: bool = False

    # Data tabel & paginasi
    items: list[dict[str, Any]] = []
    total: int = 0
    page: int = 1
    page_size: int = 10

    # Tab & Sort
    active_tab: str = ""
    tab_counts: dict[str, int] = {}
    sort_by: str = ""
    sort_dir: str = "asc"

    # Counts seragam untuk Kartu, Baris Kategori, dan Sidebar (Seksi 7 & 8)
    sidebar_counts: dict[str, int] = dict(_DEFAULT_SIDEBAR_COUNTS)
    category_kpi: dict[str, Any] = dict(_EMPTY_CATEGORY_KPI)
    summary_counts: dict[str, int] = {
        "total": 77,
        "digunakan": 63,
        "in_use_percent": 82,
        "perlu_perhatian": 0,
        "garansi_segera_habis": 0,
        "belum_terhubung_pembelian": 77,
    }

    # Filter Inti
    search_query: str = ""
    kategori_filter: str = ""
    kepemilikan_filter: str = ""
    lokasi_filter: str = ""
    kondisi_filter: str = ""
    status_filter: str = ""
    pengguna_filter: str = ""
    warranty_filter: str = ""
    no_purchase_filter: int = 0

    # Filter Atribut Kategori
    attr_filters: dict[str, str] = {}

    column_prefs_json: str = rx.LocalStorage("{}", name="itam_asset_col_prefs")

    @rx.var(cache=True)
    def hidden_columns(self) -> list[str]:
        """Daftar key kolom yang disembunyikan untuk view saat ini (disimpan di LocalStorage)."""
        try:
            prefs = json.loads(self.column_prefs_json or "{}")
        except ValueError:
            prefs = {}
        slug_key = self.current_slug or "all"
        if slug_key in prefs and isinstance(prefs[slug_key], list):
            return [str(x) for x in prefs[slug_key]]
        return list(DEFAULT_HIDDEN_COLUMNS_BY_SLUG.get(self.current_slug, []))

    def toggle_column_visibility(self, col_key: str, _checked: Any = None) -> None:
        try:
            prefs = json.loads(self.column_prefs_json or "{}")
        except ValueError:
            prefs = {}
        slug_key = self.current_slug or "all"
        current_hidden = list(self.hidden_columns)
        if col_key in current_hidden:
            current_hidden = [k for k in current_hidden if k != col_key]
        else:
            current_hidden.append(col_key)
        prefs[slug_key] = current_hidden
        self.column_prefs_json = json.dumps(prefs)

    def reset_column_visibility(self) -> None:
        try:
            prefs = json.loads(self.column_prefs_json or "{}")
        except ValueError:
            prefs = {}
        slug_key = self.current_slug or "all"
        prefs[slug_key] = list(DEFAULT_HIDDEN_COLUMNS_BY_SLUG.get(self.current_slug, []))
        self.column_prefs_json = json.dumps(prefs)

    # Pilihan baris & Detail Drawer
    selected_ids: list[str] = []
    active_asset_id: str = ""
    drawer_open: bool = False
    drawer_tab: str = "detail"

    # Modal DynamicForm (Tambah / Edit / Duplikat)
    form_modal_open: bool = False
    form_mode: str = "add"  # "add" | "edit"
    form_category_locked: bool = False
    form_error: str = ""
    form_warning: str = ""
    form_sn_warning: str = ""
    is_saving: bool = False

    # Snapshot data asli saat Edit untuk mencegah perubahan diam-diam
    form_orig_item: dict[str, Any] = {}
    form_initial_snapshot: dict[str, Any] = {}
    form_orig_empty_required: list[str] = []

    # Field Inti pada Form
    form_id_aset: str = ""
    form_nama_aset: str = ""
    form_kategori: str = "Komputer"
    form_sn_pid: str = ""
    form_tanggal_masuk: str = ""
    form_tanggal_keluar: str = ""
    form_kepemilikan: str = "XML"
    form_lokasi: str = "Blok 12"
    form_kondisi: str = "Baik"
    form_status: str = "Digunakan"
    form_digunakan_oleh: str = ""
    form_catatan: str = ""
    form_duplicate_count: str = "1"
    duplicate_count_form: int = 1

    # Daftar ID Komputer (PC & SRV) untuk dropdown RAM, SSD/HDD, dan multi-pilihan UPS (Keputusan 5)
    computer_id_options: list[str] = []
    form_ups_selected_pcs: list[str] = []
    form_ups_pc_picker: str = ""

    # Field Spesifikasi Kategori pada Form (disimpan ke asset.attributes)
    form_attributes: dict[str, Any] = {}
    form_maintenance_dates_locked: bool = False
    form_sub_kategori: str = "Operasional"
    form_custom_table_id: str = ""
    form_custom_table_name: str = ""
    form_custom_values: dict[str, str] = {}
    form_custom_fields: list[dict[str, str]] = [
        {"label": "Harga", "value": ""},
    ]

    # --- STATE TABEL KUSTOM MENU LAINNYA (TAHAP 5) ---
    custom_tables: list[dict[str, Any]] = []
    active_custom_table_id: str = ""

    # Modal Buat Tabel Kustom
    custom_table_modal_open: bool = False
    custom_table_name_input: str = ""
    custom_table_cols_draft: list[dict[str, str]] = [
        {"label": "Nama", "type": "Teks"},
    ]
    custom_table_error: str = ""
    is_saving_custom_table: bool = False

    # Modal Tambah Kolom ke Tabel Kustom Aktif
    add_column_modal_open: bool = False
    add_column_label_input: str = ""
    add_column_type_input: str = "Teks"
    add_column_error: str = ""
    is_saving_column: bool = False

    # Dialog Hapus Tabel Kustom
    delete_table_dialog_open: bool = False
    table_to_delete_id: str = ""
    table_to_delete_name: str = ""
    delete_table_error: str = ""
    is_deleting_table: bool = False

    @rx.var(cache=True)
    def form_is_komputer_backup(self) -> bool:
        return (
            self.form_kategori in ("Komputer", "PC", "Server")
            and self.form_sub_kategori == "Backup"
        )

    @rx.var(cache=True)
    def form_is_komputer_operasional(self) -> bool:
        return (
            self.form_kategori in ("Komputer", "PC", "Server")
            and self.form_sub_kategori == "Operasional"
        )

    @rx.var(cache=True)
    def form_is_sub_tidak_digunakan(self) -> bool:
        return self.form_sub_kategori == "Tidak Digunakan"

    @rx.event
    def set_form_sub_kategori(self, val: str) -> None:
        """Atur sub-kategori form (Operasional/Server/Backup atau Digunakan/Tidak Digunakan)."""
        self.form_sub_kategori = val
        updated = dict(self.form_attributes)
        if self.form_kategori in ("Komputer", "PC", "Server"):
            updated["jenis"] = val
            self.form_status = "Backup" if val == "Backup" else "Digunakan"
            if self.form_mode == "add":
                self.form_id_aset = api_client.peek_next_id_sync(self.form_kategori, jenis=val)
            if val == "Backup":
                self.form_nama_aset = ""
            if val != "Operasional":
                self.form_digunakan_oleh = ""
        else:
            self.form_status = val
            if val == "Tidak Digunakan":
                self.form_digunakan_oleh = ""
                self.form_ups_selected_pcs = []
                self.form_ups_pc_picker = ""
                updated["id_pc_terhubung"] = ""
        self.form_attributes = updated

    @rx.event
    def add_ups_pc(self, val: str) -> None:
        """Tambahkan satu ID Komputer ke daftar pemakai UPS (Keputusan 5)."""
        clean = (val or "").strip()
        if not clean:
            self.form_ups_pc_picker = ""
            return
        current = list(self.form_ups_selected_pcs)
        if clean not in current:
            current.append(clean)
        self.form_ups_selected_pcs = current
        self.form_ups_pc_picker = ""
        updated = dict(self.form_attributes)
        updated["id_pc_terhubung"] = ", ".join(current)
        self.form_attributes = updated

    @rx.event
    def remove_ups_pc(self, pc_id: str) -> None:
        """Hapus satu ID Komputer dari daftar pemakai UPS."""
        updated_list = [x for x in self.form_ups_selected_pcs if x != pc_id]
        self.form_ups_selected_pcs = updated_list
        updated = dict(self.form_attributes)
        updated["id_pc_terhubung"] = ", ".join(updated_list)
        self.form_attributes = updated

    @rx.var(cache=True)
    def custom_column_type_options(self) -> list[str]:
        return list(CUSTOM_COLUMN_TYPES)

    @rx.var(cache=True)
    def has_custom_tables(self) -> bool:
        return len(self.custom_tables) > 0

    @rx.var(cache=True)
    def custom_table_tabs(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for tbl in self.custom_tables:
            tid = str(tbl.get("id", ""))
            result.append(
                {
                    "key": tid,
                    "label": str(tbl.get("nama", "")),
                    "count": int(tbl.get("item_count", 0) or 0),
                }
            )
        return result

    def _find_custom_table_by_id(self, table_id: str) -> dict[str, Any]:
        target = (table_id or "").strip()
        for tbl in self.custom_tables:
            if str(tbl.get("id", "")) == target:
                return _to_plain(tbl)
        return _to_plain(self.custom_tables[0]) if self.custom_tables else {}

    @rx.var(cache=True)
    def active_custom_table(self) -> dict[str, Any]:
        return self._find_custom_table_by_id(self.active_custom_table_id)

    @rx.var(cache=True)
    def active_custom_table_name(self) -> str:
        return str(self.active_custom_table.get("nama") or "")

    @rx.var(cache=True)
    def active_custom_table_item_count(self) -> int:
        return int(self.active_custom_table.get("item_count") or 0)

    @rx.var(cache=True)
    def active_custom_table_can_delete(self) -> bool:
        return bool(self.active_custom_table) and self.active_custom_table_item_count == 0

    @rx.var(cache=True)
    def active_custom_table_columns(self) -> list[dict[str, str]]:
        cols = self.active_custom_table.get("columns") or []
        return [
            {
                "key": str(c.get("key") or ""),
                "label": str(c.get("label") or c.get("key") or ""),
                "type": str(c.get("type") or "Teks"),
            }
            for c in cols
            if isinstance(c, dict)
        ]

    @rx.var(cache=True)
    def active_custom_table_rows(self) -> list[CustomTableRowDef]:
        cols = self.active_custom_table_columns
        rows: list[CustomTableRowDef] = []
        for item in self.items:
            cv = item.get("custom_values")
            if not isinstance(cv, dict):
                attrs = item.get("attributes") or {}
                raw_cv = attrs.get("custom_values")
                cv = raw_cv if isinstance(raw_cv, dict) else {}
            cells: list[str] = []
            for col_def in cols:
                disp = format_custom_value_display(col_def["type"], cv.get(col_def["key"], ""))
                cells.append(disp if disp else "—")
            rows.append(
                {
                    "id_aset": str(item.get("id_aset") or ""),
                    "nama_aset": str(item.get("nama_aset") or ""),
                    "cells": cells,
                }
            )
        return rows

    @rx.var(cache=True)
    def form_custom_table_name_options(self) -> list[str]:
        return [str(t.get("nama") or "") for t in self.custom_tables if str(t.get("nama") or "")]

    @rx.var(cache=True)
    def form_selected_custom_table(self) -> dict[str, Any]:
        if not self.form_custom_table_id:
            return {}
        for tbl in self.custom_tables:
            if str(tbl.get("id", "")) == self.form_custom_table_id:
                return _to_plain(tbl)
        return {}

    @rx.var(cache=True)
    def form_selected_custom_table_name(self) -> str:
        return str(self.form_selected_custom_table.get("nama") or self.form_custom_table_name or "")

    @rx.var(cache=True)
    def form_custom_column_inputs(self) -> list[dict[str, str]]:
        tbl = self.form_selected_custom_table
        cols = tbl.get("columns") or []
        result: list[dict[str, str]] = []
        for col_def in cols:
            if not isinstance(col_def, dict):
                continue
            key = str(col_def.get("key") or "")
            label = str(col_def.get("label") or key)
            col_type = str(col_def.get("type") or "Teks")
            raw_v = self.form_custom_values.get(key, "")
            result.append(
                {
                    "key": key,
                    "label": label,
                    "type": col_type,
                    "value": raw_v or "",
                }
            )
        return result

    @rx.event
    def select_form_custom_table_by_name(self, table_name: str) -> None:
        target = (table_name or "").strip().lower()
        for tbl in self.custom_tables:
            if str(tbl.get("nama") or "").strip().lower() == target:
                tid = str(tbl.get("id", ""))
                self.form_custom_table_id = tid
                self.form_custom_table_name = str(tbl.get("nama") or "")
                cols = tbl.get("columns") or []
                self.form_custom_values = {
                    str(c.get("key") or ""): self.form_custom_values.get(
                        str(c.get("key") or ""), ""
                    )
                    for c in cols
                    if isinstance(c, dict) and c.get("key")
                }
                return

    @rx.event
    def set_form_custom_value(self, col_key: str, val: str) -> None:
        updated = dict(self.form_custom_values)
        updated[col_key] = val
        self.form_custom_values = updated

    @rx.event
    async def select_custom_table_tab(self, table_id: str) -> None:
        tid = (table_id or "").strip()
        if not tid or self.active_custom_table_id == tid:
            return
        self.active_custom_table_id = tid
        self.active_tab = tid
        self.page = 1
        self.selected_ids = []
        await self.fetch_assets()

    @rx.event
    def open_create_custom_table_modal(self) -> None:
        self.custom_table_name_input = ""
        self.custom_table_cols_draft = [
            {"label": "Nama", "type": "Teks"},
            {"label": "Lokasi", "type": "Teks"},
            {"label": "Keterangan", "type": "Teks"},
        ]
        self.custom_table_error = ""
        self.is_saving_custom_table = False
        self.custom_table_modal_open = True

    @rx.event
    def close_create_custom_table_modal(self) -> None:
        if self.is_saving_custom_table:
            return
        self.custom_table_modal_open = False
        self.custom_table_error = ""

    @rx.event
    def set_custom_table_name_input(self, val: str) -> None:
        self.custom_table_name_input = val

    @rx.event
    def add_custom_table_col_draft(self) -> None:
        self.custom_table_cols_draft = [
            *self.custom_table_cols_draft,
            {"label": "", "type": "Teks"},
        ]

    @rx.event
    def remove_custom_table_col_draft(self, idx: int) -> None:
        if len(self.custom_table_cols_draft) <= 1:
            return
        self.custom_table_cols_draft = [
            dict(r) for i, r in enumerate(self.custom_table_cols_draft) if i != idx
        ]

    @rx.event
    def set_custom_table_col_draft_label(self, idx: int, val: str) -> None:
        rows = [dict(r) for r in self.custom_table_cols_draft]
        if 0 <= idx < len(rows):
            rows[idx]["label"] = val
            self.custom_table_cols_draft = rows

    @rx.event
    def set_custom_table_col_draft_type(self, idx: int, val: str) -> None:
        rows = [dict(r) for r in self.custom_table_cols_draft]
        if 0 <= idx < len(rows):
            rows[idx]["type"] = val
            self.custom_table_cols_draft = rows

    @rx.event
    async def submit_create_custom_table(self) -> None:
        if self.is_saving_custom_table:
            return
        nama = self.custom_table_name_input.strip()
        if not nama:
            self.custom_table_error = "Nama tabel wajib diisi."
            return
        cleaned_cols: list[dict[str, str]] = []
        seen_labels: set[str] = set()
        for row in self.custom_table_cols_draft:
            lbl = (row.get("label") or "").strip()
            ctype = (row.get("type") or "Teks").strip()
            if not lbl:
                continue
            if lbl.lower() in seen_labels:
                self.custom_table_error = f"Nama kolom '{lbl}' tidak boleh duplikat."
                return
            seen_labels.add(lbl.lower())
            cleaned_cols.append({"label": lbl, "type": ctype})
        if not cleaned_cols:
            self.custom_table_error = "Minimal satu kolom wajib diisi."
            return

        self.is_saving_custom_table = True
        self.custom_table_error = ""
        try:
            created = await api_client.create_custom_table(
                {"nama": nama, "columns": cleaned_cols}
            )
            new_tid = str(created.get("id", ""))
            self.custom_table_modal_open = False
            self.custom_table_name_input = ""
            if new_tid:
                self.active_custom_table_id = new_tid
                self.active_tab = new_tid
                self.page = 1
            await self.fetch_assets()
        except Exception as exc:
            self.custom_table_error = str(exc) or "Gagal membuat tabel kustom."
        finally:
            self.is_saving_custom_table = False

    @rx.event
    def open_add_column_modal(self) -> None:
        if not self.active_custom_table_id:
            return
        self.add_column_label_input = ""
        self.add_column_type_input = "Teks"
        self.add_column_error = ""
        self.is_saving_column = False
        self.add_column_modal_open = True

    @rx.event
    def close_add_column_modal(self) -> None:
        if self.is_saving_column:
            return
        self.add_column_modal_open = False
        self.add_column_error = ""

    @rx.event
    def set_add_column_label_input(self, val: str) -> None:
        self.add_column_label_input = val

    @rx.event
    def set_add_column_type_input(self, val: str) -> None:
        self.add_column_type_input = val

    @rx.event
    async def submit_add_column(self) -> None:
        if self.is_saving_column or not self.active_custom_table_id:
            return
        label = self.add_column_label_input.strip()
        if not label:
            self.add_column_error = "Nama kolom wajib diisi."
            return
        self.is_saving_column = True
        self.add_column_error = ""
        try:
            await api_client.add_custom_table_column(
                int(self.active_custom_table_id),
                {"label": label, "type": self.add_column_type_input or "Teks"},
            )
            self.add_column_modal_open = False
            self.add_column_label_input = ""
            await self.fetch_assets()
        except Exception as exc:
            self.add_column_error = str(exc) or "Gagal menambahkan kolom."
        finally:
            self.is_saving_column = False

    @rx.event
    def open_delete_custom_table_dialog(self) -> None:
        tbl = self.active_custom_table
        if not tbl:
            return
        self.table_to_delete_id = str(tbl.get("id", ""))
        self.table_to_delete_name = str(tbl.get("nama", ""))
        self.delete_table_error = ""
        self.is_deleting_table = False
        self.delete_table_dialog_open = True

    @rx.event
    def close_delete_custom_table_dialog(self) -> None:
        if self.is_deleting_table:
            return
        self.delete_table_dialog_open = False
        self.delete_table_error = ""
        self.table_to_delete_id = ""
        self.table_to_delete_name = ""

    @rx.event
    async def execute_delete_custom_table(self) -> None:
        if self.is_deleting_table or not self.table_to_delete_id:
            return
        self.is_deleting_table = True
        self.delete_table_error = ""
        try:
            deleted_id = self.table_to_delete_id
            await api_client.delete_custom_table(int(deleted_id))
            self.delete_table_dialog_open = False
            self.table_to_delete_id = ""
            self.table_to_delete_name = ""
            if self.active_custom_table_id == deleted_id:
                self.active_custom_table_id = ""
                self.active_tab = ""
            await self.fetch_assets()
        except Exception as exc:
            self.delete_table_error = str(exc) or "Gagal menghapus tabel kustom."
        finally:
            self.is_deleting_table = False

    @rx.event
    def set_form_custom_table_name(self, val: str) -> None:
        self.form_custom_table_name = val

    @rx.event
    def add_custom_field_row(self) -> None:
        self.form_custom_fields = [
            *self.form_custom_fields,
            {"label": "", "value": ""},
        ]

    @rx.event
    def remove_custom_field_row(self, idx: int) -> None:
        if len(self.form_custom_fields) <= 1:
            self.form_custom_fields = [{"label": "", "value": ""}]
            return
        self.form_custom_fields = [
            row for i, row in enumerate(self.form_custom_fields) if i != idx
        ]

    @rx.event
    def set_custom_field_label(self, idx: int, val: str) -> None:
        rows = [dict(r) for r in self.form_custom_fields]
        if 0 <= idx < len(rows):
            rows[idx]["label"] = val
            self.form_custom_fields = rows

    @rx.event
    def set_custom_field_value(self, idx: int, val: str) -> None:
        rows = [dict(r) for r in self.form_custom_fields]
        if 0 <= idx < len(rows):
            rows[idx]["value"] = val
            self.form_custom_fields = rows

    @rx.event
    def toggle_form_multiselect(self, key: str, val: str) -> None:
        """Toggle nilai untuk input bertipe multiselect pada form dinamis."""
        current = self.form_attributes.get(key, [])
        if not isinstance(current, list):
            current = []
        if val in current:
            current = [x for x in current if x != val]
        else:
            current = [*current, val]

        updated = dict(self.form_attributes)
        updated[key] = current
        self.form_attributes = updated

    # Master options dinamis (mendukung combobox tambah Merk/Resolusi baru)
    custom_merk_options: list[str] = list(MASTER_MERK_MONITOR)
    custom_resolusi_options: list[str] = list(MASTER_RESOLUSI_MONITOR)

    # Dialog Konfirmasi Hapus
    delete_dialog_open: bool = False
    asset_to_delete: str = ""
    asset_to_delete_label: str = ""
    is_deleting: bool = False
    delete_error: str = ""

    # --- STATE FASE 2: DETAIL ASET (/assets/[id]), SERAH TERIMA, QR, & RELASI ---
    detail_asset_id: str = ""
    detail_tab: str = "ringkasan"
    detail_asset: dict[str, Any] = {}
    detail_monitors: list[dict[str, str]] = []
    detail_power_links: list[dict[str, str]] = []
    detail_ips: list[dict[str, Any]] = []
    detail_credentials: list[dict[str, str]] = []
    detail_credentials_summary: str = "Belum ada kredensial tertaut"

    # Inline Edit Kapasitas Watt UPS
    ups_inline_watt_input: str = ""
    ups_inline_warning: str = ""
    detail_purchase: dict[str, Any] = {}
    detail_has_purchase: bool = False
    detail_maintenances: list[dict[str, str]] = []
    detail_movements: list[dict[str, str]] = []

    # Modal Serahkan / Pindahkan
    handover_modal_open: bool = False
    handover_jenis: str = "serah_terima"
    handover_pengguna: str = ""
    handover_lokasi: str = "Head Office (Office Blok 14)"
    handover_status: str = "Digunakan"
    handover_alasan: str = "Serah terima operasional"
    handover_tanggal: str = "2026-11-09"
    handover_catatan: str = ""

    # Modal Cetak Label QR
    qr_modal_open: bool = False

    # Modal Hubungkan Monitor / UPS
    link_modal_open: bool = False
    link_target_id: str = ""

    # --- STATE FASE 3: KOMPONEN PER UNIT (ARTBOARD 12) ---
    comp_is_tracked: bool = True
    comp_ram_summary_chip: str = "RAM total 16 GB · 2 modul"
    comp_storage_summary_chip: str = "Storage total 512 GB · 1 disk"
    comp_installed_list: list[dict[str, Any]] = []
    comp_spare_list: list[dict[str, Any]] = []
    comp_pc_targets: list[str] = ["PC-016 — PC CS H2H", "PC-001 — PC IT TIO"]

    # Modal Pindahkan / Pasang / Lepas Komponen (Artboard 12 Kanan)
    comp_modal_open: bool = False
    comp_modal_id: str = ""
    comp_modal_subtitle: str = ""
    comp_modal_is_disk: bool = False
    comp_modal_action: str = "pindah"  # "pindah" | "lepas" | "rusak" | "pasang"
    comp_modal_target_pc: str = "PC-016 — PC CS H2H"
    comp_modal_slot: str = "DIMM 2"
    comp_modal_alasan: str = "Upgrade RAM PC tujuan"
    comp_modal_tanggal: str = "2026-11-09"
    comp_modal_catatan: str = ""
    comp_modal_lokasi_cadangan: str = "Gudang"
    comp_modal_confirm_wipe: bool = False
    comp_modal_error: str = ""
    comp_modal_warning: str = ""
    comp_modal_impacts: list[dict[str, str]] = [
        {"label": "PC-003 RAM", "change": "16 GB -> 8 GB"},
        {"label": "PC-016 RAM", "change": "8 GB -> 16 GB"},
    ]

    # --- STATE FASE 4: STOCK OPNAME QR, IMPORT ASET, MERGE DUPLIKAT, & DEPRESIASI ---
    opname_modal_open: bool = False
    opname_qr_input: str = ""
    opname_status_choice: str = "Ditemukan"
    opname_catatan: str = ""
    opname_feedback: str = ""
    opname_error: str = ""
    opname_summary: dict[str, int] = {
        "total_terdaftar": 77,
        "ditemukan": 0,
        "tidak_ditemukan": 0,
        "belum_dipindai": 77,
        "selisih": 77,
    }
    opname_items: list[dict[str, Any]] = []

    # Modal Import Aset Lama (CSV)
    import_modal_open: bool = False
    import_csv_text: str = (
        "Nama Aset,Kategori,Pengguna,Lokasi,Status,Kondisi,Serial Number\n"
        "Toyota Avanza Operasional,Mobil,GA & Operasional,Head Office,Digunakan,Baik,R-1234-XML\n"
        "AC Daikin 2 PK Ruang Server,AC,Server Room,Head Office,Digunakan,Baru,SN-AC-DK01"
    )
    import_valid_rows: list[dict[str, Any]] = []
    import_errors: list[dict[str, Any]] = []
    import_preview_done: bool = False

    # Modal Gabungkan Aset (Merge Duplikat)
    merge_modal_open: bool = False
    merge_source_id: str = ""
    merge_target_id: str = ""
    merge_error: str = ""

    # Informasi Depresiasi & Nilai Buku pada Detail Aset
    detail_depreciation: dict[str, Any] = {
        "nilai_perolehan": 0,
        "umur_ekonomis_bulan": 48,
        "bulan_berjalan": 0,
        "akumulasi_depresiasi": 0,
        "nilai_buku": 0,
        "persentase_sisa": 100.0,
    }

    # --- COMPUTED VARS: KONTEKS HALAMAN & HEADER ---

    @rx.var(cache=True)
    def import_validation_summary(self) -> str:
        return (
            f"Hasil Validasi: {len(self.import_valid_rows)} baris valid"
            f" · {len(self.import_errors)} baris error"
        )

    @rx.var(cache=True)
    def page_title(self) -> str:
        cfg = get_config_by_slug(self.current_slug)
        if cfg:
            return cfg["name"]
        return "Semua Aset"

    @rx.var(cache=True)
    def page_subtitle(self) -> str:
        cfg = get_config_by_slug(self.current_slug)
        if cfg and cfg.get("subtitle"):
            return cfg["subtitle"]
        return (
            "Satu daftar induk untuk seluruh aset perusahaan. "
            "Halaman kategori hanyalah filter dari sini."
        )

    @rx.var(cache=True)
    def in_use_percent(self) -> int:
        pct = self.summary_counts.get("in_use_percent", 0) or 0
        if pct > 0:
            return min(100, pct)
        tot = self.summary_counts.get("total", 0) or 0
        used = self.summary_counts.get("digunakan", 0) or 0
        return round((used / tot) * 100) if tot > 0 else 0

    @rx.var(cache=True)
    def category_kpi_data(self) -> dict[str, Any]:
        """KPI Card 13 kategori dari seluruh data kategori (tidak terpengaruh halaman/filter)."""
        slug = (self.current_slug or "").strip().lower()
        if not slug:
            return dict(_EMPTY_CATEGORY_KPI)
        stored = self.category_kpi or {}
        if stored.get("slug") == slug and int(stored.get("count", 0) or 0) > 0:
            return {**_EMPTY_CATEGORY_KPI, **stored}
        if USE_MOCK:
            return {**_EMPTY_CATEGORY_KPI, **compute_mock_category_kpi(slug)}
        return dict(_EMPTY_CATEGORY_KPI)

    @rx.var(cache=True)
    def add_button_label(self) -> str:
        cfg = get_config_by_slug(self.current_slug)
        if cfg and cfg.get("add_button_label"):
            return cfg["add_button_label"]
        return "+ Tambah Aset"

    @rx.var(cache=True)
    def breadcrumb_title(self) -> str:
        cfg = get_config_by_slug(self.current_slug)
        return cfg["name"] if cfg else "Semua Aset"

    @rx.var(cache=True)
    def has_tabs(self) -> bool:
        cfg = get_config_by_slug(self.current_slug)
        return bool(cfg and cfg.get("tab_field"))

    @rx.var(cache=True)
    def current_tabs(self) -> list[dict[str, Any]]:
        cfg = get_config_by_slug(self.current_slug)
        if not cfg or not cfg.get("tab_field"):
            return []
        result: list[dict[str, Any]] = []
        for opt in cfg.get("tab_options", []):
            result.append(
                {
                    "key": opt,
                    "label": opt,
                    "count": self.tab_counts.get(opt, 0),
                }
            )
        return result

    # --- COMPUTED VARS: MASTER OPTIONS ---

    @rx.var(cache=True)
    def master_kategori_options(self) -> list[str]:
        return list(MASTER_KATEGORI)

    @rx.var(cache=True)
    def master_kepemilikan_options(self) -> list[str]:
        return list(MASTER_KEPEMILIKAN)

    @rx.var(cache=True)
    def master_lokasi_options(self) -> list[str]:
        return list(MASTER_LOKASI)

    @rx.var(cache=True)
    def form_lokasi_options(self) -> list[str]:
        opts = list(MASTER_LOKASI)
        cur = (self.form_lokasi or "").strip()
        if cur and cur not in opts:
            return [cur, *opts]
        return opts

    @rx.var(cache=True)
    def form_ups_aki_options(self) -> list[str]:
        opts = ["Satu Aki", "Dua Aki"]
        cur = str(self.form_attributes.get("jenis_aki") or "").strip()
        if cur and cur not in opts:
            return [cur, *opts]
        return opts

    @rx.var(cache=True)
    def form_ssd_tipe_options(self) -> list[str]:
        opts = ["SATA", "M.2"]
        cur = str(self.form_attributes.get("tipe_memori") or "").strip()
        if cur and cur not in opts:
            return [cur, *opts]
        return opts

    @rx.var(cache=True)
    def form_ram_tipe_options(self) -> list[str]:
        opts = ["DDR3", "DDR4", "DDR5"]
        cur = str(self.form_attributes.get("tipe_memori") or "").strip()
        if cur and cur not in opts:
            return [cur, *opts]
        return opts

    @rx.var(cache=True)
    def master_kondisi_options(self) -> list[str]:
        return list(MASTER_KONDISI)

    @rx.var(cache=True)
    def master_status_options(self) -> list[str]:
        return list(MASTER_STATUS)

    @rx.var(cache=True)
    def filter_status_options(self) -> list[str]:
        """Opsi filter status kontekstual per menu sesuai Keputusan 8 dan Tugas 3."""
        if self.current_slug == "cctv":
            return list(MASTER_STATUS_CCTV)
        if self.current_slug == "komputer":
            return ["Digunakan", "Backup"]
        if self.current_slug in (
            "monitor",
            "keyboard-mouse",
            "ssd-hdd",
            "ram",
            "ups",
            "furnitur",
        ):
            return list(MASTER_STATUS_TABBED)
        return list(MASTER_STATUS)

    @rx.var(cache=True)
    def form_computer_select_options(self) -> list[str]:
        """Daftar ID Komputer (PC & SRV) untuk dropdown Pengguna di RAM dan SSD/HDD."""
        opts = list(self.computer_id_options)
        if not opts and USE_MOCK:
            opts = api_client.get_computer_ids_sync()
        cur = (self.form_digunakan_oleh or "").strip()
        if cur and cur not in opts:
            return [cur, *opts]
        return opts

    @rx.var(cache=True)
    def form_ups_available_pc_options(self) -> list[str]:
        """Daftar ID Komputer (PC & SRV) yang belum dipilih pada UPS."""
        opts = list(self.computer_id_options)
        if not opts and USE_MOCK:
            opts = api_client.get_computer_ids_sync()
        selected = set(self.form_ups_selected_pcs)
        return [c for c in opts if c not in selected]

    @rx.var(cache=True)
    def master_jenis_pc_options(self) -> list[str]:
        return list(MASTER_JENIS_PC)

    @rx.var(cache=True)
    def master_merk_options(self) -> list[str]:
        return self.custom_merk_options

    @rx.var(cache=True)
    def master_ukuran_options(self) -> list[str]:
        return list(MASTER_UKURAN_MONITOR)

    @rx.var(cache=True)
    def master_resolusi_options(self) -> list[str]:
        return self.custom_resolusi_options

    @rx.var(cache=True)
    def master_konektivitas_options(self) -> list[str]:
        return list(MASTER_KONEKTIVITAS_MONITOR)

    @rx.var(cache=True)
    def os_filter_options(self) -> list[str]:
        return [
            "Windows 11 Pro",
            "Windows 10 Pro",
            "Proxmox VE 8.2",
            "Ubuntu Server 24.04 LTS",
        ]

    @rx.var(cache=True)
    def ram_filter_options(self) -> list[str]:
        return ["8 GB DDR4", "16 GB DDR4", "32 GB DDR4", "64 GB ECC DDR4"]

    # --- COMPUTED VARS: FILTER ATTRIBUT & TABEL ---

    @rx.var(cache=True)
    def filter_os_value(self) -> str:
        return self.attr_filters.get("os", "")

    @rx.var(cache=True)
    def filter_ram_value(self) -> str:
        return self.attr_filters.get("ram", "")

    @rx.var(cache=True)
    def filter_merk_value(self) -> str:
        return self.attr_filters.get("merk", "")

    @rx.var(cache=True)
    def filter_ukuran_value(self) -> str:
        return self.attr_filters.get("ukuran_layar", "")

    @rx.var(cache=True)
    def filter_resolusi_value(self) -> str:
        return self.attr_filters.get("resolusi_layar", "")

    @rx.var(cache=True)
    def filter_konektivitas_value(self) -> str:
        return self.attr_filters.get("konektivitas", "")

    @rx.var(cache=True)
    def result_count_label(self) -> str:
        return f"{self.total} unit"

    @rx.var(cache=True)
    def all_current_selected(self) -> bool:
        if not self.items or not self.selected_ids:
            return False
        selected_set = set(self.selected_ids)
        return all(item.get("id_aset") in selected_set for item in self.items)

    @rx.var(cache=True)
    def total_pages(self) -> int:
        return max(1, math.ceil(self.total / self.page_size))

    @rx.var(cache=True)
    def current_page_str(self) -> str:
        return str(self.page)

    @rx.var(cache=True)
    def page_tokens(self) -> list[str]:
        tp = self.total_pages
        cp = self.page
        if tp <= 7:
            return [str(i) for i in range(1, tp + 1)]
        tokens: list[str] = ["1"]
        if cp > 3:
            tokens.append("...")
        for p in range(max(2, cp - 1), min(tp, cp + 2)):
            tokens.append(str(p))
        if cp < tp - 2:
            tokens.append("...")
        tokens.append(str(tp))
        return tokens

    @rx.var(cache=True)
    def pagination_summary(self) -> str:
        if self.total == 0:
            return "Menampilkan 0 dari 0"
        start = (self.page - 1) * self.page_size + 1
        end = min(self.total, self.page * self.page_size)
        return f"Menampilkan {start}-{end} dari {self.total}"

    @rx.var(cache=True)
    def empty_state_title(self) -> str:
        return f"Tidak ada data pada {self.page_title}"

    @rx.var(cache=True)
    def empty_state_subtitle(self) -> str:
        return "Coba ubah kata kunci pencarian atau atur ulang kriteria filter Anda."

    @rx.var(cache=True)
    def empty_state_action_label(self) -> str:
        return "Reset filter"

    # --- COMPUTED VARS: DETAIL DRAWER ---

    def _get_active_item(self) -> dict[str, Any]:
        if not self.active_asset_id or not self.items:
            return {}
        target = self.active_asset_id
        for item in self.items:
            if item.get("id_aset") == target:
                return item
        return {}

    @rx.var(cache=True)
    def active_code(self) -> str:
        return str(self._get_active_item().get("id_aset", ""))

    @rx.var(cache=True)
    def active_title(self) -> str:
        return str(self._get_active_item().get("nama_aset", ""))

    @rx.var(cache=True)
    def active_category(self) -> str:
        return str(self._get_active_item().get("kategori", ""))

    @rx.var(cache=True)
    def active_condition(self) -> str:
        return str(self._get_active_item().get("kondisi", "Baru"))

    @rx.var(cache=True)
    def active_status(self) -> str:
        return str(self._get_active_item().get("status", "Digunakan"))

    @rx.var(cache=True)
    def active_asset_data_items(self) -> list[dict[str, str]]:
        """Grup 1 pada Drawer: Data aset (inti)."""
        item = self._get_active_item()
        if not item:
            return []
        return [
            {"label": "ID Aset", "value": str(item.get("id_aset", "—"))},
            {"label": "Nama Aset", "value": str(item.get("nama_aset", "—"))},
            {"label": "Kategori", "value": str(item.get("kategori", "—"))},
            {"label": "SN / PID", "value": str(item.get("sn_pid", "—"))},
            {"label": "Kepemilikan", "value": str(item.get("kepemilikan", "—"))},
            {"label": "Lokasi", "value": str(item.get("lokasi", "—"))},
            {"label": "Kondisi", "value": str(item.get("kondisi", "—"))},
            {"label": "Status", "value": str(item.get("status", "—"))},
            {"label": "Digunakan Oleh", "value": str(item.get("digunakan_oleh", "—"))},
            {"label": "Tgl Masuk Gudang", "value": str(item.get("tanggal_masuk_display", "—"))},
            {"label": "Tgl Keluar Gudang", "value": str(item.get("tanggal_keluar_display", "—"))},
            {"label": "Catatan", "value": str(item.get("catatan", "—"))},
        ]

    @rx.var(cache=True)
    def active_spec_items(self) -> list[dict[str, str]]:
        """Grup 2 pada Drawer: Spesifikasi (dibangun dinamis dari category_config)."""
        item = self._get_active_item()
        if not item:
            return []
        kategori = str(item.get("kategori", ""))
        if kategori.strip().lower() in ("lainnya", "aset lain"):
            attrs_item: dict[str, Any] = item.get("attributes") or {}
            cv = item.get("custom_values")
            if not isinstance(cv, dict):
                cv = (
                    attrs_item.get("custom_values")
                    if isinstance(attrs_item.get("custom_values"), dict)
                    else {}
                )
            tid = item.get("custom_table_id") or attrs_item.get("custom_table_id")
            tbl = self._find_custom_table_by_id(str(tid)) if tid is not None else {}
            cols = tbl.get("columns") or []
            if cols:
                rows_ct: list[dict[str, str]] = [
                    {
                        "label": "Tabel Kustom",
                        "value": str(tbl.get("nama") or item.get("kategori_kustom") or "—"),
                    }
                ]
                for col_def in cols:
                    ckey = str(col_def.get("key") or "")
                    clbl = str(col_def.get("label") or ckey)
                    ctype = str(col_def.get("type") or "Teks")
                    disp = format_custom_value_display(ctype, cv.get(ckey, ""))
                    rows_ct.append({"label": clbl, "value": disp or "—"})
                return rows_ct
        cfg = get_config_for_category_name(kategori)
        if not cfg or not cfg["fields"]:
            return [{"label": "Spesifikasi Khusus", "value": "Tidak ada atribut khusus"}]

        attrs: dict[str, Any] = item.get("attributes") or {}
        rows: list[dict[str, str]] = []
        for f_def in cfg["fields"]:
            if f_def["type"] == "multiselect":
                continue
            key = f_def["key"]
            raw_val = attrs.get(key, "")
            if key == "ukuran_layar":
                val_str = format_ukuran_layar(raw_val)
            else:
                val_str = str(raw_val).strip() if raw_val else "—"
            rows.append({"label": f_def["label"], "value": val_str})
        return rows

    @rx.var(cache=True)
    def active_chips_items(self) -> list[str]:
        """Daftar chip untuk field multiselect (mis. Konektivitas Monitor)."""
        item = self._get_active_item()
        if not item:
            return []
        attrs: dict[str, Any] = item.get("attributes") or {}
        kon = attrs.get("konektivitas")
        if isinstance(kon, list):
            return [str(x) for x in kon]
        return []

    @rx.var(cache=True)
    def active_has_chips(self) -> bool:
        return len(self.active_chips_items) > 0

    @rx.var(cache=True)
    def active_maintenance_logs(self) -> list[dict[str, Any]]:
        item = self._get_active_item()
        if not item:
            return []
        code = str(item.get("id_aset", "")).strip().upper()
        if not code:
            return []
        from itam_pro.services.mock.maintenance_mock import query_maintenance_logs

        res = query_maintenance_logs({"asset_id": code}, page=1, page_size=50)
        return list(res.get("items") or [])

    @rx.var(cache=True)
    def active_history_info(self) -> list[dict[str, str]]:
        item = self._get_active_item()
        if not item:
            return []
        code = str(item.get("id_aset", ""))
        tgl = str(item.get("tanggal_masuk_display", "10 Jan 2025"))
        return [
            {
                "event": f"Aset {code} terdaftar di sistem",
                "date": tgl if tgl != "—" else "10 Jan 2025",
                "note": (
                    f"Lokasi: {item.get('lokasi', '—')} · Pemilik: {item.get('kepemilikan', '—')}"
                ),
            }
        ]

    # --- COMPUTED VARS: DYNAMIC FORM ---

    @rx.var(cache=True)
    def form_active_category_slug(self) -> str:
        cfg = get_config_for_category_name(self.form_kategori)
        return cfg["slug"] if cfg else ""

    @rx.var(cache=True)
    def form_has_spec_section(self) -> bool:
        cfg = get_config_for_category_name(self.form_kategori)
        return bool(cfg and len(cfg["fields"]) > 0)

    @rx.var(cache=True)
    def form_spec_fields(self) -> list[CategoryFieldDef]:
        cfg = get_config_for_category_name(self.form_kategori)
        return cfg["fields"] if cfg else []

    @rx.var(cache=True)
    def form_is_digunakan(self) -> bool:
        return self.form_status == "Digunakan"

    # --- EVENT HANDLERS: LOAD & NAVIGASI ---

    def _resolve_slug_from_router(self) -> str:
        params = get_current_params(self.router)
        slug = str(params.get("category") or params.get("slug") or "").strip().lower()
        path = get_current_raw_path(self.router)
        if not slug and "/assets/c/" in path:
            slug = path.split("/assets/c/", 1)[1].strip("/").lower()
        return slug if slug in CATEGORY_CONFIGS else ""

    @rx.event
    def redirect_legacy_category_route(self) -> Any:
        """Redirect 301 dari /assets/c/[slug] ke /assets?category=[slug] (Seksi 8)."""
        slug = self._resolve_slug_from_router()
        if slug:
            return rx.redirect(f"/assets?category={slug}")
        return rx.redirect("/assets")

    @rx.event
    async def load_view_data(self) -> None:
        """Dipanggil saat halaman /assets dimuat dengan membaca query string."""
        params = get_current_params(self.router)
        new_slug = self._resolve_slug_from_router()
        self.current_slug = new_slug
        self.active_group = "all"

        if new_slug == "komputer":
            if self.active_tab not in ("Operasional", "Server", "Backup"):
                self.active_tab = "Operasional"
        elif new_slug in (
            "monitor",
            "keyboard-mouse",
            "ssd-hdd",
            "ram",
            "ups",
            "furnitur",
        ):
            if self.active_tab not in ("Digunakan", "Tidak Digunakan"):
                self.active_tab = "Digunakan"
        elif new_slug == "lainnya":
            tables = await api_client.get_custom_tables()
            self.custom_tables = tables
            valid_ids = {str(t.get("id", "")) for t in tables}
            if self.active_custom_table_id not in valid_ids:
                self.active_custom_table_id = str(tables[0]["id"]) if tables else ""
            self.active_tab = self.active_custom_table_id
        else:
            self.active_tab = ""

        param_status = str(params.get("status", "")).strip()
        param_kategori = str(params.get("kategori", "")).strip()
        param_warranty = str(params.get("warranty", "")).strip()
        param_no_purchase = str(params.get("no_purchase", "")).strip()

        self.status_filter = param_status
        self.kategori_filter = param_kategori
        self.warranty_filter = param_warranty
        self.no_purchase_filter = 1 if param_no_purchase == "1" else 0

        if param_status in ("attention", "perlu_perhatian"):
            self.active_kpi_card = "attention"
        elif param_warranty == "expiring":
            self.active_kpi_card = "warranty"
        elif param_no_purchase == "1":
            self.active_kpi_card = "no_purchase"
        else:
            self.active_kpi_card = "total"

        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def select_kpi_card(self, card_key: str) -> None:
        """Klik salah satu dari 4 kartu KPI di Semua Aset (Artboard 10)."""
        self.active_kpi_card = card_key
        self.page = 1
        if card_key == "attention":
            self.status_filter = "attention"
            self.warranty_filter = ""
            self.no_purchase_filter = 0
        elif card_key == "warranty":
            self.status_filter = ""
            self.warranty_filter = "expiring"
            self.no_purchase_filter = 0
        elif card_key == "no_purchase":
            self.status_filter = ""
            self.warranty_filter = ""
            self.no_purchase_filter = 1
        else:
            self.status_filter = ""
            self.warranty_filter = ""
            self.no_purchase_filter = 0
        await self.fetch_assets()

    @rx.event
    async def select_category_group(self, group_key: str) -> None:
        """Klik kelompok kategori utama pada baris kategori (Artboard 10)."""
        self.active_group = group_key
        self.current_slug = ""
        self.kategori_filter = ""
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def select_subcategory(self, sub_slug: str) -> None:
        """Klik pill subkategori (misal Semua Perangkat IT, PC & Laptop, Server, Monitor, UPS)."""
        self.current_slug = sub_slug
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def set_pengguna_filter(self, val: str) -> None:
        if self.pengguna_filter == val:
            return
        self.pengguna_filter = val
        self.page = 1
        await self.fetch_assets()

    def _build_active_filters(self) -> dict[str, Any]:
        """Bangun payload filter aktif yang seragam untuk tabel dan Export CSV."""
        payload: dict[str, Any] = {
            "slug": self.current_slug,
            "category": self.current_slug,
            "group": "" if self.active_group == "all" else self.active_group,
            "tab": self.active_tab,
            "search": self.search_query,
            "kategori": self.kategori_filter,
            "kepemilikan": self.kepemilikan_filter,
            "lokasi": self.lokasi_filter,
            "pengguna": self.pengguna_filter,
            "kondisi": self.kondisi_filter,
            "status": self.status_filter,
            "warranty": self.warranty_filter,
            "no_purchase": "1" if self.no_purchase_filter == 1 else "",
            "attr_filters": self.attr_filters,
            "sort_by": self.sort_by,
            "sort_dir": self.sort_dir,
        }
        if self.current_slug == "lainnya" and self.active_custom_table_id:
            payload["custom_table_id"] = self.active_custom_table_id
            payload["tab"] = self.active_custom_table_id
        return payload

    @rx.event
    async def fetch_assets(self) -> None:
        """Ambil daftar aset dari api_client.get_assets sesuai filter aktif."""
        self.is_loading = True
        # Pastikan seluruh key default sidebar_counts selalu ada
        self.sidebar_counts = {**_DEFAULT_SIDEBAR_COUNTS, **(self.sidebar_counts or {})}
        try:
            if self.current_slug == "lainnya":
                tables = await api_client.get_custom_tables()
                self.custom_tables = tables
                valid_ids = {str(t.get("id", "")) for t in tables}
                if self.active_custom_table_id not in valid_ids:
                    self.active_custom_table_id = str(tables[0]["id"]) if tables else ""
                    self.active_tab = self.active_custom_table_id
            elif not self.current_slug:
                self.custom_tables = await api_client.get_custom_tables()

            filters = self._build_active_filters()
            res = await api_client.get_assets(
                filters=filters,
                page=self.page,
                page_size=self.page_size,
            )
            self.items = res.get("items", [])
            self.total = int(res.get("total", 0))
            self.tab_counts = res.get("tab_counts", {})
            if self.current_slug == "lainnya" and isinstance(res.get("custom_tables"), list):
                self.custom_tables = list(res["custom_tables"])
                valid_ids = {str(t.get("id", "")) for t in self.custom_tables}
                if self.active_custom_table_id not in valid_ids:
                    self.active_custom_table_id = (
                        str(self.custom_tables[0]["id"]) if self.custom_tables else ""
                    )
                    self.active_tab = self.active_custom_table_id
            if self.current_slug and isinstance(res.get("category_kpi"), dict):
                self.category_kpi = {
                    **_EMPTY_CATEGORY_KPI,
                    **res["category_kpi"],
                    "slug": self.current_slug,
                }
            elif not self.current_slug:
                self.category_kpi = dict(_EMPTY_CATEGORY_KPI)
            self.computer_id_options = await api_client.get_computer_ids()
            if "category_counts" in res and isinstance(res["category_counts"], dict):
                self.sidebar_counts = {
                    **_DEFAULT_SIDEBAR_COUNTS,
                    **self.sidebar_counts,
                    **res["category_counts"],
                }
            if "summary" in res and isinstance(res["summary"], dict):
                merged_summary = {**self.summary_counts, **res["summary"]}
                tot_all = int(merged_summary.get("total", 0) or 0)
                if "in_use_percent" in res["summary"]:
                    merged_summary["in_use_percent"] = int(res["summary"]["in_use_percent"] or 0)
                elif "digunakan" in res["summary"] or "in_use_assets" in res["summary"]:
                    used_cnt = int(
                        res["summary"].get("digunakan", res["summary"].get("in_use_assets", 0)) or 0
                    )
                    merged_summary["digunakan"] = used_cnt
                    merged_summary["in_use_percent"] = (
                        round((used_cnt / tot_all) * 100) if tot_all > 0 else 0
                    )
                elif not USE_MOCK and tot_all > 0:
                    try:
                        used_res = await api_client.get_assets(
                            filters={"status": "Digunakan"}, page=1, page_size=1
                        )
                        used_cnt = int(used_res.get("total", 0) or 0)
                        merged_summary["digunakan"] = used_cnt
                        merged_summary["in_use_percent"] = round((used_cnt / tot_all) * 100)
                    except Exception:
                        pass
                self.summary_counts = merged_summary
        finally:
            self.is_loading = False

    # --- EVENT HANDLERS: TAB, FILTER, SORT, PAGINASI ---

    @rx.event
    async def set_tab(self, tab_key: str) -> None:
        if self.active_tab == tab_key:
            return
        self.active_tab = tab_key
        self.page = 1
        self.selected_ids = []
        await self.fetch_assets()

    @rx.event
    async def set_search_query(self, val: str) -> None:
        if self.search_query == val:
            return
        self.search_query = val
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def set_kategori_filter(self, val: str) -> None:
        if self.kategori_filter == val:
            return
        self.kategori_filter = val
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def set_kepemilikan_filter(self, val: str) -> None:
        if self.kepemilikan_filter == val:
            return
        self.kepemilikan_filter = val
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def set_lokasi_filter(self, val: str) -> None:
        if self.lokasi_filter == val:
            return
        self.lokasi_filter = val
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def set_kondisi_filter(self, val: str) -> None:
        if self.kondisi_filter == val:
            return
        self.kondisi_filter = val
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def set_status_filter(self, val: str) -> None:
        if self.status_filter == val:
            return
        self.status_filter = val
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def set_attr_filter(self, key: str, val: str) -> None:
        if self.attr_filters.get(key) == val:
            return
        updated = dict(self.attr_filters)
        updated[key] = val
        self.attr_filters = updated
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def reset_filters(self) -> None:
        self.search_query = ""
        self.kategori_filter = ""
        self.kepemilikan_filter = ""
        self.lokasi_filter = ""
        self.pengguna_filter = ""
        self.kondisi_filter = ""
        self.status_filter = ""
        self.warranty_filter = ""
        self.no_purchase_filter = 0
        self.active_kpi_card = "total"
        self.attr_filters = {}
        self.page = 1
        await self.fetch_assets()

    @rx.event
    async def toggle_sort(self, col_key: str) -> None:
        if self.sort_by == col_key:
            self.sort_dir = "desc" if self.sort_dir == "asc" else "asc"
        else:
            self.sort_by = col_key
            self.sort_dir = "asc"
        await self.fetch_assets()

    @rx.event
    async def prev_page(self) -> None:
        if self.page > 1:
            self.page -= 1
            await self.fetch_assets()

    @rx.event
    async def next_page(self) -> None:
        if self.page < self.total_pages:
            self.page += 1
            await self.fetch_assets()

    @rx.event
    async def select_page(self, token: str) -> None:
        if token.isdigit():
            target = int(token)
            if 1 <= target <= self.total_pages and target != self.page:
                self.page = target
                await self.fetch_assets()

    # --- EVENT HANDLERS: PILIHAN BARIS & DRAWER ---

    @rx.event
    def toggle_row_selection(self, row_id: str, _checked: Any = None) -> None:
        if row_id in self.selected_ids:
            self.selected_ids = [x for x in self.selected_ids if x != row_id]
        else:
            self.selected_ids = [*self.selected_ids, row_id]

    @rx.event
    def toggle_select_all(self, _checked: Any = None) -> None:
        current_ids = [str(item["id_aset"]) for item in self.items]
        if self.all_current_selected:
            self.selected_ids = [x for x in self.selected_ids if x not in current_ids]
        else:
            merged = list(self.selected_ids)
            for cid in current_ids:
                if cid not in merged:
                    merged.append(cid)
            self.selected_ids = merged

    @rx.event
    def open_drawer(self, row_id: str) -> None:
        self.active_asset_id = row_id
        self.drawer_tab = "detail"
        self.drawer_open = True

    @rx.event
    def close_drawer(self) -> None:
        if self.drawer_open:
            self.drawer_open = False

    @rx.event
    def set_drawer_tab(self, tab_key: str) -> None:
        if self.drawer_tab != tab_key:
            self.drawer_tab = tab_key

    # --- EVENT HANDLERS: DYNAMIC FORM MODAL ---

    def _init_default_attributes(self, kategori: str) -> None:
        """Inisialisasi atribut form 13 kategori tanpa mengisi nilai wajib diam-diam."""
        self.form_ups_selected_pcs = []
        self.form_ups_pc_picker = ""

        if kategori in ("Komputer", "PC", "Server"):
            sub = (
                self.active_tab
                if self.active_tab in ("Operasional", "Server", "Backup")
                else "Operasional"
            )
            self.form_sub_kategori = sub
            self.form_status = "Backup" if sub == "Backup" else "Digunakan"
            self.form_kondisi = "Baik"
            self.form_attributes = {
                "jenis": sub,
                "os": "",
                "ram": "",
                "vga": "",
                "cpu": "",
                "mainboard": "",
                "hdd_ssd": "",
            }
            return

        if kategori in (
            "Monitor",
            "Keyboard & Mouse",
            "SSD & HDD",
            "RAM",
            "UPS",
            "Furnitur",
        ):
            sub = (
                self.active_tab
                if self.active_tab in ("Digunakan", "Tidak Digunakan")
                else "Digunakan"
            )
            self.form_sub_kategori = sub
            self.form_status = sub
        elif kategori == "CCTV":
            self.form_sub_kategori = ""
            self.form_status = ""
        else:
            self.form_sub_kategori = ""
            self.form_status = "Digunakan"

        self.form_kondisi = "" if kategori == "Furnitur" else "Baik"
        if kategori == "Lainnya":
            if USE_MOCK:
                self.custom_tables = api_client.get_custom_tables_sync()
            if self.custom_tables:
                chosen = self._find_custom_table_by_id(self.active_custom_table_id)
                self.form_custom_table_id = str(chosen.get("id", ""))
                self.form_custom_table_name = str(chosen.get("nama", ""))
                self.form_custom_values = {
                    str(c.get("key") or ""): ""
                    for c in (chosen.get("columns") or [])
                    if isinstance(c, dict) and c.get("key")
                }
            else:
                self.form_custom_table_id = ""
                self.form_custom_table_name = ""
                self.form_custom_values = {}
        else:
            self.form_custom_table_id = ""
            self.form_custom_table_name = ""
            self.form_custom_values = {}
        self.form_custom_fields = [{"label": "Harga", "value": ""}]

        attrs: dict[str, Any] = {
            "merk": "",
            "ukuran_layar": "",
            "konektivitas": [],
            "os": "",
            "merk_ukuran": "",
            "tipe_memori": "",
            "jenis_aki": "",
            "kapasitas_watt": "",
            "id_pc_terhubung": "",
            "ruangan": "",
            "terakhir_cleaning": "",
            "cleaning_berikutnya": "",
            "jenis_kendaraan": "",
            "merk_tipe": "",
            "plat_nomor": "",
            "pajak_tahunan": "",
            "pajak_5tahunan": "",
            "terakhir_service": "",
            "service_berikutnya": "",
            "jenis_furnitur": "",
            "jenis_perangkat": "",
            "ip_ssid": "",
        }
        self.form_attributes = attrs

    def _collect_empty_required_fields(self) -> list[tuple[str, str]]:
        """Identifikasi field wajib kosong pada state form (Keputusan 2, 3, 4, 5, 7, 8)."""
        kat = self.form_kategori
        sub = self.form_sub_kategori
        attrs = self.form_attributes or {}
        user_val = self.form_digunakan_oleh.strip()
        nama_val = self.form_nama_aset.strip()
        lokasi_val = self.form_lokasi.strip()
        missing: list[tuple[str, str]] = []

        if kat == "Komputer":
            if sub != "Backup" and not nama_val:
                missing.append(("nama_aset", "Nama Aset / Hostname"))
            if sub == "Operasional" and not user_val:
                missing.append(("digunakan_oleh", "User / Pengguna"))
            if sub != "Backup" and not str(attrs.get("os", "")).strip():
                missing.append(("os", "Operasi System"))
            for req_k, req_lbl in (
                ("ram", "RAM"),
                ("cpu", "Processor"),
                ("mainboard", "Mainboard"),
            ):
                if not str(attrs.get(req_k, "")).strip():
                    missing.append((req_k, req_lbl))
            if sub != "Backup" and not str(attrs.get("hdd_ssd", "")).strip():
                missing.append(("hdd_ssd", "SSD/HDD"))
        elif kat == "Laptop":
            if not user_val:
                missing.append(("digunakan_oleh", "Pengguna"))
            if not str(attrs.get("os", "")).strip():
                missing.append(("os", "Operasi System"))
        elif kat == "Monitor":
            if sub == "Digunakan" and not user_val:
                missing.append(("digunakan_oleh", "Pengguna"))
            if not str(attrs.get("merk", "")).strip():
                missing.append(("merk", "Merk Monitor"))
            if not str(attrs.get("ukuran_layar", "")).strip():
                missing.append(("ukuran_layar", "Ukuran Layar"))
            if not (attrs.get("konektivitas") or []):
                missing.append(("konektivitas", "Konektivitas"))
        elif kat == "Keyboard & Mouse":
            if sub == "Digunakan" and not user_val:
                missing.append(("digunakan_oleh", "Pengguna"))
            if not str(attrs.get("merk", "")).strip():
                missing.append(("merk", "Merk"))
        elif kat in ("SSD & HDD", "RAM"):
            if sub == "Digunakan" and not user_val:
                missing.append(("digunakan_oleh", "ID Aset Komputer (Pengguna)"))
            if not str(attrs.get("merk_ukuran", "")).strip():
                missing.append(("merk_ukuran", f"Merk serta Ukuran {kat}"))
            if not str(attrs.get("tipe_memori", "")).strip():
                missing.append(("tipe_memori", f"Tipe {kat}"))
        elif kat == "UPS":
            if not str(attrs.get("merk", "")).strip():
                missing.append(("merk", "Merk UPS"))
            if not str(attrs.get("jenis_aki", "")).strip():
                missing.append(("jenis_aki", "Kategori Aki"))
            if not str(attrs.get("kapasitas_watt", "")).strip():
                missing.append(("kapasitas_watt", "Kapasitas (Satuan Watt)"))
            has_pc = bool(self.form_ups_selected_pcs) or bool(
                str(attrs.get("id_pc_terhubung", "")).strip()
            )
            if sub == "Digunakan" and not has_pc:
                missing.append(("id_pc_terhubung", "ID PC"))
        elif kat == "AC":
            if not str(attrs.get("merk", "")).strip():
                missing.append(("merk", "Merk AC"))
            if not str(attrs.get("ruangan", "")).strip():
                missing.append(("ruangan", "Ruangan"))
        elif kat == "CCTV":
            if not str(attrs.get("merk", "")).strip():
                missing.append(("merk", "Merk CCTV"))
            if not str(attrs.get("ruangan", "")).strip():
                missing.append(("ruangan", "Ruangan"))
            if not self.form_status.strip():
                missing.append(("status", "Status CCTV"))
        elif kat == "Kendaraan":
            for req_k, req_lbl in (
                ("jenis_kendaraan", "Jenis Kendaraan"),
                ("merk_tipe", "Merk Tipe Kendaraan"),
                ("plat_nomor", "Plat Nomor"),
                ("pajak_tahunan", "Tanggal Jatuh Tempo Pajak Tahunan"),
                ("pajak_5tahunan", "Tanggal Jatuh Tempo Pajak 5 Tahunan"),
            ):
                if not str(attrs.get(req_k, "")).strip():
                    missing.append((req_k, req_lbl))
        elif kat == "Furnitur":
            if not str(attrs.get("jenis_furnitur", "")).strip():
                missing.append(("jenis_furnitur", "Jenis Furnitur"))
            if sub == "Digunakan" and not user_val:
                missing.append(("digunakan_oleh", "Digunakan (User)"))
            if not self.form_kondisi.strip():
                missing.append(("kondisi", "Kondisi Furnitur"))
        elif kat == "Jaringan":
            for req_k, req_lbl in (
                ("jenis_perangkat", "Jenis Perangkat"),
                ("merk_tipe", "Merk & Tipe Model"),
                ("ruangan", "Ruangan / Titik Penempatan"),
            ):
                if not str(attrs.get(req_k, "")).strip():
                    missing.append((req_k, req_lbl))
        else:
            if not self.form_custom_table_id.strip():
                missing.append(("custom_table_id", "Tabel Kustom"))
            else:
                has_any_val = any(
                    (v or "").strip() != ""
                    for v in (self.form_custom_values or {}).values()
                )
                if not has_any_val:
                    missing.append(("custom_values", "Minimal satu kolom data"))

        if kat != "Lainnya" and not lokasi_val:
            missing.append(("lokasi", "Lokasi"))

        return missing

    @rx.event
    def open_add_modal(self) -> None:
        self.form_mode = "add"
        self.form_error = ""
        self.form_warning = ""
        self.form_sn_warning = ""
        self.is_saving = False
        self.form_maintenance_dates_locked = False
        self.form_orig_item = {}
        self.form_initial_snapshot = {}
        self.form_orig_empty_required = []
        self.form_duplicate_count = "1"
        self.duplicate_count_form = 1
        if USE_MOCK or not self.computer_id_options:
            self.computer_id_options = api_client.get_computer_ids_sync()
        if USE_MOCK:
            self.custom_tables = api_client.get_custom_tables_sync()

        cfg = get_config_by_slug(self.current_slug)
        if cfg:
            self.form_category_locked = True
            self.form_kategori = cfg["included_categories"][0]
        else:
            self.form_category_locked = False
            self.form_kategori = "Komputer"

        self.form_nama_aset = ""
        self.form_sn_pid = ""
        self.form_tanggal_masuk = date.today().isoformat()
        self.form_tanggal_keluar = ""
        self.form_kepemilikan = "XML"
        self.form_lokasi = ""
        self.form_digunakan_oleh = ""
        self.form_catatan = ""
        self._init_default_attributes(self.form_kategori)
        self.form_id_aset = api_client.peek_next_id_sync(
            self.form_kategori,
            jenis=self.form_sub_kategori,
        )
        self.form_modal_open = True

    def _populate_form_from_item(self, item: dict[str, Any], mode: str) -> None:
        plain_item = _to_plain(item)
        self.form_mode = mode
        self.form_error = ""
        self.form_warning = ""
        self.is_saving = False
        self.form_duplicate_count = "1"
        self.duplicate_count_form = 1
        if USE_MOCK or not self.computer_id_options:
            self.computer_id_options = api_client.get_computer_ids_sync()

        raw_kat = str(plain_item.get("kategori") or "Komputer")
        cfg = get_config_for_category_name(raw_kat)
        kategori = cfg["included_categories"][0] if cfg else raw_kat
        self.form_kategori = kategori
        self.form_category_locked = self.current_slug != ""

        self._init_default_attributes(kategori)

        self.form_nama_aset = str(plain_item.get("nama_aset") or "")
        self.form_sn_pid = _clean_display(plain_item.get("sn_pid"))
        if mode == "edit":
            self.form_tanggal_masuk = _clean_display(
                plain_item.get("tanggal_masuk_gudang")
                or plain_item.get("tanggal_masuk")
                or plain_item.get("tanggal_perolehan")
            )
            self.form_tanggal_keluar = _clean_display(plain_item.get("tanggal_keluar_gudang"))
            self.form_kepemilikan = _clean_display(plain_item.get("kepemilikan"))
        else:
            self.form_tanggal_masuk = date.today().isoformat()
            self.form_tanggal_keluar = ""
            self.form_kepemilikan = _clean_display(plain_item.get("kepemilikan")) or "XML"

        raw_lok = _clean_display(plain_item.get("lokasi"))
        if raw_lok.lower() in _LEGACY_BLOK14_LOCATIONS:
            self.form_lokasi = "Blok 14"
        elif raw_lok:
            self.form_lokasi = raw_lok
        else:
            self.form_lokasi = ""

        self.form_kondisi = _clean_display(plain_item.get("kondisi"))
        st_val = _clean_display(plain_item.get("status"))
        self.form_status = st_val
        self.form_digunakan_oleh = _clean_display(plain_item.get("digunakan_oleh"))
        self.form_catatan = _clean_display(plain_item.get("catatan"))

        attrs: dict[str, Any] = dict(self.form_attributes)
        raw_attrs: dict[str, Any] = _to_plain(plain_item.get("attributes") or {})
        has_maint_records = bool(
            plain_item.get("has_maintenance_records")
            or raw_attrs.get("has_maintenance_records", False)
        )
        self.form_maintenance_dates_locked = (mode == "edit") and has_maint_records
        for k, v in raw_attrs.items():
            if k == "has_maintenance_records":
                continue
            if k == "konektivitas" and isinstance(v, list):
                attrs[k] = [str(x) for x in v]
            elif k == "custom_fields" and isinstance(v, list):
                self.form_custom_fields = [
                    {
                        "label": str(r.get("label", "")),
                        "value": str(r.get("value", "")),
                    }
                    for r in v
                    if isinstance(r, dict)
                ] or [{"label": "Harga", "value": ""}]
            elif k in _MAINTENANCE_DATE_ATTRS:
                attrs[k] = "" if mode != "edit" else _to_iso_date_str(v)
            else:
                attrs[k] = _clean_display(v)

        if mode == "edit":
            if kategori == "AC":
                if not attrs.get("terakhir_cleaning"):
                    attrs["terakhir_cleaning"] = _to_iso_date_str(
                        plain_item.get("terakhir_cleaning")
                    )
                if not attrs.get("cleaning_berikutnya"):
                    attrs["cleaning_berikutnya"] = _to_iso_date_str(
                        plain_item.get("cleaning_berikutnya")
                    )
            elif kategori == "Kendaraan":
                if not attrs.get("terakhir_service"):
                    attrs["terakhir_service"] = _to_iso_date_str(
                        plain_item.get("terakhir_service")
                    )
                if not attrs.get("service_berikutnya"):
                    attrs["service_berikutnya"] = _to_iso_date_str(
                        plain_item.get("service_berikutnya")
                    )

        if kategori == "Komputer":
            j_val = _clean_display(attrs.get("jenis")) or _clean_display(plain_item.get("jenis"))
            if not j_val:
                if raw_kat.lower() == "server":
                    j_val = "Backup" if st_val in ("Cadangan", "Backup") else "Server"
                else:
                    j_val = "Backup" if st_val in ("Cadangan", "Backup") else "Operasional"
            self.form_sub_kategori = (
                j_val if j_val in ("Operasional", "Server", "Backup") else "Operasional"
            )
            attrs["jenis"] = self.form_sub_kategori
            for spec_key in ("os", "ram", "vga", "cpu", "mainboard", "hdd_ssd"):
                if not _clean_display(attrs.get(spec_key)):
                    attrs[spec_key] = _clean_display(plain_item.get(spec_key))
        elif kategori == "UPS":
            self.form_sub_kategori = (
                "Digunakan" if st_val == "Digunakan" else "Tidak Digunakan"
            )
            merk_val = (
                _clean_display(attrs.get("merk"))
                or _clean_display(plain_item.get("merk"))
                or _clean_display(plain_item.get("merek"))
                or _extract_ups_merk_from_name(self.form_nama_aset)
            )
            attrs["merk"] = merk_val
            aki_val = (
                _clean_display(attrs.get("jenis_aki"))
                or _clean_display(plain_item.get("jenis_aki"))
                or _clean_display(plain_item.get("baterai"))
            )
            if aki_val:
                attrs["jenis_aki"] = aki_val
            watt_val = (
                _clean_display(attrs.get("kapasitas_watt"))
                or _clean_display(plain_item.get("kapasitas_watt"))
                or _clean_display(attrs.get("kapasitas_va"))
                or _clean_display(plain_item.get("kapasitas_va"))
            )
            attrs["kapasitas_watt"] = watt_val
            id_pc_val = (
                _clean_display(attrs.get("id_pc_terhubung"))
                or _clean_display(plain_item.get("id_pc_terhubung"))
                or _clean_display(attrs.get("beban_perangkat"))
                or _clean_display(plain_item.get("beban_perangkat"))
            )
            if id_pc_val.upper() == "BACKUP":
                id_pc_val = ""
            attrs["id_pc_terhubung"] = id_pc_val
            self.form_ups_selected_pcs = _parse_ups_pc_list(id_pc_val)
            self.form_ups_pc_picker = ""
        elif kategori in ("SSD & HDD", "RAM"):
            self.form_sub_kategori = (
                "Digunakan" if st_val == "Digunakan" else "Tidak Digunakan"
            )
            attrs["merk_ukuran"] = (
                _clean_display(attrs.get("merk_ukuran"))
                or _clean_display(plain_item.get("merk_ukuran"))
                or self.form_nama_aset
            )
            tipe_val = (
                _clean_display(attrs.get("tipe_memori"))
                or _clean_display(attrs.get("tipe"))
                or _clean_display(plain_item.get("tipe_memori"))
            )
            if tipe_val:
                attrs["tipe_memori"] = tipe_val
        elif kategori in ("Monitor", "Keyboard & Mouse", "Furnitur"):
            self.form_sub_kategori = (
                "Digunakan" if st_val == "Digunakan" else "Tidak Digunakan"
            )
            if kategori == "Monitor":
                attrs["merk"] = _clean_display(attrs.get("merk")) or _clean_display(
                    plain_item.get("merk")
                )
                attrs["ukuran_layar"] = _clean_display(
                    attrs.get("ukuran_layar")
                ) or _clean_display(plain_item.get("ukuran_layar"))
                if not attrs.get("konektivitas") and isinstance(
                    plain_item.get("konektivitas"), list
                ):
                    attrs["konektivitas"] = [str(x) for x in plain_item["konektivitas"]]
            elif kategori == "Keyboard & Mouse":
                attrs["merk"] = _clean_display(attrs.get("merk")) or _clean_display(
                    plain_item.get("merk")
                )
            elif kategori == "Furnitur":
                jf = _clean_display(attrs.get("jenis_furnitur")) or _clean_display(
                    plain_item.get("jenis_furnitur")
                )
                if jf:
                    attrs["jenis_furnitur"] = jf
        elif kategori == "Lainnya":
            if USE_MOCK:
                self.custom_tables = api_client.get_custom_tables_sync()
            raw_tid = plain_item.get("custom_table_id")
            if raw_tid is None:
                raw_tid = raw_attrs.get("custom_table_id")
            matched_tbl: dict[str, Any] = {}
            if raw_tid not in (None, "", "—"):
                for t in self.custom_tables:
                    if str(t.get("id", "")) == str(raw_tid):
                        matched_tbl = _to_plain(t)
                        break
            if not matched_tbl:
                fallback_tbl_name = _clean_display(
                    raw_attrs.get("kategori_kustom") or plain_item.get("kategori_kustom")
                )
                for t in self.custom_tables:
                    if str(t.get("nama") or "").strip().lower() == fallback_tbl_name.lower():
                        matched_tbl = _to_plain(t)
                        break

            self.form_custom_table_id = str(matched_tbl.get("id") or (raw_tid or ""))
            self.form_custom_table_name = str(
                matched_tbl.get("nama")
                or _clean_display(
                    raw_attrs.get("kategori_kustom") or plain_item.get("kategori_kustom")
                )
            )
            raw_cv = plain_item.get("custom_values")
            if not isinstance(raw_cv, dict):
                raw_cv = (
                    raw_attrs.get("custom_values")
                    if isinstance(raw_attrs.get("custom_values"), dict)
                    else {}
                )
            populated_cv: dict[str, str] = {}
            for col_def in (matched_tbl.get("columns") or []):
                if not isinstance(col_def, dict):
                    continue
                ckey = str(col_def.get("key") or "")
                if not ckey:
                    continue
                val_raw = raw_cv.get(ckey, "")
                populated_cv[ckey] = "" if val_raw is None else str(val_raw)
            for k_extra, v_extra in raw_cv.items():
                if k_extra not in populated_cv:
                    populated_cv[str(k_extra)] = "" if v_extra is None else str(v_extra)
            self.form_custom_values = populated_cv

        self.form_attributes = attrs

        if mode == "edit":
            self.form_id_aset = str(plain_item.get("id_aset") or "")
            self.form_orig_item = plain_item
            self.form_initial_snapshot = {
                "kategori": self.form_kategori,
                "sub_kategori": self.form_sub_kategori,
                "nama_aset": self.form_nama_aset,
                "sn_pid": self.form_sn_pid,
                "tanggal_masuk_gudang": self.form_tanggal_masuk,
                "tanggal_keluar_gudang": self.form_tanggal_keluar,
                "kepemilikan": self.form_kepemilikan,
                "lokasi": self.form_lokasi,
                "kondisi": self.form_kondisi,
                "status": self.form_status,
                "digunakan_oleh": self.form_digunakan_oleh,
                "catatan": self.form_catatan,
                "custom_table_id": self.form_custom_table_id,
                "custom_table_name": self.form_custom_table_name,
                "custom_values": _to_plain(self.form_custom_values),
                "custom_fields": _to_plain(self.form_custom_fields),
                "attributes": _to_plain(attrs),
            }
            missing_orig = self._collect_empty_required_fields()
            self.form_orig_empty_required = [k for k, _ in missing_orig]
            if missing_orig:
                labels = ", ".join(lbl for _, lbl in missing_orig)
                self.form_warning = (
                    f"Data lama memiliki field wajib yang masih kosong ({labels}). "
                    "Perubahan tetap dapat disimpan."
                )
        else:
            self.form_id_aset = api_client.peek_next_id_sync(
                kategori,
                jenis=self.form_sub_kategori,
            )
            self.form_orig_item = {}
            self.form_initial_snapshot = {}
            self.form_orig_empty_required = []

        self._check_sn_warning()
        self.form_modal_open = True

    @rx.event
    def open_edit_modal(self, row_id: str) -> None:
        target_id = row_id or self.active_asset_id
        for item in self.items:
            if item.get("id_aset") == target_id:
                self._populate_form_from_item(item, mode="edit")
                return

    @rx.event
    def open_duplicate_modal(self, row_id: str) -> None:
        target_id = row_id or self.active_asset_id
        for item in self.items:
            if item.get("id_aset") == target_id:
                self._populate_form_from_item(item, mode="add")
                return

    @rx.event
    def edit_active_asset(self) -> None:
        """Buka modal edit untuk aset aktif di detail drawer."""
        self.open_edit_modal(self.active_asset_id)

    @rx.event
    def duplicate_active_asset(self) -> None:
        """Buka modal duplikat untuk aset aktif di detail drawer."""
        self.open_duplicate_modal(self.active_asset_id)

    @rx.event
    def close_form_modal(self) -> None:
        if self.is_saving:
            return
        if self.form_modal_open:
            self.form_modal_open = False
        self.form_error = ""
        self.form_warning = ""
        self.form_sn_warning = ""

    @rx.event
    def set_form_kategori(self, val: str) -> None:
        self.form_kategori = val
        self._init_default_attributes(val)
        if self.form_mode == "add":
            self.form_id_aset = api_client.peek_next_id_sync(
                val,
                jenis=self.form_sub_kategori,
            )

    @rx.event
    def set_form_nama_aset(self, val: str) -> None:
        self.form_nama_aset = val

    def _check_sn_warning(self) -> None:
        exclude = self.form_id_aset if self.form_mode == "edit" else ""
        dup_id = api_client.check_sn_duplicate_sync(self.form_sn_pid, exclude_id=exclude)
        if dup_id:
            self.form_sn_warning = f"SN/PID ini sudah dipakai oleh {dup_id}"
        else:
            self.form_sn_warning = ""

    @rx.event
    def set_form_sn_pid(self, val: str) -> None:
        self.form_sn_pid = val
        self._check_sn_warning()

    @rx.event
    def set_form_tanggal_masuk(self, val: str) -> None:
        self.form_tanggal_masuk = val

    @rx.event
    def set_form_tanggal_keluar(self, val: str) -> None:
        self.form_tanggal_keluar = val

    @rx.event
    def set_form_kepemilikan(self, val: str) -> None:
        self.form_kepemilikan = val

    @rx.event
    def set_form_lokasi(self, val: str) -> None:
        self.form_lokasi = val

    @rx.event
    def set_form_kondisi(self, val: str) -> None:
        self.form_kondisi = val

    @rx.event
    def set_form_status(self, val: str) -> None:
        self.form_status = val
        if val == "Tidak Digunakan":
            self.form_digunakan_oleh = ""

    @rx.event
    def set_form_digunakan_oleh(self, val: str) -> None:
        self.form_digunakan_oleh = val

    @rx.event
    def set_form_catatan(self, val: str) -> None:
        self.form_catatan = val

    @rx.event
    def set_duplicate_count(self, value: str | float | int) -> None:
        """Atur jumlah unit dengan validasi ketat (maksimal 50)."""
        try:
            count = int(float(value)) if isinstance(value, (float, str)) else int(value)
            if count < 1:
                count = 1
            elif count > 50:
                count = 50
            self.duplicate_count_form = count
        except (ValueError, TypeError):
            self.duplicate_count_form = 1
        self.form_duplicate_count = str(self.duplicate_count_form)

    @rx.event
    def set_form_duplicate_count(self, val: str | float | int) -> None:
        self.set_duplicate_count(val)

    @rx.event
    def set_form_attr(self, key: str, val: str) -> None:
        if self.form_maintenance_dates_locked and key in _MAINTENANCE_DATE_ATTRS:
            return
        updated = dict(self.form_attributes)
        updated[key] = val
        self.form_attributes = updated
        if key == "id_pc_terhubung":
            self.form_ups_selected_pcs = _parse_ups_pc_list(val)

    def _validate_and_build_payload(self) -> dict[str, Any] | None:
        """Validasi form 13 kategori dan bangun payload (delta bersih saat Edit)."""
        self.form_error = ""
        is_edit = self.form_mode == "edit"
        orig_empty = set(self.form_orig_empty_required) if is_edit else set()

        missing_fields = self._collect_empty_required_fields()
        blocking_missing = [
            (k, lbl) for k, lbl in missing_fields if not (is_edit and k in orig_empty)
        ]
        legacy_warnings = [lbl for k, lbl in missing_fields if (is_edit and k in orig_empty)]

        if blocking_missing:
            _, first_lbl = blocking_missing[0]
            self.form_error = f"Field '{first_lbl}' wajib diisi."
            return None

        if legacy_warnings:
            self.form_warning = (
                f"Data lama memiliki field wajib yang masih kosong ({', '.join(legacy_warnings)}). "
                "Perubahan tetap dapat disimpan."
            )
        else:
            self.form_warning = ""

        kat = self.form_kategori
        sub = self.form_sub_kategori
        attrs: dict[str, Any] = _to_plain(self.form_attributes or {})
        attrs.pop("has_maintenance_records", None)
        for m_key in _MAINTENANCE_DATE_ATTRS:
            if m_key in attrs:
                attrs[m_key] = _to_iso_date_str(attrs[m_key])
        user_val = self.form_digunakan_oleh.strip()
        nama_input = self.form_nama_aset.strip()
        status_final = self.form_status
        custom_lokasi = ""
        custom_catatan = ""

        if kat == "Komputer":
            attrs["jenis"] = sub or "Operasional"
            status_final = "Backup" if sub == "Backup" else "Digunakan"
            nama_final = f"PC Backup {self.form_id_aset}" if sub == "Backup" else nama_input
            if sub != "Operasional":
                user_val = ""
        elif kat == "Laptop":
            status_final = "Digunakan"
            merk_lpt = str(attrs.get("merk", "")).strip()
            nama_final = f"Laptop {merk_lpt or user_val}".strip()
        elif kat == "Monitor":
            status_final = sub or "Digunakan"
            if status_final != "Digunakan":
                user_val = ""
            uk_disp = format_ukuran_layar(attrs.get("ukuran_layar", ""))
            nama_final = f"Monitor {attrs.get('merk', '')} {uk_disp}".strip()
        elif kat == "Keyboard & Mouse":
            status_final = sub or "Digunakan"
            if status_final != "Digunakan":
                user_val = ""
            nama_final = f"KBM {attrs.get('merk', '')}".strip()
        elif kat in ("SSD & HDD", "RAM"):
            status_final = sub or "Digunakan"
            if status_final != "Digunakan":
                user_val = ""
            nama_final = str(attrs.get("merk_ukuran", "")).strip()
        elif kat == "UPS":
            status_final = sub or "Digunakan"
            id_pc = (
                ", ".join(self.form_ups_selected_pcs)
                if self.form_ups_selected_pcs
                else str(attrs.get("id_pc_terhubung", "")).strip()
            )
            if status_final != "Digunakan":
                attrs["id_pc_terhubung"] = ""
                user_val = ""
            else:
                attrs["id_pc_terhubung"] = id_pc
                user_val = id_pc
            nama_final = (
                f"UPS {attrs.get('merk', '')} {attrs.get('kapasitas_watt', '')}W"
            ).strip()
        elif kat == "AC":
            status_final = "Digunakan"
            user_val = str(attrs.get("ruangan", "")).strip()
            nama_final = f"AC {attrs.get('merk', '')} - {user_val}".strip()
        elif kat == "CCTV":
            status_final = self.form_status or "Aktif"
            attrs["status_cctv"] = status_final
            user_val = str(attrs.get("ruangan", "")).strip()
            nama_final = f"CCTV {attrs.get('merk', '')} - {user_val}".strip()
        elif kat == "Kendaraan":
            status_final = "Digunakan"
            user_val = str(attrs.get("plat_nomor", "")).strip()
            nama_final = f"{attrs.get('merk_tipe', '')} ({user_val})".strip()
        elif kat == "Furnitur":
            status_final = sub or "Digunakan"
            if status_final != "Digunakan":
                user_val = ""
            nama_final = f"{attrs.get('jenis_furnitur', 'Furnitur')} - {self.form_lokasi}".strip()
        elif kat == "Jaringan":
            status_final = "Digunakan"
            user_val = str(attrs.get("ruangan", "")).strip()
            nama_final = (
                f"{attrs.get('jenis_perangkat', '')} {attrs.get('merk_tipe', '')}"
            ).strip()
        else:
            selected_tbl = self.form_selected_custom_table
            if not selected_tbl:
                self.form_error = "Pilih tabel kustom terlebih dahulu."
                return None
            tbl_id_int = int(selected_tbl["id"])
            tbl_name = str(selected_tbl.get("nama") or "")
            tbl_cols = list(selected_tbl.get("columns") or [])
            try:
                coerced_cv = validate_and_coerce_custom_values(
                    tbl_cols,
                    _to_plain(self.form_custom_values or {}),
                )
            except ValueError as exc:
                self.form_error = str(exc)
                return None
            sem = extract_semantic_custom_fields(tbl_cols, coerced_cv)
            nama_final = (
                sem["nama"]
                if (sem["has_nama_col"] and sem["nama"])
                else (sem["first_nonempty"] or nama_input or tbl_name)
            )
            custom_lokasi = (
                normalize_custom_location(sem["lokasi"])
                if sem["has_lokasi_col"]
                else normalize_custom_location(self.form_lokasi)
            )
            custom_catatan = (
                sem["keterangan"]
                if sem["has_keterangan_col"]
                else self.form_catatan.strip()
            )
            summary_str = build_custom_summary(tbl_cols, coerced_cv)
            attrs["custom_table_id"] = tbl_id_int
            attrs["kategori_kustom"] = tbl_name
            attrs["custom_values"] = coerced_cv
            attrs["ringkasan_kolom_kustom"] = summary_str
            status_final = "Digunakan"

        if not is_edit:
            payload_add: dict[str, Any] = {
                "nama_aset": nama_final,
                "kategori": kat,
                "sn_pid": self.form_sn_pid.strip(),
                "tanggal_masuk_gudang": self.form_tanggal_masuk.strip(),
                "tanggal_keluar_gudang": self.form_tanggal_keluar.strip(),
                "kepemilikan": self.form_kepemilikan,
                "lokasi": custom_lokasi if kat == "Lainnya" else self.form_lokasi,
                "kondisi": self.form_kondisi,
                "status": status_final,
                "digunakan_oleh": user_val,
                "catatan": custom_catatan if kat == "Lainnya" else self.form_catatan.strip(),
                "attributes": attrs,
            }
            if kat == "Lainnya":
                payload_add["custom_table_id"] = int(attrs["custom_table_id"])
                payload_add["custom_values"] = attrs["custom_values"]
            return payload_add

        # Mode EDIT: hanya sertakan field yang benar-benar diubah oleh pengguna
        orig = _to_plain(self.form_orig_item or {})
        snap = _to_plain(self.form_initial_snapshot or {})
        orig_attrs: dict[str, Any] = _to_plain(orig.get("attributes") or {})
        snap_attrs: dict[str, Any] = _to_plain(snap.get("attributes") or {})

        edit_payload: dict[str, Any] = {}
        kat_changed = kat != snap.get("kategori")
        sub_changed = sub != snap.get("sub_kategori")

        if kat_changed:
            edit_payload["kategori"] = kat
        elif kat == "Komputer" and sub_changed:
            if sub == "Server":
                edit_payload["kategori"] = "Server"
            elif str(orig.get("kategori") or "") == "Server" and sub == "Operasional":
                edit_payload["kategori"] = "PC"

        if kat_changed:
            edit_payload["status"] = status_final
        elif kat == "CCTV" and self.form_status != snap.get("status"):
            edit_payload["status"] = self.form_status
        elif sub_changed and kat in (
            "Komputer",
            "Monitor",
            "Keyboard & Mouse",
            "SSD & HDD",
            "RAM",
            "UPS",
            "Furnitur",
        ):
            edit_payload["status"] = status_final

        if self.form_sn_pid.strip() != str(snap.get("sn_pid") or "").strip():
            edit_payload["sn_pid"] = self.form_sn_pid.strip()
        if self.form_tanggal_masuk.strip() != str(snap.get("tanggal_masuk_gudang") or "").strip():
            edit_payload["tanggal_masuk_gudang"] = self.form_tanggal_masuk.strip()
        if self.form_tanggal_keluar.strip() != str(snap.get("tanggal_keluar_gudang") or "").strip():
            edit_payload["tanggal_keluar_gudang"] = self.form_tanggal_keluar.strip()
        if self.form_kepemilikan != snap.get("kepemilikan"):
            edit_payload["kepemilikan"] = self.form_kepemilikan
        if self.form_lokasi != snap.get("lokasi"):
            edit_payload["lokasi"] = self.form_lokasi
        if self.form_kondisi != snap.get("kondisi"):
            edit_payload["kondisi"] = self.form_kondisi
        if self.form_catatan.strip() != str(snap.get("catatan") or "").strip():
            edit_payload["catatan"] = self.form_catatan.strip()

        orig_user_form = str(snap.get("digunakan_oleh") or "").strip()
        if kat == "UPS":
            id_pc_changed = str(attrs.get("id_pc_terhubung") or "").strip() != str(
                snap_attrs.get("id_pc_terhubung") or ""
            ).strip()
            if id_pc_changed or sub_changed or kat_changed:
                edit_payload["digunakan_oleh"] = user_val
        elif kat in ("AC", "CCTV", "Jaringan"):
            ruang_changed = str(attrs.get("ruangan") or "").strip() != str(
                snap_attrs.get("ruangan") or ""
            ).strip()
            if ruang_changed or kat_changed:
                edit_payload["digunakan_oleh"] = user_val
        elif kat == "Kendaraan":
            plat_changed = str(attrs.get("plat_nomor") or "").strip() != str(
                snap_attrs.get("plat_nomor") or ""
            ).strip()
            if plat_changed or kat_changed:
                edit_payload["digunakan_oleh"] = user_val
        elif (
            self.form_digunakan_oleh.strip() != orig_user_form
            or sub_changed
            or kat_changed
        ):
            edit_payload["digunakan_oleh"] = user_val

        # Hitung diff atribut yang benar-benar diubah
        attrs_diff: dict[str, Any] = {}
        for k, v in attrs.items():
            if k in (
                "status_cctv",
                "custom_table_id",
                "kategori_kustom",
                "custom_values",
                "custom_fields",
                "ringkasan_kolom_kustom",
                "has_maintenance_records",
            ):
                continue
            if self.form_maintenance_dates_locked and k in _MAINTENANCE_DATE_ATTRS:
                continue
            if v != snap_attrs.get(k):
                attrs_diff[k] = v

        if kat == "CCTV" and self.form_status != snap.get("status"):
            attrs_diff["status_cctv"] = self.form_status

        custom_changed = False
        if kat == "Lainnya":
            snap_tid = str(snap.get("custom_table_id") or "").strip()
            snap_cv = _to_plain(snap.get("custom_values") or {})
            cur_cv = _to_plain(self.form_custom_values or {})
            if self.form_custom_table_id.strip() != snap_tid or cur_cv != snap_cv or kat_changed:
                custom_changed = True
                edit_payload["custom_table_id"] = int(attrs["custom_table_id"])
                edit_payload["custom_values"] = attrs["custom_values"]
                edit_payload["lokasi"] = custom_lokasi
                edit_payload["catatan"] = custom_catatan
                attrs_diff["custom_table_id"] = int(attrs["custom_table_id"])
                attrs_diff["kategori_kustom"] = attrs.get("kategori_kustom", "")
                attrs_diff["custom_values"] = attrs["custom_values"]
                attrs_diff["ringkasan_kolom_kustom"] = attrs.get("ringkasan_kolom_kustom", "—")

        # Perbarui nama_aset hanya jika pengguna mengubah field terkait
        name_should_update = False
        if kat_changed:
            name_should_update = True
        elif kat == "Komputer":
            if nama_input != str(snap.get("nama_aset") or "").strip():
                name_should_update = True
            elif sub_changed and sub == "Backup":
                name_should_update = True
        elif kat == "Lainnya":
            name_should_update = custom_changed
        elif kat == "Laptop":
            name_should_update = ("merk" in attrs_diff) or ("digunakan_oleh" in edit_payload)
        elif kat == "Monitor":
            name_should_update = ("merk" in attrs_diff) or ("ukuran_layar" in attrs_diff)
        elif kat == "Keyboard & Mouse":
            name_should_update = "merk" in attrs_diff
        elif kat in ("SSD & HDD", "RAM"):
            name_should_update = "merk_ukuran" in attrs_diff
        elif kat == "UPS":
            name_should_update = ("merk" in attrs_diff) or ("kapasitas_watt" in attrs_diff)
        elif kat in ("AC", "CCTV"):
            name_should_update = ("merk" in attrs_diff) or ("ruangan" in attrs_diff)
        elif kat == "Kendaraan":
            name_should_update = ("merk_tipe" in attrs_diff) or ("plat_nomor" in attrs_diff)
        elif kat == "Furnitur":
            name_should_update = ("jenis_furnitur" in attrs_diff) or ("lokasi" in edit_payload)
        elif kat == "Jaringan":
            name_should_update = ("jenis_perangkat" in attrs_diff) or ("merk_tipe" in attrs_diff)

        if name_should_update and nama_final:
            edit_payload["nama_aset"] = nama_final

        if kat_changed:
            edit_payload["attributes"] = attrs
        elif attrs_diff:
            merged_attrs = {
                k: v for k, v in orig_attrs.items() if k != "has_maintenance_records"
            }
            merged_attrs.update(attrs_diff)
            if "id_pc_terhubung" in attrs_diff and "beban_perangkat" in orig_attrs:
                merged_attrs["beban_perangkat"] = attrs_diff["id_pc_terhubung"]
            if "tipe_memori" in attrs_diff and "tipe" in orig_attrs:
                merged_attrs["tipe"] = attrs_diff["tipe_memori"]
            if "os" in attrs_diff and "operasi_system" in orig_attrs:
                merged_attrs["operasi_system"] = attrs_diff["os"]
            edit_payload["attributes"] = merged_attrs

        return edit_payload

    @rx.event
    async def save_asset_form(self) -> None:
        if self.is_saving:
            return
        payload = self._validate_and_build_payload()
        if payload is None:
            return

        self.is_saving = True
        self.form_error = ""
        try:
            if self.form_mode == "edit":
                await api_client.update_asset(asset_id=self.form_id_aset, payload=payload)
            else:
                try:
                    dup_count = int(self.form_duplicate_count.strip())
                    dup_count = max(1, min(50, dup_count))
                except (ValueError, AttributeError):
                    dup_count = max(1, min(50, getattr(self, "duplicate_count_form", 1)))
                await api_client.create_assets(payload=payload, duplicate_count=dup_count)

            self.form_modal_open = False
            self.form_warning = ""
            await self.fetch_assets()
            if self.form_mode == "edit" and self.detail_asset_id == self.form_id_aset:
                await self.load_asset_detail_page()
        except Exception as exc:
            self.form_error = str(exc) or "Gagal menyimpan data aset."
        finally:
            self.is_saving = False

    @rx.event
    async def save_and_add_another(self) -> None:
        if self.is_saving:
            return
        payload = self._validate_and_build_payload()
        if payload is None:
            return

        self.is_saving = True
        self.form_error = ""
        try:
            try:
                dup_count = int(self.form_duplicate_count.strip())
                dup_count = max(1, min(50, dup_count))
            except (ValueError, AttributeError):
                dup_count = max(1, min(50, getattr(self, "duplicate_count_form", 1)))
            await api_client.create_assets(payload=payload, duplicate_count=dup_count)
            await self.fetch_assets()
        except Exception as exc:
            self.form_error = str(exc) or "Gagal menyimpan data aset."
            return
        finally:
            self.is_saving = False

        self.open_add_modal()

    # --- EVENT HANDLERS: HAPUS ASET ---

    @rx.event
    def confirm_delete_asset(self, row_id: str) -> None:
        target_id = row_id or self.active_asset_id
        for item in self.items:
            if item.get("id_aset") == target_id:
                self.asset_to_delete = target_id
                self.asset_to_delete_label = str(item.get("nama_aset", target_id))
                self.delete_error = ""
                self.is_deleting = False
                self.delete_dialog_open = True
                return

    @rx.event
    def delete_active_asset(self) -> None:
        """Buka dialog konfirmasi hapus untuk aset aktif di detail drawer."""
        self.confirm_delete_asset(self.active_asset_id)

    @rx.event
    def cancel_delete(self) -> None:
        if self.is_deleting:
            return
        if self.delete_dialog_open:
            self.delete_dialog_open = False
        self.asset_to_delete = ""
        self.asset_to_delete_label = ""
        self.delete_error = ""

    @rx.event
    async def execute_delete_asset(self) -> None:
        if self.is_deleting or not self.asset_to_delete:
            return
        self.is_deleting = True
        self.delete_error = ""
        try:
            await api_client.delete_asset(asset_id=self.asset_to_delete)
            if self.active_asset_id == self.asset_to_delete:
                self.drawer_open = False
                self.active_asset_id = ""
            self.selected_ids = [x for x in self.selected_ids if x != self.asset_to_delete]
            self.delete_dialog_open = False
            self.asset_to_delete = ""
            self.asset_to_delete_label = ""
            await self.fetch_assets()
        except Exception as exc:
            self.delete_error = str(exc) or "Gagal menghapus aset."
        finally:
            self.is_deleting = False

    # --- COMPUTED VARS & EVENT HANDLERS FASE 2: DETAIL ASET (/assets/[id]) ---

    @rx.var(cache=True)
    def detail_category_hierarchy(self) -> str:
        kat = str(self.detail_asset.get("kategori") or "PC")
        grp = str(self.detail_asset.get("category_group") or "Perangkat IT")
        return f"{grp} › {kat}"

    @rx.var(cache=True)
    def detail_monitor_display(self) -> str:
        if self.detail_monitors:
            m0 = self.detail_monitors[0]
            return f'24" FHD (dari aset {m0.get("id_aset", "")})'
        return str(self.detail_asset.get("monitor") or "—")

    @rx.var(cache=True)
    def detail_primary_ip_summary(self) -> str:
        if self.detail_ips:
            return str(self.detail_ips[0].get("summary", "—"))
        ip_raw = str(self.detail_asset.get("ip_address") or "")
        return f"{ip_raw} · Aktif" if ip_raw else "Belum ada IP tertaut"

    @rx.var(cache=True)
    def detail_has_monitors(self) -> bool:
        return len(self.detail_monitors) > 0

    @rx.var(cache=True)
    def detail_has_maintenances(self) -> bool:
        return len(self.detail_maintenances) > 0

    @rx.var(cache=True)
    def detail_maintenances_summary(self) -> str:
        return f"{len(self.detail_maintenances)} jadwal terdaftar"

    @rx.var(cache=True)
    def detail_is_pc_or_server(self) -> bool:
        return str(self.detail_asset.get("kategori", "")).lower() in ("pc", "laptop", "server")

    @rx.var(cache=True)
    def detail_qr_url(self) -> str:
        code = str(self.detail_asset.get("id_aset") or self.detail_asset_id or "PC-003")
        return (
            "https://api.qrserver.com/v1/create-qr-code/?size=180x180"
            f"&data=https://itam.xmltronik.id/assets/{code}"
        )

    @rx.event
    def open_asset_detail_page(self, row_id: str) -> Any:
        """Buka halaman penuh /assets/[id] saat baris tabel diklik (Artboard 11)."""
        target = (row_id or "").strip()
        if not target:
            return None
        return rx.redirect(f"/assets/{target}")

    @rx.event
    async def load_asset_detail_page(self) -> None:
        """Muat data lengkap aset beserta relasinya saat halaman /assets/[id] dibuka."""
        params = get_current_params(self.router)
        raw_path = get_current_raw_path(self.router)
        asset_id = str(params.get("id") or "").strip()
        if not asset_id and "/assets/" in raw_path:
            tail = raw_path.split("/assets/", 1)[1].split("?")[0].strip("/")
            if tail and not tail.startswith("c/"):
                asset_id = tail

        if not asset_id:
            return

        self.detail_asset_id = asset_id.upper()
        tab_param = str(params.get("tab") or "").strip().lower()
        if tab_param in (
            "ringkasan",
            "spesifikasi",
            "komponen",
            "relasi",
            "pembelian",
            "maintenance",
            "riwayat",
        ):
            self.detail_tab = tab_param
        else:
            self.detail_tab = "ringkasan"

        res = await api_client.get_asset_full_detail(self.detail_asset_id)
        if not res:
            return
        self.detail_asset = res.get("asset") or {}
        rels = res.get("relations") or {}
        self.detail_monitors = list(rels.get("monitors") or [])
        self.detail_power_links = list(rels.get("power_links") or [])
        self.detail_ips = list(rels.get("ips") or [])
        self.detail_credentials = list(rels.get("credentials") or [])
        self.detail_credentials_summary = str(
            rels.get("credentials_summary") or "Belum ada kredensial tertaut"
        )
        purch = rels.get("purchase")
        self.detail_has_purchase = purch is not None
        self.detail_purchase = purch or {}
        self.detail_maintenances = list(rels.get("maintenances") or [])
        self.detail_movements = list(res.get("movements") or [])
        comp_data = res.get("components") or {}
        self.comp_is_tracked = bool(comp_data.get("is_tracked", False))
        self.comp_ram_summary_chip = str(
            comp_data.get("ram_summary_chip") or "RAM total 16 GB · 2 modul"
        )
        self.comp_storage_summary_chip = str(
            comp_data.get("storage_summary_chip") or "Storage total 512 GB · 1 disk"
        )
        self.comp_installed_list = list(comp_data.get("installed") or [])
        self.comp_spare_list = list(comp_data.get("spares") or [])
        if comp_data.get("pc_targets"):
            self.comp_pc_targets = list(comp_data["pc_targets"])
        if "depreciation" in res and isinstance(res["depreciation"], dict):
            self.detail_depreciation = res["depreciation"]
        self.active_asset_id = self.detail_asset_id

    @rx.event
    def set_detail_tab(self, tab_key: str) -> None:
        self.detail_tab = tab_key

    @rx.event
    def open_edit_from_detail(self) -> None:
        if self.detail_asset:
            self._populate_form_from_item(self.detail_asset, mode="edit")

    # --- Handlers Modal Serahkan / Pindahkan ---
    @rx.event
    def open_handover_modal(self) -> None:
        self.handover_jenis = "serah_terima"
        user_cur = str(self.detail_asset.get("digunakan_oleh") or "")
        self.handover_pengguna = "" if user_cur == "—" else user_cur
        self.handover_lokasi = str(
            self.detail_asset.get("lokasi") or "Head Office (Office Blok 14)"
        )
        self.handover_status = str(self.detail_asset.get("status") or "Digunakan")
        self.handover_alasan = "Serah terima operasional"
        self.handover_tanggal = "2026-11-09"
        self.handover_catatan = ""
        self.handover_modal_open = True

    @rx.event
    def close_handover_modal(self) -> None:
        self.handover_modal_open = False

    @rx.event
    def set_handover_jenis(self, val: str) -> None:
        self.handover_jenis = val

    @rx.event
    def set_handover_pengguna(self, val: str) -> None:
        self.handover_pengguna = val

    @rx.event
    def set_handover_lokasi(self, val: str) -> None:
        self.handover_lokasi = val

    @rx.event
    def set_handover_status(self, val: str) -> None:
        self.handover_status = val

    @rx.event
    def set_handover_alasan(self, val: str) -> None:
        self.handover_alasan = val

    @rx.event
    def set_handover_tanggal(self, val: str) -> None:
        self.handover_tanggal = val

    @rx.event
    def set_handover_catatan(self, val: str) -> None:
        self.handover_catatan = val

    @rx.event
    async def submit_handover(self) -> None:
        if not self.detail_asset_id:
            return
        await api_client.handover_asset(
            self.detail_asset_id,
            {
                "jenis": self.handover_jenis,
                "pengguna_baru": self.handover_pengguna,
                "lokasi_baru": self.handover_lokasi,
                "status_baru": self.handover_status,
                "alasan": self.handover_alasan,
                "tanggal": self.handover_tanggal,
                "catatan": self.handover_catatan,
            },
        )
        self.handover_modal_open = False
        await self.load_asset_detail_page()

    # --- Handlers Modal Label QR & Tautan Relasi ---
    @rx.event
    def open_qr_modal(self) -> None:
        self.qr_modal_open = True

    @rx.event
    def close_qr_modal(self) -> None:
        self.qr_modal_open = False

    @rx.event
    def open_link_modal(self) -> None:
        self.link_target_id = ""
        self.link_modal_open = True

    @rx.event
    def close_link_modal(self) -> None:
        self.link_modal_open = False

    @rx.event
    def set_link_target_id(self, val: str) -> None:
        self.link_target_id = val

    @rx.event
    async def submit_asset_link(self) -> None:
        if not self.detail_asset_id or not self.link_target_id.strip():
            return
        await api_client.link_asset_relation(
            self.detail_asset_id,
            {"action": "link", "target_asset_id": self.link_target_id.strip()},
        )
        self.link_modal_open = False
        await self.load_asset_detail_page()

    @rx.var(cache=True)
    def comp_slot_options(self) -> list[str]:
        if self.comp_modal_is_disk:
            return ["M.2", "M.2_2", "SATA 1", "SATA 2", "SATA 3", "SATA 4"]
        return ["DIMM 1", "DIMM 2", "DIMM 3", "DIMM 4"]

    @rx.var(cache=True)
    def comp_alasan_options(self) -> list[str]:
        return [
            "Upgrade RAM PC tujuan",
            "Upgrade Storage PC tujuan",
            "Backup / Cadangan Gudang",
            "Komponen Rusak / Bermasalah",
            "Lainnya",
        ]

    async def _refresh_comp_impact(self) -> None:
        if not self.comp_modal_id:
            return
        tgt = (
            f"{self.detail_asset_id}"
            if self.comp_modal_action == "pasang"
            else self.comp_modal_target_pc
        )
        prev = await api_client.preview_component_impact(
            self.comp_modal_id,
            action=self.comp_modal_action,
            target_pc_id=tgt,
        )
        self.comp_modal_impacts = list(prev.get("impacts") or [])
        self.comp_modal_warning = str(prev.get("warning") or "")

    @rx.event
    async def open_move_component_modal(self, comp_id: str, action: str) -> None:
        all_comps = [*self.comp_installed_list, *self.comp_spare_list]
        target = next((c for c in all_comps if c.get("id_aset") == comp_id), None)
        if not target:
            return
        self.comp_modal_id = comp_id
        kat_str = str(target.get("komponen") or "RAM")
        spec_str = str(target.get("spesifikasi") or "")
        parent_str = str(target.get("parent_asset_id") or "")
        loc_info = f"terpasang di {parent_str}" if parent_str else "Cadangan — Gudang"
        self.comp_modal_subtitle = f"{comp_id} · {kat_str} {spec_str} · {loc_info}"
        self.comp_modal_is_disk = kat_str.upper() in ("SSD", "HDD", "SSD/HDD")
        self.comp_modal_action = action
        self.comp_modal_target_pc = (
            self.comp_pc_targets[0] if self.comp_pc_targets else "PC-016 — PC CS H2H"
        )
        default_slot = "M.2" if self.comp_modal_is_disk else "DIMM 2"
        self.comp_modal_slot = str(target.get("slot") or default_slot)
        self.comp_modal_alasan = (
            "Upgrade Storage PC tujuan" if self.comp_modal_is_disk else "Upgrade RAM PC tujuan"
        )
        self.comp_modal_tanggal = "2026-11-09"
        self.comp_modal_catatan = ""
        self.comp_modal_confirm_wipe = False
        self.comp_modal_error = ""
        self.comp_modal_open = True
        await self._refresh_comp_impact()

    @rx.event
    async def open_install_spare_modal(self, comp_id: str) -> None:
        await self.open_move_component_modal(comp_id, "pasang")
        nama = self.detail_asset.get("nama_aset", "")
        self.comp_modal_target_pc = f"{self.detail_asset_id} — {nama}"
        await self._refresh_comp_impact()

    @rx.event
    def close_comp_modal(self) -> None:
        self.comp_modal_open = False
        self.comp_modal_error = ""

    @rx.event
    async def set_comp_modal_action(self, act: str) -> None:
        self.comp_modal_action = act
        self.comp_modal_error = ""
        await self._refresh_comp_impact()

    @rx.event
    async def set_comp_modal_target_pc(self, val: str) -> None:
        self.comp_modal_target_pc = val
        await self._refresh_comp_impact()

    @rx.event
    def set_comp_modal_slot(self, val: str) -> None:
        self.comp_modal_slot = val

    @rx.event
    def set_comp_modal_alasan(self, val: str) -> None:
        self.comp_modal_alasan = val

    @rx.event
    def set_comp_modal_tanggal(self, val: str) -> None:
        self.comp_modal_tanggal = val

    @rx.event
    def set_comp_modal_catatan(self, val: str) -> None:
        self.comp_modal_catatan = val

    @rx.event
    def toggle_comp_modal_wipe(self, _checked: Any = None) -> None:
        self.comp_modal_confirm_wipe = not self.comp_modal_confirm_wipe

    @rx.event
    async def submit_component_mutation(self) -> None:
        self.comp_modal_error = ""
        tgt_pc = (
            self.detail_asset_id
            if self.comp_modal_action == "pasang"
            else self.comp_modal_target_pc
        )
        try:
            await api_client.mutate_component(
                {
                    "component_id": self.comp_modal_id,
                    "action": self.comp_modal_action,
                    "target_pc_id": tgt_pc,
                    "slot": self.comp_modal_slot,
                    "alasan": self.comp_modal_alasan,
                    "tanggal": self.comp_modal_tanggal,
                    "catatan": self.comp_modal_catatan,
                    "lokasi": self.comp_modal_lokasi_cadangan,
                    "confirm_wipe": self.comp_modal_confirm_wipe,
                }
            )
            self.comp_modal_open = False
            await self.load_asset_detail_page()
        except Exception as exc:
            self.comp_modal_error = str(exc)

    @rx.event
    async def execute_component_wizard(self) -> None:
        if not self.detail_asset_id:
            return
        await api_client.run_component_wizard(self.detail_asset_id)
        await self.load_asset_detail_page()

    # --- HANDLERS FASE 4: STOCK OPNAME, IMPORT, EXPORT, & MERGE ---

    @rx.event
    async def open_opname_modal(self) -> None:
        self.opname_qr_input = ""
        self.opname_status_choice = "Ditemukan"
        self.opname_catatan = ""
        self.opname_feedback = ""
        self.opname_error = ""
        self.opname_modal_open = True
        res = await api_client.get_stock_opname(lokasi=self.lokasi_filter)
        self.opname_summary = res.get("summary") or self.opname_summary
        self.opname_items = list(res.get("items") or [])[:15]

    @rx.event
    def close_opname_modal(self) -> None:
        self.opname_modal_open = False

    @rx.event
    def set_opname_qr_input(self, val: str) -> None:
        self.opname_qr_input = val

    @rx.event
    def set_opname_status_choice(self, val: str) -> None:
        self.opname_status_choice = val

    @rx.event
    def set_opname_catatan(self, val: str) -> None:
        self.opname_catatan = val

    @rx.event
    async def submit_opname_scan(self) -> None:
        self.opname_error = ""
        self.opname_feedback = ""
        if not self.opname_qr_input.strip():
            self.opname_error = "Masukkan kode Aset ID atau hasil pindai URL QR."
            return
        try:
            scan_res = await api_client.scan_stock_opname_qr(
                self.opname_qr_input,
                status=self.opname_status_choice,
                catatan=self.opname_catatan,
            )
            code = scan_res.get("id_aset", self.opname_qr_input.upper())
            self.opname_feedback = (
                f"Berhasil mencatat {code} sebagai '{self.opname_status_choice}'."
            )
            self.opname_qr_input = ""
            rep = await api_client.get_stock_opname(lokasi=self.lokasi_filter)
            self.opname_summary = rep.get("summary") or self.opname_summary
            self.opname_items = list(rep.get("items") or [])[:15]
        except Exception as exc:
            self.opname_error = str(exc)

    @rx.event
    def open_import_modal(self) -> None:
        self.import_preview_done = False
        self.import_valid_rows = []
        self.import_errors = []
        self.import_modal_open = True

    @rx.event
    def close_import_modal(self) -> None:
        self.import_modal_open = False

    @rx.event
    def set_import_csv_text(self, val: str) -> None:
        self.import_csv_text = val
        self.import_preview_done = False

    @rx.event
    async def run_import_preview(self) -> None:
        res = await api_client.preview_assets_import(self.import_csv_text)
        self.import_valid_rows = list(res.get("valid_rows") or [])
        self.import_errors = list(res.get("errors") or [])
        self.import_preview_done = True

    @rx.event
    async def execute_import_commit(self) -> None:
        if not self.import_valid_rows:
            return
        await api_client.commit_assets_import(self.import_valid_rows)
        self.import_modal_open = False
        await self.fetch_assets()

    @rx.event
    def open_merge_modal(self) -> None:
        self.merge_source_id = ""
        self.merge_target_id = self.detail_asset_id or ""
        self.merge_error = ""
        self.merge_modal_open = True

    @rx.event
    def close_merge_modal(self) -> None:
        self.merge_modal_open = False

    @rx.event
    def set_merge_source_id(self, val: str) -> None:
        self.merge_source_id = val

    @rx.event
    def set_merge_target_id(self, val: str) -> None:
        self.merge_target_id = val

    @rx.event
    async def submit_merge_assets(self) -> None:
        self.merge_error = ""
        try:
            await api_client.merge_assets(self.merge_source_id, self.merge_target_id)
            self.merge_modal_open = False
            await self.fetch_assets()
        except Exception as exc:
            self.merge_error = str(exc)

    @rx.event
    async def export_active_filtered_csv(self) -> Any:
        """Unduh CSV seluruh baris sesuai filter aktif dengan kolom khusus kategori."""
        csv_bytes, filename = await api_client.export_assets_csv(
            filters=self._build_active_filters(),
        )
        return rx.download(
            data=csv_bytes,
            filename=filename,
        )

    @rx.event
    def set_ups_inline_watt_input(self, val: str) -> None:
        self.ups_inline_watt_input = val

    @rx.event
    async def save_ups_capacity_inline(self, asset_id: str, raw_watt: str) -> Any:
        """Simpan kapasitas_watt UPS dari inline edit tabel atau tab Spesifikasi + validasi VA."""
        target_id = (asset_id or self.detail_asset_id).strip().upper()
        cleaned = (raw_watt or "").strip()
        if not cleaned:
            watt_val = 0
        else:
            try:
                watt_val = int(float(cleaned))
            except ValueError:
                return rx.toast.error("Kapasitas Watt harus berupa angka bulat.")
            if watt_val <= 0:
                return rx.toast.error("Kapasitas Watt harus lebih besar dari 0.")

        # Cek kewajaran terhadap VA
        target_item = next(
            (x for x in self.items if str(x.get("id_aset", "")).upper() == target_id),
            (
                self.detail_asset
                if str(self.detail_asset.get("id_aset", "")).upper() == target_id
                else {}
            ),
        )
        attrs = (target_item or {}).get("attributes") or target_item or {}
        try:
            va_val = int(float(str(attrs.get("kapasitas_va") or 650)))
        except ValueError:
            va_val = 650

        await api_client.update_ups_capacity_watt(target_id, watt_val)
        await self.fetch_assets()
        if self.detail_asset_id == target_id:
            await self.load_asset_detail_page()

        if watt_val > va_val:
            return rx.toast.warning(
                f"Tersimpan ({watt_val} W), namun melebihi kapasitas {va_val} VA. "
                "Periksa kembali datasheet UPS."
            )
        return rx.toast.success(
            f"Kapasitas {target_id} diperbarui ke {watt_val} W (Datasheet) & tercatat di Audit Log."
        )


__all__ = ["AssetState"]
