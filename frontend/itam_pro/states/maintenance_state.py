"""State Manajemen Jadwal Maintenance ITAM Pro (Artboard 13 & 14).

Dioptimalkan untuk alur Rencana, Jadwal, Riwayat, Kalender, dan Impor CSV AC.
"""

import asyncio
import csv
import io
import re
from datetime import date
from typing import Any

import reflex as rx

from itam_pro.config import USE_MOCK
from itam_pro.services.api_client import api_client
from itam_pro.services.mock.maintenance_mock import (
    MAINTENANCE_TEMPLATES,
    action_tandai_selesai,
    create_mock_maintenance_plan,
    format_date_short_id,
    get_mock_maintenance_assets_catalog,
    match_mock_maintenance_category,
    normalize_mock_maintenance_category,
)
from itam_pro.services.mock.master_data import MASTER_LOKASI
from itam_pro.services.mock.seed import normalize_mock_location
from itam_pro.services.recurrence import add_interval_clamped, parse_date_flexible
from itam_pro.services.router_utils import get_current_params
from itam_pro.services.validators import format_tanggal

VALID_TABS = ("daftar", "kalender", "riwayat", "rencana")

_DEFAULT_ASSET_COUNTS: dict[str, int] = {
    "PC & Server": 0,
    "UPS": 0,
    "AC": 0,
    "Genset": 0,
    "Jaringan": 0,
    "CCTV": 0,
    "Kendaraan": 0,
    "Fasilitas": 0,
}

_CYCLE_TO_INTERVAL: dict[str, tuple[int, str]] = {
    "harian": (1, "hari"),
    "mingguan": (1, "minggu"),
    "bulanan": (1, "bulan"),
    "triwulan": (3, "bulan"),
    "semester": (6, "bulan"),
    "tahunan": (1, "tahun"),
}


def _parse_interval_from_plan(plan: dict[str, Any]) -> tuple[int, str]:
    """Ekstrak (interval_nilai, interval_satuan) dari field plan mock maupun API."""
    if plan.get("interval_nilai") and plan.get("interval_satuan"):
        try:
            return max(1, int(plan["interval_nilai"])), str(plan["interval_satuan"]).strip().lower()
        except (TypeError, ValueError):
            pass
    raw_freq = str(plan.get("frekuensi") or plan.get("siklus") or "").strip().lower()
    if raw_freq in _CYCLE_TO_INTERVAL:
        return _CYCLE_TO_INTERVAL[raw_freq]
    m = re.search(r"(\d+)\s*(hari|minggu|bulan|tahun)", raw_freq)
    if m:
        return max(1, int(m.group(1))), m.group(2)
    return 3, "bulan"


def _normalize_loc_key(raw: str) -> str:
    cleaned = normalize_mock_location(raw)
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
    return alias_map.get(cleaned.lower(), cleaned)


def _build_catalog_from_asset_list(assets: list[dict[str, Any]]) -> dict[str, Any]:
    """Bangun katalog aset Maintenance dari daftar aset mentah (fallback mode API)."""
    counts = dict(_DEFAULT_ASSET_COUNTS)
    locs: list[str] = list(MASTER_LOKASI)
    rooms_by_loc: dict[str, list[str]] = {loc: [] for loc in MASTER_LOKASI}
    items: list[dict[str, Any]] = []

    for a in assets:
        aid = str(a.get("id_aset") or "").strip()
        if not aid:
            continue
        nama = str(a.get("nama_aset") or "").strip()
        kat = str(a.get("kategori") or "").strip()
        attrs = a.get("attributes") or {}
        loc = normalize_mock_location(a.get("lokasi"))
        if loc and loc not in locs:
            locs.append(loc)
        if loc and loc not in rooms_by_loc:
            rooms_by_loc[loc] = []
        rng_raw = str(
            a.get("ruangan") or attrs.get("ruangan") or a.get("detail_lokasi") or ""
        ).strip()
        rng = "" if rng_raw in ("-", "—") else rng_raw
        if loc and rng and rng not in rooms_by_loc[loc]:
            rooms_by_loc[loc].append(rng)
        m_cat = normalize_mock_maintenance_category(kat, nama)
        counts[m_cat] = counts.get(m_cat, 0) + 1
        items.append(
            {
                "id_aset": aid,
                "nama_aset": nama,
                "kategori": kat,
                "maintenance_category": m_cat,
                "lokasi": loc,
                "ruangan": rng,
                "merk": str(a.get("merk") or attrs.get("merk") or "").strip(),
                "plat_nomor": str(a.get("plat_nomor") or attrs.get("plat_nomor") or "").strip(),
                "status": str(a.get("status") or "").strip(),
            }
        )

    for loc_key in rooms_by_loc:
        rooms_by_loc[loc_key].sort(key=str.lower)

    return {
        "items": items,
        "asset_counts": counts,
        "ac_count": counts.get("AC", 0),
        "kendaraan_count": counts.get("Kendaraan", 0),
        "locations": locs,
        "rooms_by_location": rooms_by_loc,
    }


