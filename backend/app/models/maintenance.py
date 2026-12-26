"""Model database untuk Jadwal dan Riwayat Maintenance Aset TI (maintenances)."""

from datetime import date
from typing import Any

from sqlalchemy import JSON, BigInteger, Column
from sqlmodel import Field, SQLModel

from app.models.base import TimestampMixin


class Maintenance(TimestampMixin, SQLModel, table=True):
    """Tabel jadwal pemeliharaan rutin, perbaikan, dan riwayat servis aset TI."""

    __tablename__: Any = "maintenances"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    kode_maintenance: str = Field(
        index=True,
        unique=True,
        max_length=30,
        nullable=False,
    )

    id_aset: str = Field(index=True, max_length=30, nullable=False)
    nama_aset: str = Field(index=True, max_length=150, nullable=False)
    kategori: str = Field(default="PC", index=True, max_length=50, nullable=False)
    lokasi: str = Field(
        default="",
        index=True,
        max_length=100,
        nullable=False,
    )

    jenis_maintenance: str = Field(
        default="Preventif",
        index=True,
        max_length=50,
        nullable=False,
    )
    prioritas: str = Field(default="Normal", index=True, max_length=30, nullable=False)
    judul: str = Field(default="", max_length=150, nullable=False)
    deskripsi: str = Field(default="", max_length=500, nullable=False)
    tindakan: str = Field(default="", max_length=500, nullable=False)

    teknisi: str = Field(default="", index=True, max_length=100, nullable=False)
    vendor_servis: str = Field(default="", max_length=120, nullable=False)
    biaya: int = Field(
        default=0,
        sa_column=Column(BigInteger, nullable=False, default=0),
    )

    tanggal_jadwal: date = Field(index=True, nullable=False)
    tanggal_selesai: date | None = Field(default=None, index=True, nullable=True)

    status: str = Field(default="Terjadwal", index=True, max_length=40, nullable=False)
    kondisi_setelah: str = Field(default="Baik", max_length=40, nullable=False)

    # Atribut Jadwal Rutin Berulang
    is_recurring: bool = Field(default=False, index=True, nullable=False)
    siklus: str = Field(default="Sekali", max_length=30, nullable=False)

    catatan: str = Field(default="", max_length=500, nullable=False)


class Location(TimestampMixin, SQLModel, table=True):
    """Tabel lokasi 2 tingkat: Lokasi Induk (Kantor Blok 12) > Ruangan (Ruang Kerja)."""

    __tablename__: Any = "locations"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    parent_id: int | None = Field(default=None, index=True, nullable=True)
    nama: str = Field(index=True, max_length=120, nullable=False)


class Vendor(TimestampMixin, SQLModel, table=True):
    """Tabel daftar vendor layanan maintenance (Teknisi AC, Servis Genset, dll.)."""

    __tablename__: Any = "vendors"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    nama: str = Field(index=True, max_length=120, nullable=False)
    jenis_layanan: str = Field(default="AC & Pendingin", max_length=80, nullable=False)
    kontak: str = Field(default="", max_length=100, nullable=False)
    catatan: str = Field(default="", max_length=500, nullable=False)


class MaintenanceTemplate(TimestampMixin, SQLModel, table=True):
    """Tabel template rencana maintenance
    (PC, Server, UPS, AC, Genset, Jaringan, Kendaraan, Fasilitas).
    """

    __tablename__: Any = "maintenance_templates"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    nama: str = Field(index=True, max_length=100, nullable=False)
    kategori_objek: str = Field(index=True, max_length=60, nullable=False)
    kegiatan: str = Field(default="", max_length=150, nullable=False)
    jenis: str = Field(default="Preventif", max_length=40, nullable=False)
    interval_nilai: int = Field(default=3, nullable=False)
    interval_satuan: str = Field(default="bulan", max_length=20, nullable=False)
    interval_pemakaian: int | None = Field(default=None, nullable=True)
    satuan_pemakaian: str = Field(default="jam", max_length=20, nullable=False)
    checklist: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, server_default="[]"),
    )
    pelaksana_default: str = Field(default="Internal", max_length=30, nullable=False)