def _normalize_plan_item(raw: dict[str, Any]) -> dict[str, Any]:
    """Pastikan field tampilan tabel & chip selalu lengkap baik dari Backend maupun Mock."""
    row = dict(raw)
    aid = str(row.get("objek_asset_id") or row.get("id_aset") or "").strip().upper()
    kat_raw = str(row.get("kategori_chip") or row.get("kategori") or "").strip()
    teks = str(
        row.get("objek_display") or row.get("objek_teks") or row.get("nama_aset") or ""
    ).upper()

    if kat_raw in ("PC", "Server", "Laptop", "PC & Server") or aid.startswith(
        ("PC-", "SRV-", "LPT-")
    ):
        kat_chip = "PC & Server"
    elif kat_raw == "UPS" or aid.startswith("UPS-") or "UPS" in teks:
        kat_chip = "UPS"
    elif kat_raw == "AC" or teks.startswith("AC"):
        kat_chip = "AC"
    elif kat_raw == "Genset" or aid.startswith("GNS-") or "GENSET" in teks:
        kat_chip = "Genset"
    elif kat_raw in ("Jaringan", "Router", "Router/Switch") or aid.startswith(("RTR-", "NET-")):
        kat_chip = "Jaringan"
    elif kat_raw in ("Kendaraan", "Mobil", "Motor") or aid.startswith("KND-"):
        kat_chip = "Kendaraan"
    else:
        kat_chip = (
            kat_raw
            if kat_raw in ("PC & Server", "UPS", "AC", "Genset", "Jaringan", "Kendaraan")
            else "Fasilitas"
        )

    row["id"] = str(row.get("id") or row.get("kode_maintenance") or "")
    if not row.get("kode_maintenance"):
        row["kode_maintenance"] = row["id"]
    if aid and not row.get("objek_asset_id"):
        row["objek_asset_id"] = aid
    row["kategori_chip"] = kat_chip
    row["objek_tipe"] = row.get("objek_tipe") or (
        "kelompok" if int(row.get("jumlah_unit") or 1) > 1 else "aset"
    )
    if not row.get("unit_list"):
        row["unit_list"] = [aid] if aid else []
    int_val, int_sat = _parse_interval_from_plan(row)
    row["interval_nilai"] = int_val
    row["interval_satuan"] = int_sat

    if not row.get("sub_label"):
        if row["objek_tipe"] == "kelompok":
            row["sub_label"] = f"{row.get('jumlah_unit', 1)} unit"
        else:
            row["sub_label"] = str(row.get("deskripsi") or row.get("catatan") or "")

    if not str(row.get("objek_display") or "").strip():
        teks_raw = str(row.get("objek_teks") or row.get("nama_aset") or "").strip()
        if aid and teks_raw and aid not in teks_raw.upper():
            row["objek_display"] = f"{aid} · {teks_raw}"
        else:
            row["objek_display"] = teks_raw or aid or "—"

    jadwal_iso = str(row.get("jadwal_berikutnya") or row.get("tanggal_jadwal") or "").strip()
    row["jadwal_berikutnya"] = jadwal_iso
    row["jadwal_display"] = format_tanggal(jadwal_iso)

    # Hitung status & selisih hari secara dinamis
    d_due = parse_date_flexible(jadwal_iso)
    if d_due is not None:
        diff = (d_due - date.today()).days
        if diff < 0:
            row["status"] = "Terlambat"
            row["status_label"] = f"Terlambat {abs(diff)} hari"
        elif diff == 0:
            row["status"] = "Segera"
            row["status_label"] = "Hari ini"
        elif diff <= 7:
            row["status"] = "Segera"
            row["status_label"] = f"{diff} hari lagi"
        else:
            row["status"] = "Terjadwal"
            row["status_label"] = f"{diff} hari lagi"
    else:
        row["status"] = str(row.get("status_efektif") or row.get("status") or "Terjadwal")
        row["status_label"] = str(row.get("status_label") or "—")

    if not row.get("terakhir_hasil_display"):
        th = str(row.get("terakhir_hasil") or row.get("tindakan") or "").strip()
        td = str(row.get("terakhir_dilakukan") or "").strip()
        if td and th and th not in ("-", "—"):
            row["terakhir_hasil_display"] = f"{format_tanggal(td)} · {th}"
        elif th and th not in ("-", "—"):
            row["terakhir_hasil_display"] = th
        elif td:
            row["terakhir_hasil_display"] = format_tanggal(td)
        else:
            row["terakhir_hasil_display"] = "—"

    pic_val = str(row.get("pic") or row.get("teknisi") or "Ridho").strip()
    row["pic"] = pic_val
    vendor_val = str(row.get("vendor_servis") or "").strip()
    if not row.get("pelaksana_tipe"):
        row["pelaksana_tipe"] = (
            "Vendor"
            if (vendor_val and vendor_val != "-")
            or "teknisi" in pic_val.lower()
            or "vendor" in pic_val.lower()
            else "Internal"
        )

    return row


class MaintenanceState(rx.State):
    """Controller State untuk Modul Jadwal Maintenance (Artboard 13 & 14)."""

    active_tab: str = "daftar"
    active_kpi_card: str = "all"  # "all" | "terlambat" | "segera" | "tindak_lanjut"
    active_category_chip: str = "Semua"
    plans: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []
    _skip_next_load_fetch: bool = False

    summary: dict[str, int] = {
        "terlambat": 0,
        "segera": 0,
        "aktif": 0,
        "tindak_lanjut": 0,
    }
    chip_counts: dict[str, int] = {
        "Semua": 0,
        "PC & Server": 0,
        "UPS": 0,
        "AC": 0,
        "Genset": 0,
        "Jaringan": 0,
        "Fasilitas": 0,
        "Kendaraan": 0,
    }

    # Katalog aset nyata yang diambil langsung dari menu Aset (tanpa data AC/Kendaraan terpisah)
    _catalog_assets: list[dict[str, Any]] = []
    catalog_asset_counts: dict[str, int] = dict(_DEFAULT_ASSET_COUNTS)
    catalog_locations: list[str] = list(MASTER_LOKASI)
    _catalog_rooms_by_location: dict[str, list[str]] = {}

    # Filter Bar
    search_query: str = ""
    status_filter: str = ""
    jenis_filter: str = ""
    pelaksana_filter: str = ""
    pic_filter: str = ""
    history_search_query: str = ""
    history_vendor_filter: str = "Semua pelaksana"

    # --- Modal 1: Buat Rencana Maintenance (Artboard 14 Kiri) ---
    is_massal_open: bool = False
    plan_error: str = ""
    plan_template: str = "AC"
    plan_objek_tipe: str = "Kelompok aset"  # "Satu aset" | "Kelompok aset" | "Lokasi"
    plan_asset_id: str = ""
    massal_kategori: str = "AC"
    plan_lokasi: str = "Semua lokasi"
    plan_ruangan: str = "Semua ruangan"
    plan_detected_units: int = 0
    massal_kegiatan: str = "Cuci AC (cleaning)"
    massal_jenis: str = "Preventif"
    plan_interval_nilai: str = "3"
    plan_interval_satuan: str = "bulan"
    massal_frekuensi: str = "3 bulan"
    massal_tgl_mulai: str = ""
    plan_use_meter: bool = False
    plan_meter_interval: str = "250"
    plan_pelaksana_tipe: str = "Vendor"
    massal_pic: str = "Teknisi AC"
    plan_reminders: list[str] = ["H-7", "H-1"]

    # --- Modal 2: Tandai Selesai (Artboard 14 Kanan) ---
    is_selesai_open: bool = False
    selesai_error: str = ""
    selesai_plan_id: str = ""
    selesai_plan_title: str = ""
    selesai_is_group: bool = False
    selesai_all_units: list[str] = []
    selesai_checked_units: list[str] = []
    selesai_tgl: str = ""
    selesai_pelaksana_tipe: str = "Vendor"
    selesai_pic: str = "Teknisi AC"
    selesai_biaya: str = ""
    selesai_checklist_options: list[str] = [
        "Cuci indoor",
        "Cuci outdoor",
        "Cek freon / tekanan",
        "Cek saluran pembuangan",
    ]
    selesai_checked_items: list[str] = [
        "Cuci indoor",
        "Cuci outdoor",
        "Cek freon / tekanan",
    ]
    selesai_hasil: str = "Normal"
    selesai_catatan: str = ""
    selesai_ada_temuan: bool = False
    selesai_interval_nilai: int = 3
    selesai_interval_satuan: str = "bulan"

    # --- Modal 3: Import CSV AC dari Google Sheet ---
    is_import_ac_open: bool = False
    import_ac_csv_text: str = (
        "Lokasi,Jenis Ruangan,Jumlah AC,Tanggal Cuci Terakhir,Interval (bulan)\n"
        "Kantor Blok 12,Ruang Kerja,3,07/08/2026,3\n"
        "Kantor Blok 13,Ruang Kerja,4,28/08/2026,3\n"
        "Kantor Blok 14,Ruang Server,2,28/09/2026,2"
    )
    import_ac_preview_rows: list[dict[str, Any]] = []
    import_ac_errors: list[dict[str, Any]] = []

    # --- Modal 4: Detail, Ubah & Hapus Rencana Maintenance ---
    is_detail_open: bool = False
    selected_plan: dict[str, Any] = {}
    is_edit_open: bool = False
    edit_plan_id: str = ""
    edit_kegiatan: str = ""
    edit_jenis: str = "Preventif"
    edit_pic: str = ""
    edit_jadwal: str = ""
    edit_siklus: str = "Bulanan"
    edit_error: str = ""
    is_delete_open: bool = False
    delete_plan_id: str = ""
    delete_plan_label: str = ""
    delete_error: str = ""

    # --- COMPUTED VARS ---

    @rx.var(cache=True)
    def overdue_percent(self) -> int:
        """Persentase jadwal terlambat terhadap total jadwal aktif untuk donut hero."""
        aktif = self.summary.get("aktif", 0) or 0
        terlambat = self.summary.get("terlambat", 0) or 0
        if aktif <= 0:
            return 0
        return min(100, round((terlambat / aktif) * 100))

    @rx.var(cache=True)
    def jenis_options(self) -> list[str]:
        base = ["Preventif", "Inspeksi", "Korektif"]
        extras = sorted(
            {
                str(p.get("jenis") or "").strip()
                for p in self.plans
                if str(p.get("jenis") or "").strip()
            }
        )
        merged = list(base)
        for item in extras:
            if item not in merged:
                merged.append(item)
        return merged

    @rx.var(cache=True)
    def pic_options(self) -> list[str]:
        base = ["Ridho", "Surya", "Teknisi AC"]
        extras = sorted(
            {str(p.get("pic") or "").strip() for p in self.plans if str(p.get("pic") or "").strip()}
        )
        merged = list(base)
        for item in extras:
            if item not in merged:
                merged.append(item)
        return merged

    @rx.var(cache=True)
    def filtered_plans(self) -> list[dict[str, Any]]:
        rows = list(self.plans)
        if self.active_kpi_card == "terlambat":
            rows = [r for r in rows if r.get("status") == "Terlambat"]
        elif self.active_kpi_card == "segera":
            rows = [r for r in rows if r.get("status") == "Segera"]
        elif self.active_kpi_card == "tindak_lanjut":
            rows = [r for r in rows if r.get("terakhir_hasil") == "Perlu tindak lanjut"]

        if self.active_category_chip and self.active_category_chip != "Semua":
            rows = [r for r in rows if r.get("kategori_chip") == self.active_category_chip]

        if self.status_filter and self.status_filter != "Semua status":
            rows = [r for r in rows if r.get("status") == self.status_filter]

        if self.jenis_filter and self.jenis_filter != "Semua jenis":
            rows = [r for r in rows if r.get("jenis") == self.jenis_filter]

        if self.pelaksana_filter and self.pelaksana_filter != "Semua pelaksana":
            rows = [r for r in rows if r.get("pelaksana_tipe") == self.pelaksana_filter]

        if self.pic_filter and self.pic_filter != "Semua PIC":
            rows = [r for r in rows if r.get("pic") == self.pic_filter]

        return rows

    @rx.var(cache=True)
    def has_filtered_plans(self) -> bool:
        return len(self.filtered_plans) > 0

    @rx.var(cache=True)
    def overdue_plans(self) -> list[dict[str, Any]]:
        return [r for r in self.filtered_plans if r.get("status") == "Terlambat"]

    @rx.var(cache=True)
    def upcoming_plans(self) -> list[dict[str, Any]]:
        return [r for r in self.filtered_plans if r.get("status") != "Terlambat"]

    @rx.var(cache=True)
    def overdue_count_filtered(self) -> int:
        return len(self.overdue_plans)

    @rx.var(cache=True)
    def upcoming_count_filtered(self) -> int:
        return len(self.upcoming_plans)

    @rx.var(cache=True)
    def total_filtered_label(self) -> str:
        return f"{len(self.filtered_plans)} jadwal"

    @rx.var(cache=True)
    def ac_unit_count(self) -> int:
        """Jumlah unit AC nyata di Maintenance — selalu sama dengan menu AC."""
        return self.catalog_asset_counts.get("AC", 0)

    @rx.var(cache=True)
    def kendaraan_unit_count(self) -> int:
        """Jumlah unit Kendaraan nyata di Maintenance — selalu sama dengan menu Kendaraan."""
        return self.catalog_asset_counts.get("Kendaraan", 0)

    @rx.var(cache=True)
    def location_options_for_plan(self) -> list[str]:
        locs = list(self.catalog_locations) or list(MASTER_LOKASI)
        return ["Semua lokasi", *locs]

    @rx.var(cache=True)
    def room_options_for_plan(self) -> list[str]:
        if not self.plan_lokasi or self.plan_lokasi == "Semua lokasi":
            all_rooms = sorted(
                {
                    r
                    for r_list in (self._catalog_rooms_by_location or {}).values()
                    for r in r_list
                    if r
                },
                key=str.lower,
            )
            return ["Semua ruangan", *all_rooms]
        rooms = list((self._catalog_rooms_by_location or {}).get(self.plan_lokasi, []))
        return ["Semua ruangan", *rooms]

    @rx.var(cache=True)
    def asset_options_for_plan(self) -> list[str]:
        """Daftar pilihan aset nyata dari menu Aset sesuai kategori rencana."""
        matched: list[str] = []
        for it in self._catalog_assets:
            if match_mock_maintenance_category(
                str(it.get("kategori") or ""),
                self.massal_kategori,
                str(it.get("nama_aset") or ""),
            ):
                aid = str(it.get("id_aset") or "")
                nama = str(it.get("nama_aset") or "")
                matched.append(f"{aid} · {nama}" if nama else aid)
        return matched

    @rx.var(cache=True)
    def preview_next_due_plan_modal(self) -> str:
        try:
            val = max(1, int(self.plan_interval_nilai or "3"))
        except ValueError:
            val = 3
        d_next = add_interval_clamped(
            self.massal_tgl_mulai or date.today().isoformat(),
            val,
            self.plan_interval_satuan,
        )
        return format_date_short_id(d_next.isoformat())

    @rx.var(cache=True)
    def preview_next_due_selesai_modal(self) -> str:
        d_next = add_interval_clamped(
            self.selesai_tgl or date.today().isoformat(),
            self.selesai_interval_nilai,
            self.selesai_interval_satuan,
        )
        return (
            f"{format_date_short_id(d_next.isoformat())} "
            f"({self.selesai_interval_nilai} {self.selesai_interval_satuan} "
            "dari tanggal dikerjakan)"
        )

    @rx.var(cache=True)
    def selesai_units_summary_label(self) -> str:
        return f"{len(self.selesai_checked_units)} dari {len(self.selesai_all_units)} unit"

    @rx.var(cache=True)
    def total_biaya_riwayat_display(self) -> str:
        total = sum(int(entry.get("biaya") or 0) for entry in self.logs)
        return f"Rp {total:,}".replace(",", ".")

    @rx.var(cache=True)
    def import_ac_preview_summary(self) -> str:
        return f"Pratinjau: {len(self.import_ac_preview_rows)} rencana valid siap diimpor"

    # --- LIFECYCLE & FETCH ---

    @rx.event
    async def load_page(self) -> None:
        params = get_current_params(self.router)
        tab = str(params.get("tab", "daftar")).strip().lower()
        if tab not in VALID_TABS:
            tab = "daftar"

        if self._skip_next_load_fetch and tab == self.active_tab:
            self._skip_next_load_fetch = False
            return

        self._skip_next_load_fetch = False
        self.active_tab = tab
        await self._fetch_current_tab()

    def _filter_catalog_assets_for_plan(
        self,
        *,
        kategori: str | None = None,
        lokasi: str | None = None,
        ruangan: str | None = None,
        objek_tipe: str | None = None,
    ) -> list[dict[str, Any]]:
        kat = self.massal_kategori if kategori is None else kategori
        lok = self.plan_lokasi if lokasi is None else lokasi
        rng = self.plan_ruangan if ruangan is None else ruangan
        tipe = self.plan_objek_tipe if objek_tipe is None else objek_tipe

        items = list(self._catalog_assets)
        if tipe != "Lokasi" and kat and kat.strip().lower() not in ("semua", "all"):
            items = [
                it
                for it in items
                if match_mock_maintenance_category(
                    str(it.get("kategori") or ""),
                    kat,
                    str(it.get("nama_aset") or ""),
                )
            ]
        if lok and lok.strip().lower() not in ("semua", "all", "semua lokasi"):
            lok_target = _normalize_loc_key(lok).lower()
            items = [
                it
                for it in items
                if _normalize_loc_key(str(it.get("lokasi") or "")).lower() == lok_target
            ]
        if rng and rng.strip().lower() not in ("semua", "all", "semua ruangan"):
            rng_low = rng.strip().lower()
            items = [it for it in items if str(it.get("ruangan") or "").strip().lower() == rng_low]
        return items

    def _recalculate_detected_units(self) -> None:
        if self.plan_objek_tipe == "Satu aset":
            opts = self._filter_catalog_assets_for_plan(
                lokasi="Semua lokasi",
                ruangan="Semua ruangan",
                objek_tipe="Kelompok aset",
            )
            valid_ids = {str(it.get("id_aset") or "").upper() for it in opts}
            cur_id = (self.plan_asset_id or "").split("·")[0].strip().upper()
            if cur_id not in valid_ids:
                if opts:
                    it0 = opts[0]
                    self.plan_asset_id = f"{it0['id_aset']} · {it0['nama_aset']}"
                else:
                    self.plan_asset_id = ""
            self.plan_detected_units = 1 if self.plan_asset_id else 0
            return

        matched = self._filter_catalog_assets_for_plan()
        self.plan_detected_units = len(matched)

    async def _fetch_assets_catalog_data(self) -> dict[str, Any]:
        if USE_MOCK:
            return get_mock_maintenance_assets_catalog()
        fetcher = getattr(api_client, "get_maintenance_assets_catalog", None)
        if callable(fetcher):
            return await fetcher()
        res_assets = await api_client.get_assets(filters={}, page=1, page_size=500)
        return _build_catalog_from_asset_list(list(res_assets.get("items") or []))

    def _apply_assets_catalog(self, cat: dict[str, Any]) -> None:
        self._catalog_assets = list(cat.get("items") or [])
        self.catalog_asset_counts = {
            **_DEFAULT_ASSET_COUNTS,
            **(cat.get("asset_counts") or {}),
        }
        self.catalog_locations = list(cat.get("locations") or MASTER_LOKASI)
        self._catalog_rooms_by_location = dict(cat.get("rooms_by_location") or {})
        self._recalculate_detected_units()

    async def _refresh_assets_catalog(self) -> None:
        cat = await self._fetch_assets_catalog_data()
        self._apply_assets_catalog(cat)

    async def _fetch_current_tab(self) -> None:
        log_res: dict[str, Any] | None = None
        if self.active_tab == "riwayat":
            cat, res, log_res = await asyncio.gather(
                self._fetch_assets_catalog_data(),
                api_client.get_maintenance_plans({"search": self.search_query}, page_size=50),
                api_client.get_maintenance_logs(
                    {"search": self.history_search_query}, page_size=50
                ),
            )
        else:
            cat, res = await asyncio.gather(
                self._fetch_assets_catalog_data(),
                api_client.get_maintenance_plans({"search": self.search_query}, page_size=50),
            )
        self._apply_assets_catalog(cat)
        raw_items = [it for it in (res.get("items") or []) if not bool(it.get("is_history", False))]
        items = [_normalize_plan_item(it) for it in raw_items]
        self.plans = items

        terlambat_cnt = sum(1 for it in items if it.get("status") == "Terlambat")
        segera_cnt = sum(1 for it in items if it.get("status") == "Segera")
        tindak_cnt = sum(
            1
            for it in items
            if "tindak lanjut" in str(it.get("terakhir_hasil", "")).lower()
            or "tindak lanjut" in str(it.get("hasil", "")).lower()
        )
        self.summary = {
            "terlambat": terlambat_cnt,
            "segera": segera_cnt,
            "aktif": len(items),
            "tindak_lanjut": tindak_cnt,
        }

        c_map: dict[str, int] = {
            "Semua": len(items),
            "PC & Server": 0,
            "UPS": 0,
            "AC": 0,
            "Genset": 0,
            "Jaringan": 0,
            "Fasilitas": 0,
            "Kendaraan": 0,
        }
        for it in items:
            kc = str(it.get("kategori_chip") or "Fasilitas")
            c_map[kc] = c_map.get(kc, 0) + 1
        self.chip_counts = c_map

        if log_res is not None:
            raw_logs = log_res.get("items", [])
            self.logs = [
                {
                    **dict(entry),
                    "tanggal_selesai_display": format_tanggal(entry.get("tanggal_selesai", "")),
                }
                for entry in raw_logs
            ]

    @rx.event
    async def set_tab(self, tab: str) -> rx.event.EventSpec:
        self.active_tab = tab
        await self._fetch_current_tab()
        self._skip_next_load_fetch = True
        return rx.redirect(f"/operations/maintenance?tab={tab}")

    @rx.event
    def select_kpi_card(self, card_key: str) -> Any:
        if card_key == "jadwal_aktif":
            return MaintenanceState.set_tab("kalender")
        self.active_kpi_card = "all" if self.active_kpi_card == card_key else card_key
        return None

    @rx.event
    def select_category_chip(self, chip_name: str) -> None:
        self.active_category_chip = chip_name

    @rx.event
    async def set_search_query(self, query: str) -> None:
        if self.search_query == query:
            return
        self.search_query = query
        await self._fetch_current_tab()

    @rx.event
    def set_status_filter(self, val: str) -> None:
        self.status_filter = "" if val in ("", "Semua status") else val

    @rx.event
    def set_jenis_filter(self, val: str) -> None:
        self.jenis_filter = "" if val in ("", "Semua jenis") else val

    @rx.event
    def set_pelaksana_filter(self, val: str) -> None:
        self.pelaksana_filter = "" if val in ("", "Semua pelaksana") else val

    @rx.event
    def set_pic_filter(self, val: str) -> None:
        self.pic_filter = "" if val in ("", "Semua PIC") else val

    @rx.event
    async def reset_filters(self) -> None:
        self.search_query = ""
        self.active_kpi_card = "all"
        self.active_category_chip = "Semua"
        self.status_filter = ""
        self.jenis_filter = ""
        self.pelaksana_filter = ""
        self.pic_filter = ""
        await self._fetch_current_tab()

    @rx.event
    async def set_history_search(self, query: str) -> None:
        if self.history_search_query == query:
            return
        self.history_search_query = query
        await self._fetch_current_tab()

    # --- HANDLERS MODAL 1: BUAT RENCANA MAINTENANCE (ARTBOARD 14 KIRI) ---

    @rx.event
    async def open_massal(self) -> None:
        self.plan_error = ""
        self.plan_lokasi = "Semua lokasi"
        self.plan_ruangan = "Semua ruangan"
        self.massal_tgl_mulai = ""
        await self._refresh_assets_catalog()
        self.select_plan_template("AC")
        self.is_massal_open = True

    @rx.event
    def close_massal(self) -> None:
        self.plan_error = ""
        self.is_massal_open = False

    @rx.event
    def select_plan_template(self, tpl_name: str) -> None:
        self.plan_error = ""
        self.plan_template = tpl_name
        tpl = MAINTENANCE_TEMPLATES.get(tpl_name, MAINTENANCE_TEMPLATES["AC"])
        self.massal_kategori = str(tpl.get("kategori", "AC"))
        self.massal_kegiatan = str(tpl.get("kegiatan", ""))
        self.massal_jenis = str(tpl.get("jenis", "Preventif"))
        self.plan_interval_nilai = str(tpl.get("interval_nilai", 3))
        self.plan_interval_satuan = str(tpl.get("interval_satuan", "bulan"))
        self.massal_frekuensi = f"{self.plan_interval_nilai} {self.plan_interval_satuan}"
        self.plan_pelaksana_tipe = str(tpl.get("pelaksana_tipe", "Internal"))
        self.massal_pic = str(tpl.get("pelaksana_nama", "Ridho"))
        self.plan_objek_tipe = (
            "Kelompok aset" if tpl.get("objek_tipe") == "kelompok" else "Satu aset"
        )
        self.plan_use_meter = bool(tpl.get("interval_pemakaian"))
        if tpl.get("interval_pemakaian"):
            self.plan_meter_interval = str(tpl["interval_pemakaian"])
        self._recalculate_detected_units()

    @rx.event
    def set_plan_objek_tipe(self, val: str) -> None:
        self.plan_error = ""
        self.plan_objek_tipe = val
        self._recalculate_detected_units()

    @rx.event
    def set_plan_asset_id(self, val: str) -> None:
        self.plan_error = ""
        self.plan_asset_id = val
        self._recalculate_detected_units()

    @rx.event
    def set_massal_kategori(self, val: str) -> None:
        self.plan_error = ""
        self.massal_kategori = val
        self._recalculate_detected_units()

    @rx.event
    def set_plan_lokasi(self, val: str) -> None:
        self.plan_error = ""
        self.plan_lokasi = val
        self.plan_ruangan = "Semua ruangan"
        self._recalculate_detected_units()

    @rx.event
    def set_plan_ruangan(self, val: str) -> None:
        self.plan_error = ""
        self.plan_ruangan = val
        self._recalculate_detected_units()

    @rx.event
    def set_massal_kegiatan(self, val: str) -> None:
        self.massal_kegiatan = val

    @rx.event
    def set_massal_jenis(self, val: str) -> None:
        self.massal_jenis = val

    @rx.event
    def set_plan_interval_nilai(self, val: str) -> None:
        self.plan_interval_nilai = val
        self.massal_frekuensi = f"{val} {self.plan_interval_satuan}"

    @rx.event
    def set_plan_interval_satuan(self, val: str) -> None:
        self.plan_interval_satuan = val
        self.massal_frekuensi = f"{self.plan_interval_nilai} {val}"

    @rx.event
    def set_massal_frekuensi(self, val: str) -> None:
        self.massal_frekuensi = val

    @rx.event
    def set_massal_tgl_mulai(self, val: str) -> None:
        self.massal_tgl_mulai = val

    @rx.event
    def toggle_plan_use_meter(self, _checked: Any = None) -> None:
        self.plan_use_meter = not self.plan_use_meter

    @rx.event
    def set_plan_meter_interval(self, val: str) -> None:
        self.plan_meter_interval = val

    @rx.event
    def set_plan_pelaksana_tipe(self, val: str) -> None:
        self.plan_pelaksana_tipe = val
        self.massal_pic = "Teknisi AC" if val == "Vendor" else "Ridho"

    @rx.event
    def set_massal_pic(self, val: str) -> None:
        self.massal_pic = val

    @rx.event
    def toggle_plan_reminder(self, rem: str) -> None:
        if rem in self.plan_reminders:
            self.plan_reminders = [r for r in self.plan_reminders if r != rem]
        else:
            self.plan_reminders = [*self.plan_reminders, rem]

    @rx.event
    async def submit_massal(self) -> rx.event.EventSpec:
        self.plan_error = ""
        try:
            int_val = max(1, int(self.plan_interval_nilai or "3"))
        except ValueError:
            int_val = 3

        last_done_clean = (self.massal_tgl_mulai or "").strip()
        next_dt = (
            add_interval_clamped(last_done_clean, int_val, self.plan_interval_satuan)
            if last_done_clean
            else date.today()
        )
        next_iso = next_dt.strftime("%Y-%m-%d")
        tpl = MAINTENANCE_TEMPLATES.get(self.plan_template, {})
        checklist = list(tpl.get("checklist") or ["Cek kondisi fisik", "Uji operasional"])

        if self.plan_objek_tipe == "Satu aset":
            clean_aid = (self.plan_asset_id or "").split("·")[0].strip().upper()
            if not clean_aid:
                self.plan_error = (
                    f"Belum ada aset {self.massal_kategori} yang dipilih dari menu Aset."
                )
                return rx.toast.error(self.plan_error)
            target_ids = [clean_aid]
        else:
            matched_assets = self._filter_catalog_assets_for_plan()
            target_ids = [str(it["id_aset"]) for it in matched_assets if it.get("id_aset")]
            if not target_ids:
                self.plan_error = (
                    f"Tidak ada unit {self.massal_kategori} di menu Aset yang cocok dengan "
                    "lokasi/ruangan ini."
                )
                return rx.toast.error(self.plan_error)

        try:
            if USE_MOCK:
                create_mock_maintenance_plan(
                    objek_tipe=self.plan_objek_tipe,
                    kategori=self.massal_kategori,
                    kegiatan=self.massal_kegiatan,
                    jenis=self.massal_jenis,
                    interval_nilai=int_val,
                    interval_satuan=self.plan_interval_satuan,
                    pelaksana_tipe=self.plan_pelaksana_tipe,
                    pic=self.massal_pic,
                    asset_id=target_ids[0] if self.plan_objek_tipe == "Satu aset" else "",
                    lokasi=self.plan_lokasi,
                    ruangan=self.plan_ruangan,
                    terakhir_dilakukan=last_done_clean,
                    jadwal_berikutnya=next_iso,
                    checklist=checklist,
                )
            else:
                if last_done_clean:
                    for aid in target_ids:
                        await api_client.create_maintenance_plan(
                            {
                                "id_aset": aid,
                                "jenis_maintenance": self.massal_jenis,
                                "judul": self.massal_kegiatan,
                                "deskripsi": self.massal_kegiatan,
                                "teknisi": self.massal_pic,
                                "vendor_servis": (
                                    self.massal_pic if self.plan_pelaksana_tipe == "Vendor" else ""
                                ),
                                "tanggal_jadwal": last_done_clean,
                                "tanggal_selesai": last_done_clean,
                                "status": "Selesai",
                                "is_recurring": False,
                                "siklus": "Sekali",
                            }
                        )
                await api_client.create_bulk_maintenance(
                    {
                        "id_assets": target_ids,
                        "jenis_maintenance": self.massal_jenis,
                        "judul": self.massal_kegiatan,
                        "deskripsi": self.massal_kegiatan,
                        "teknisi": self.massal_pic,
                        "tanggal_jadwal": next_iso,
                        "is_recurring": True,
                        "interval_nilai": int_val,
                        "interval_satuan": self.plan_interval_satuan,
                        "siklus": f"{int_val} {self.plan_interval_satuan}",
                    }
                )
        except Exception as exc:
            self.plan_error = str(exc) or "Gagal menyimpan rencana maintenance."
            return rx.toast.error(self.plan_error)

        self.is_massal_open = False
        await self._fetch_current_tab()
        return rx.toast("Rencana maintenance berhasil disimpan & dijadwalkan.")

    # --- HANDLERS MODAL 2: TANDAI SELESAI (ARTBOARD 14 KANAN) ---

    @rx.event
    def open_tandai_selesai(self, plan: dict[str, Any]) -> None:
        self.selesai_error = ""
        self.selesai_plan_id = str(
            plan.get("kode_maintenance") or plan.get("id_maintenance") or plan.get("id") or ""
        )
        self.selesai_plan_title = f"{plan.get('kegiatan', '')} · {plan.get('objek_display', '')}"
        u_list = [str(u) for u in (plan.get("unit_list") or []) if str(u).strip()]
        if not u_list:
            aid = str(plan.get("objek_asset_id") or plan.get("id_aset") or "").strip()
            u_list = [aid] if aid else [str(plan.get("objek_display") or "Unit 1")]
        self.selesai_is_group = len(u_list) > 1 or plan.get("objek_tipe") == "kelompok"
        self.selesai_all_units = u_list
        self.selesai_checked_units = list(u_list)
        self.selesai_tgl = date.today().strftime("%Y-%m-%d")
        self.selesai_pelaksana_tipe = str(plan.get("pelaksana_tipe") or "Internal")
        self.selesai_pic = str(plan.get("pic") or "Ridho")
        self.selesai_biaya = ""
        chk = list(
            plan.get("checklist")
            or [
                "Cuci indoor",
                "Cuci outdoor",
                "Cek freon / tekanan",
                "Cek saluran pembuangan",
            ]
        )
        self.selesai_checklist_options = chk
        self.selesai_checked_items = chk[:-1] if len(chk) > 1 else chk
        self.selesai_hasil = "Normal"
        self.selesai_catatan = ""
        self.selesai_ada_temuan = False
        int_val, int_sat = _parse_interval_from_plan(plan)
        self.selesai_interval_nilai = int_val
        self.selesai_interval_satuan = int_sat
        self.is_selesai_open = True

    @rx.event
    def close_tandai_selesai(self) -> None:
        self.is_selesai_open = False

    @rx.event
    def toggle_selesai_unit(self, unit_name: str, _checked: Any = None) -> None:
        if unit_name in self.selesai_checked_units:
            self.selesai_checked_units = [u for u in self.selesai_checked_units if u != unit_name]
        else:
            self.selesai_checked_units = [*self.selesai_checked_units, unit_name]

    @rx.event
    def toggle_selesai_checklist(self, item_label: str, _checked: Any = None) -> None:
        if item_label in self.selesai_checked_items:
            self.selesai_checked_items = [x for x in self.selesai_checked_items if x != item_label]
        else:
            self.selesai_checked_items = [*self.selesai_checked_items, item_label]

    @rx.event
    def set_selesai_tgl(self, val: str) -> None:
        self.selesai_tgl = val

    @rx.event
    def set_selesai_pelaksana_tipe(self, val: str) -> None:
        self.selesai_pelaksana_tipe = val
        self.selesai_pic = "Teknisi AC" if val == "Vendor" else "Ridho"

    @rx.event
    def set_selesai_pic(self, val: str) -> None:
        self.selesai_pic = val

    @rx.event
    def set_selesai_biaya(self, val: str) -> None:
        self.selesai_biaya = val

    @rx.event
    def set_selesai_hasil(self, val: str) -> None:
        self.selesai_hasil = val

    @rx.event
    def set_selesai_catatan(self, val: str) -> None:
        self.selesai_catatan = val

    @rx.event
    def toggle_selesai_ada_temuan(self, _checked: Any = None) -> None:
        self.selesai_ada_temuan = not self.selesai_ada_temuan
        self.selesai_hasil = "Perlu tindak lanjut" if self.selesai_ada_temuan else "Normal"

    @rx.event
    async def submit_tandai_selesai(self) -> rx.event.EventSpec | None:
        if not self.selesai_plan_id:
            return None
        self.selesai_error = ""
        tgl_done = (self.selesai_tgl or "").strip() or date.today().strftime("%Y-%m-%d")
        raw_biaya = "".join(ch for ch in (self.selesai_biaya or "") if ch.isdigit())
        biaya_int = int(raw_biaya) if raw_biaya else 0
        hasil_final = "Perlu tindak lanjut" if self.selesai_ada_temuan else self.selesai_hasil

        try:
            if USE_MOCK:
                action_tandai_selesai(
                    plan_id=self.selesai_plan_id,
                    tgl_selesai=tgl_done,
                    hasil=hasil_final,
                    catatan=self.selesai_catatan,
                    pic=self.selesai_pic,
                    biaya=biaya_int,
                    pelaksana_tipe=self.selesai_pelaksana_tipe,
                    unit_dikerjakan=self.selesai_checked_units,
                    ada_temuan=self.selesai_ada_temuan,
                    checklist_hasil=self.selesai_checked_items,
                )
            else:
                next_dt = add_interval_clamped(
                    tgl_done,
                    self.selesai_interval_nilai,
                    self.selesai_interval_satuan,
                )
                await api_client.complete_maintenance(
                    self.selesai_plan_id,
                    {
                        "tanggal_selesai": tgl_done,
                        "hasil": hasil_final,
                        "tindakan": self.selesai_catatan or hasil_final,
                        "catatan": self.selesai_catatan,
                        "pic": self.selesai_pic,
                        "biaya": biaya_int,
                        "create_next_schedule": True,
                        "next_due_date": next_dt.strftime("%Y-%m-%d"),
                        "hitung_dari": "tanggal_selesai",
                    },
                )
        except Exception as exc:
            self.selesai_error = str(exc) or "Gagal menandai maintenance selesai."
            return rx.toast.error(self.selesai_error)

        self.is_selesai_open = False
        await self._fetch_current_tab()
        return rx.toast("Maintenance selesai dicatat & jadwal berikutnya telah diperbarui.")

    # --- HANDLERS MODAL 3: IMPORT CSV AC DARI GOOGLE SHEET ---

    @rx.event
    def open_import_ac_modal(self) -> None:
        self.run_import_ac_preview()
        self.is_import_ac_open = True

    @rx.event
    def close_import_ac_modal(self) -> None:
        self.is_import_ac_open = False

    @rx.event
    def set_import_ac_csv_text(self, val: str) -> None:
        self.import_ac_csv_text = val

    @rx.event
    def run_import_ac_preview(self) -> None:
        reader = list(csv.DictReader(io.StringIO(self.import_ac_csv_text.strip())))
        valid: list[dict[str, Any]] = []
        errs: list[dict[str, Any]] = []
        for idx, r in enumerate(reader, start=2):
            norm = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
            lok = norm.get("lokasi") or ""
            rng = norm.get("jenis ruangan") or norm.get("ruangan") or ""
            jml = int(norm.get("jumlah ac") or "1")
            tgl_raw = norm.get("tanggal cuci terakhir") or ""
            int_bln = int(norm.get("interval (bulan)") or "3")
            d_last = parse_date_flexible(tgl_raw)
            if not lok or not rng or d_last is None:
                errs.append(
                    {"row": idx, "reason": f"Baris {idx}: format tanggal/lokasi tidak valid"}
                )
                continue
            d_next = add_interval_clamped(d_last, int_bln, "bulan")
            valid.append(
                {
                    "lokasi": lok,
                    "ruangan": rng,
                    "jumlah_unit": jml,
                    "last_done": d_last.strftime("%Y-%m-%d"),
                    "interval_bulan": int_bln,
                    "next_due": d_next.strftime("%Y-%m-%d"),
                    "next_due_display": format_date_short_id(d_next.strftime("%Y-%m-%d")),
                }
            )
        self.import_ac_preview_rows = valid
        self.import_ac_errors = errs

    @rx.event
    async def commit_import_ac_csv(self) -> rx.event.EventSpec:
        await self._refresh_assets_catalog()
        imported = 0
        skipped: list[dict[str, Any]] = []
        for idx, r in enumerate(self.import_ac_preview_rows, start=1):
            matched = self._filter_catalog_assets_for_plan(
                kategori="AC",
                lokasi=str(r.get("lokasi") or ""),
                ruangan=str(r.get("ruangan") or ""),
                objek_tipe="Kelompok aset",
            )
            if not matched:
                skipped.append(
                    {
                        "row": idx,
                        "reason": (
                            f"Tidak ada aset AC di menu Aset untuk "
                            f"{r.get('lokasi', '')} - {r.get('ruangan', '')}."
                        ),
                    }
                )
                continue
            target_ids = [str(it["id_aset"]) for it in matched if it.get("id_aset")]
            if USE_MOCK:
                create_mock_maintenance_plan(
                    objek_tipe="Kelompok aset",
                    kategori="AC",
                    kegiatan="Cuci AC (cleaning)",
                    jenis="Preventif",
                    interval_nilai=int(r["interval_bulan"]),
                    interval_satuan="bulan",
                    pelaksana_tipe="Vendor",
                    pic="Teknisi AC",
                    lokasi=str(r["lokasi"]),
                    ruangan=str(r["ruangan"]),
                    terakhir_dilakukan=str(r["last_done"]),
                    jadwal_berikutnya=str(r["next_due"]),
                    checklist=[
                        "Cuci indoor",
                        "Cuci outdoor",
                        "Cek freon / tekanan",
                        "Cek saluran pembuangan",
                    ],
                )
            else:
                if r.get("last_done"):
                    for aid in target_ids:
                        await api_client.create_maintenance_plan(
                            {
                                "id_aset": aid,
                                "jenis_maintenance": "Preventif",
                                "judul": "Cuci AC (cleaning)",
                                "deskripsi": "Cuci AC (cleaning)",
                                "teknisi": "Teknisi AC",
                                "vendor_servis": "Teknisi AC",
                                "tanggal_jadwal": str(r["last_done"]),
                                "tanggal_selesai": str(r["last_done"]),
                                "status": "Selesai",
                                "is_recurring": False,
                                "siklus": "Sekali",
                            }
                        )
                await api_client.create_bulk_maintenance(
                    {
                        "id_assets": target_ids,
                        "jenis_maintenance": "Preventif",
                        "judul": "Cuci AC (cleaning)",
                        "deskripsi": "Cuci AC (cleaning)",
                        "teknisi": "Teknisi AC",
                        "tanggal_jadwal": str(r["next_due"]),
                        "is_recurring": True,
                        "interval_nilai": int(r["interval_bulan"]),
                        "interval_satuan": "bulan",
                        "siklus": f"{int(r['interval_bulan'])} bulan",
                    }
                )
            imported += 1

        self.import_ac_errors = skipped
        if imported == 0:
            return rx.toast.error(
                "Tidak ada rencana AC yang diimpor karena belum ada unit AC "
                "yang cocok di menu Aset."
            )
        self.is_import_ac_open = False
        await self._fetch_current_tab()
        return rx.toast(f"Berhasil mengimpor {imported} rencana AC berdasarkan aset di menu AC.")

    # --- MODAL DETAIL, UBAH, & HAPUS RENCANA MAINTENANCE ---

    @rx.event
    def open_plan_detail(self, plan: dict[str, Any]) -> None:
        if not plan:
            return
        self.selected_plan = dict(plan)
        self.is_detail_open = True

    @rx.event
    def close_plan_detail(self) -> None:
        self.is_detail_open = False

    @rx.event
    def open_edit_plan(self, plan: dict[str, Any]) -> None:
        if not plan:
            return
        self.is_detail_open = False
        self.edit_plan_id = str(plan.get("id") or "")
        self.edit_kegiatan = str(plan.get("kegiatan") or "")
        self.edit_jenis = str(plan.get("jenis") or "Preventif")
        self.edit_pic = str(plan.get("pic") or "")
        raw_tgl = str(plan.get("jadwal_berikutnya") or "").strip()
        self.edit_jadwal = raw_tgl[:10] if len(raw_tgl) >= 10 else raw_tgl
        raw_freq = str(plan.get("frekuensi") or "Bulanan")
        if "3 bulan" in raw_freq.lower() or "triwulan" in raw_freq.lower():
            self.edit_siklus = "Triwulan"
        elif "tahun" in raw_freq.lower():
            self.edit_siklus = "Tahunan"
        elif "minggu" in raw_freq.lower():
            self.edit_siklus = "Mingguan"
        elif "sekali" in raw_freq.lower():
            self.edit_siklus = "Sekali"
        else:
            self.edit_siklus = "Bulanan"
        self.edit_error = ""
        self.is_edit_open = True

    @rx.event
    def open_edit_selected_plan(self) -> None:
        self.open_edit_plan(self.selected_plan)

    @rx.event
    def close_edit_plan(self) -> None:
        self.is_edit_open = False
        self.edit_error = ""

    @rx.event
    def set_edit_kegiatan(self, val: str) -> None:
        self.edit_kegiatan = val

    @rx.event
    def set_edit_jenis(self, val: str) -> None:
        self.edit_jenis = val

    @rx.event
    def set_edit_pic(self, val: str) -> None:
        self.edit_pic = val

    @rx.event
    def set_edit_jadwal(self, val: str) -> None:
        self.edit_jadwal = val

    @rx.event
    def set_edit_siklus(self, val: str) -> None:
        self.edit_siklus = val

    @rx.event
    async def submit_edit_plan(self) -> Any:
        if not self.edit_plan_id:
            return None
        if not self.edit_kegiatan.strip():
            self.edit_error = "Kegiatan wajib diisi."
            return None
        payload: dict[str, Any] = {
            "judul": self.edit_kegiatan.strip(),
            "kegiatan": self.edit_kegiatan.strip(),
            "deskripsi": self.edit_kegiatan.strip(),
            "jenis_maintenance": self.edit_jenis or "Preventif",
            "teknisi": self.edit_pic.strip() or "Ridho",
            "siklus": self.edit_siklus or "Bulanan",
            "is_recurring": (self.edit_siklus or "Bulanan") != "Sekali",
        }
        if self.edit_jadwal.strip():
            payload["tanggal_jadwal"] = self.edit_jadwal.strip()
        try:
            await api_client.update_maintenance_plan(self.edit_plan_id, payload)
        except Exception as exc:
            self.edit_error = str(exc) or "Gagal memperbarui jadwal maintenance."
            return None
        self.is_edit_open = False
        self.edit_error = ""
        await self._fetch_current_tab()
        return rx.toast.success(
            "Jadwal maintenance berhasil diperbarui.",
            position="top-right",
        )

    @rx.event
    def confirm_delete_plan(self, plan: dict[str, Any]) -> None:
        if not plan:
            return
        self.delete_plan_id = str(plan.get("id") or "")
        self.delete_plan_label = (
            f"{plan.get('objek_teks', '')} — {plan.get('kegiatan', '')}"
        ).strip(" —")
        self.delete_error = ""
        self.is_delete_open = True

    @rx.event
    def confirm_delete_selected_plan(self) -> None:
        self.confirm_delete_plan(self.selected_plan)

    @rx.event
    def cancel_delete_plan(self) -> None:
        self.is_delete_open = False
        self.delete_plan_id = ""
        self.delete_plan_label = ""
        self.delete_error = ""

    @rx.event
    async def execute_delete_plan(self) -> Any:
        if not self.delete_plan_id:
            return None
        try:
            await api_client.delete_maintenance_plan(self.delete_plan_id)
        except Exception as exc:
            self.delete_error = str(exc) or "Gagal menghapus jadwal maintenance."
            return rx.toast.error(self.delete_error, position="top-right")
        if str(self.selected_plan.get("id") or "") == self.delete_plan_id:
            self.is_detail_open = False
            self.selected_plan = {}
        self.is_delete_open = False
        self.delete_plan_id = ""
        self.delete_plan_label = ""
        self.delete_error = ""
        await self._fetch_current_tab()
        return rx.toast.success(
            "Jadwal maintenance berhasil dihapus.",
            position="top-right",
        )