class MaintenancePlan(TimestampMixin, SQLModel, table=True):
    """Tabel aturan berulang (Rencana) yang menghasilkan tugas jatuh tempo (Jadwal)."""

    __tablename__: Any = "maintenance_plans"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    kode_rencana: str = Field(index=True, unique=True, max_length=30, nullable=False)
    template_id: int | None = Field(default=None, index=True, nullable=True)
    kegiatan: str = Field(max_length=150, nullable=False)
    jenis: str = Field(default="Preventif", index=True, max_length=40, nullable=False)
    objek_tipe: str = Field(
        default="aset", index=True, max_length=30, nullable=False
    )  # aset | kelompok | lokasi
    asset_id: str | None = Field(default=None, index=True, max_length=30, nullable=True)
    kategori_objek: str = Field(default="PC", index=True, max_length=60, nullable=False)
    lokasi_nama: str = Field(
        default="", index=True, max_length=120, nullable=False
    )
    ruangan_nama: str = Field(default="", max_length=120, nullable=False)
    filter_kelompok: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False, server_default="{}"),
    )
    jumlah_unit_manual: int = Field(default=1, nullable=False)
    interval_nilai: int = Field(default=3, nullable=False)
    interval_satuan: str = Field(default="bulan", max_length=20, nullable=False)
    interval_pemakaian: int | None = Field(default=None, nullable=True)
    hitung_dari: str = Field(default="tanggal_selesai", max_length=40, nullable=False)
    last_done_at: date | None = Field(default=None, nullable=True)
    last_result: str = Field(default="—", max_length=200, nullable=False)
    last_meter: int = Field(default=0, nullable=False)
    current_meter: int = Field(default=0, nullable=False)
    next_due_at: date | None = Field(default=None, index=True, nullable=True)
    pelaksana_tipe: str = Field(
        default="Internal", index=True, max_length=20, nullable=False
    )
    pic_user_id: int | None = Field(default=None, nullable=True)
    vendor_id: int | None = Field(default=None, nullable=True)
    pelaksana_nama: str = Field(
        default="Ridho", index=True, max_length=100, nullable=False
    )
    pengingat: list[int] = Field(
        default_factory=lambda: [7, 1],
        sa_column=Column(JSON, nullable=False, server_default="[7, 1]"),
    )
    checklist: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, server_default="[]"),
    )
    aktif: bool = Field(default=True, index=True, nullable=False)
    created_by: str = Field(default="admin", max_length=80, nullable=False)


class MaintenanceLog(TimestampMixin, SQLModel, table=True):
    """Tabel catatan penyelesaian maintenance (Riwayat)."""

    __tablename__: Any = "maintenance_logs"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    plan_id: int | None = Field(default=None, index=True, nullable=True)
    kode_rencana: str = Field(default="", index=True, max_length=30, nullable=False)
    asset_id: str | None = Field(default=None, index=True, max_length=30, nullable=True)
    objek_display: str = Field(default="", max_length=200, nullable=False)
    kegiatan: str = Field(default="", max_length=150, nullable=False)
    jenis: str = Field(default="Preventif", max_length=40, nullable=False)
    dikerjakan_pada: date = Field(index=True, nullable=False)
    unit_dikerjakan: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, server_default="[]"),
    )
    pelaksana_tipe: str = Field(default="Internal", max_length=20, nullable=False)
    pelaksana: str = Field(default="Ridho", index=True, max_length=100, nullable=False)
    biaya: int = Field(
        default=0,
        sa_column=Column(BigInteger, nullable=False, default=0),
    )
    nomor_nota: str = Field(default="", max_length=80, nullable=False)
    hasil_catatan: str = Field(default="", max_length=500, nullable=False)
    checklist_hasil: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, server_default="[]"),
    )
    meter_reading: int | None = Field(default=None, nullable=True)
    lampiran: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, server_default="[]"),
    )
    ada_temuan: bool = Field(default=False, index=True, nullable=False)
    repair_ticket_id: int | None = Field(default=None, nullable=True)
    purchase_id: int | None = Field(default=None, nullable=True)
    created_by: str = Field(default="admin", max_length=80, nullable=False)


class MaintenanceTicket(TimestampMixin, SQLModel, table=True):
    """Tabel tiket perbaikan dari hasil temuan maintenance (Bagian A.6 & B)."""

    __tablename__: Any = "maintenance_tickets"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    plan_id: int | None = Field(default=None, index=True, nullable=True)
    asset_id: str | None = Field(default=None, index=True, max_length=30, nullable=True)
    target_label: str = Field(default="", max_length=200, nullable=False)
    dilaporkan_oleh: str = Field(default="admin", max_length=80, nullable=False)
    masalah: str = Field(default="", max_length=500, nullable=False)
    status: str = Field(
        default="Dilaporkan", index=True, max_length=30, nullable=False
    )  # Dilaporkan | Dikerjakan | Selesai
    tanggal: date = Field(default_factory=date.today, index=True, nullable=False)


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


def normalize_maintenance_category(asset_kategori: str, nama_aset: str = "") -> str:
    """Memetakan kategori aset dari menu Aset ke kategori tab halaman Maintenance."""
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


def match_maintenance_category(
    asset_kategori: str,
    target_category: str,
    nama_aset: str = "",
) -> bool:
    """Memeriksa apakah kategori aset cocok dengan filter kategori Maintenance."""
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
    return normalize_maintenance_category(asset_kategori, nama_aset).lower() == target_low


def is_maintenance_done(status: str | None) -> bool:
    """True bila pekerjaan maintenance berstatus Selesai."""
    return (status or "").strip().lower() == "selesai"


def is_maintenance_cancelled(status: str | None) -> bool:
    """True bila pekerjaan maintenance berstatus Dibatalkan."""
    return (status or "").strip().lower() == "dibatalkan"


def is_maintenance_open(status: str | None) -> bool:
    """True bila jadwal maintenance masih terbuka (belum Selesai dan tidak Dibatalkan)."""
    st_low = (status or "").strip().lower()
    return bool(st_low) and st_low not in ("selesai", "dibatalkan")


def get_maintenance_completed_date(row: Maintenance) -> date | None:
    """Mengambil tanggal selesai pekerjaan: utamakan tanggal realisasi (tanggal_selesai)."""
    if not is_maintenance_done(row.status):
        return None
    return row.tanggal_selesai or row.tanggal_jadwal
