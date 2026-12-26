"""Skema Pydantic untuk request, validasi, dan response modul Aset."""

import re
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from app.core.master_data import (
    ASSET_CONDITIONS,
    ASSET_STATUSES,
    CCTV_STATUS_MAP,
    LOCATION_ALIASES,
    LOCATIONS,
    PRESERVED_LEGACY_LOCATIONS,
    normalize_asset_condition,
    normalize_asset_status,
    normalize_location_display,
    resolve_tracking_mode,
)
from app.models.asset import Asset, CustomAssetTable

FORBIDDEN_FIELDS = {
    "casing",
    "cassing",
}

CUSTOM_COLUMN_TYPES: tuple[str, ...] = ("Teks", "Angka", "Tanggal", "Rupiah")
_CUSTOM_COLUMN_TYPE_MAP: dict[str, str] = {t.lower(): t for t in CUSTOM_COLUMN_TYPES}


def slugify_custom_key(label: str, fallback: str = "kolom") -> str:
    """Konversi label kolom/tabel menjadi key snake_case yang konsisten."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", (label or "").strip().lower()).strip("_")
    return cleaned or fallback


def normalize_custom_column_type(raw_type: str) -> str:
    """Validasi tipe kolom tabel kustom (Teks, Angka, Tanggal, Rupiah)."""
    cleaned = (raw_type or "").strip().lower()
    if cleaned not in _CUSTOM_COLUMN_TYPE_MAP:
        valid_types = ", ".join(CUSTOM_COLUMN_TYPES)
        raise ValueError(
            f"Tipe kolom '{raw_type}' tidak valid. Pilih salah satu: {valid_types}"
        )
    return _CUSTOM_COLUMN_TYPE_MAP[cleaned]


def normalize_custom_location(val: str | None) -> str:
    """Normalisasi lokasi bebas untuk item tabel kustom Lainnya tanpa mengisi default diam-diam."""
    cleaned = (val or "").strip()
    if not cleaned or cleaned in ("-", "—"):
        return ""
    low = cleaned.lower()
    if low in PRESERVED_LEGACY_LOCATIONS:
        return PRESERVED_LEGACY_LOCATIONS[low]
    for loc in LOCATIONS:
        if loc.lower() == low:
            return loc
    if low in LOCATION_ALIASES:
        return LOCATION_ALIASES[low]
    return cleaned


def validate_and_coerce_custom_values(
    columns: list[dict[str, Any]],
    raw_values: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validasi dan konversi nilai tiap kolom kustom sesuai tipenya."""
    incoming = dict(raw_values or {})
    col_by_key: dict[str, dict[str, Any]] = {}
    col_by_label_low: dict[str, dict[str, Any]] = {}
    for col_def in columns:
        key = str(col_def.get("key") or "").strip()
        label = str(col_def.get("label") or key).strip()
        if not key:
            continue
        col_by_key[key] = col_def
        col_by_label_low[label.lower()] = col_def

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

    # Pertahankan nilai kolom lama yang belum ada di definisi baru agar data tidak hilang
    for rk, rv in incoming.items():
        if rk not in matched_raw_keys and rk not in normalized:
            normalized[rk] = rv

    return normalized


def format_custom_value_display(col_type: str, val: Any) -> str:
    """Format nilai kolom kustom untuk tampilan ringkasan dan ekspor CSV."""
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
        return format_date_id(str(val))
    return str(val).strip()


def build_custom_summary(columns: list[dict[str, Any]], custom_values: dict[str, Any]) -> str:
    """Susun teks ringkasan kolom kustom untuk tampilan di daftar induk Semua Aset."""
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
    """Ekstrak nilai kolom semantik (Nama, Lokasi, Keterangan) bila kolom tersebut ada di tabel."""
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


class CustomColumnDef(BaseModel):
    """Definisi satu kolom pada tabel kustom Lainnya."""

    key: str | None = Field(default=None, max_length=80)
    label: str = Field(min_length=1, max_length=80)
    type: str = Field(default="Teks", max_length=20)

    @field_validator("label")
    @classmethod
    def _clean_label(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Nama kolom tidak boleh kosong")
        return cleaned

    @field_validator("type")
    @classmethod
    def _check_type(cls, v: str) -> str:
        return normalize_custom_column_type(v)


class CustomTableCreate(BaseModel):
    """Payload pembuatan tabel kustom baru di menu Lainnya."""

    nama: str = Field(min_length=1, max_length=120)
    columns: list[CustomColumnDef] = Field(min_length=1)

    @field_validator("nama")
    @classmethod
    def _clean_nama(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Nama tabel tidak boleh kosong")
        return cleaned


class CustomTableColumnAdd(BaseModel):
    """Payload penambahan kolom baru pada tabel kustom yang sudah ada."""

    label: str = Field(min_length=1, max_length=80)
    type: str = Field(default="Teks", max_length=20)

    @field_validator("label")
    @classmethod
    def _clean_label(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Nama kolom tidak boleh kosong")
        return cleaned

    @field_validator("type")
    @classmethod
    def _check_type(cls, v: str) -> str:
        return normalize_custom_column_type(v)


class CustomTableUpdate(BaseModel):
    """Payload pembaruan nama atau daftar kolom tabel kustom."""

    nama: str | None = Field(default=None, min_length=1, max_length=120)
    columns: list[CustomColumnDef] | None = Field(default=None, min_length=1)

    @field_validator("nama")
    @classmethod
    def _clean_nama(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Nama tabel tidak boleh kosong")
        return cleaned


class CustomTablePublic(BaseModel):
    """Representasi JSON definisi tabel kustom Lainnya."""

    id: int
    slug: str
    nama: str
    columns: list[dict[str, Any]] = Field(default_factory=list)
    item_count: int = 0
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_model(
        cls,
        table: CustomAssetTable,
        item_count: int = 0,
    ) -> "CustomTablePublic":
        return cls(
            id=table.id or 0,
            slug=table.slug,
            nama=table.nama,
            columns=list(table.columns or []),
            item_count=item_count,
            created_at=table.created_at.isoformat() if table.created_at else "",
            updated_at=table.updated_at.isoformat() if table.updated_at else "",
        )


class CustomTableListResponse(BaseModel):
    """Respons daftar tabel kustom pada menu Lainnya."""

    items: list[CustomTablePublic] = Field(default_factory=list)


def _clean_serial_number(val: str | None) -> str | None:
    """Menormalisasi SN: string kosong atau '-' dianggap None (tidak punya SN)."""
    if val is None:
        return None
    cleaned = val.strip()
    if not cleaned or cleaned in ("-", "N/A", "n/a", "Tidak Ada"):
        return None
    return cleaned


def _validate_category(val: str) -> str:
    cleaned = val.strip()
    if not cleaned:
        raise ValueError("Kategori aset wajib diisi")

    valid_categories = [
        "Komputer",
        "PC",
        "Server",
        "Laptop",
        "Monitor",
        "Keyboard & Mouse",
        "Keyboard",
        "Mouse",
        "SSD & HDD",
        "SSD",
        "HDD",
        "RAM",
        "UPS",
        "AC",
        "CCTV",
        "Kendaraan",
        "Mobil",
        "Motor",
        "Furnitur",
        "Meja",
        "Kursi",
        "Lemari",
        "Jaringan",
        "Router",
        "Switch",
        "Access Point",
        "Lainnya",
    ]
    valid_map = {k.lower(): k for k in valid_categories}
    if cleaned.lower() not in valid_map:
        raise ValueError(f"Kategori '{cleaned}' tidak valid")
    return valid_map[cleaned.lower()]


def _parse_nonneg_int(val: Any) -> int:
    """Konversi angka atau string kapasitas menjadi integer non-negatif."""
    if val is None or isinstance(val, bool):
        return 0
    if isinstance(val, (int, float)):
        return max(0, int(val))
    cleaned = str(val).strip()
    if not cleaned or cleaned in ("-", "—"):
        return 0
    try:
        return max(0, int(float(cleaned)))
    except ValueError:
        digits = "".join(ch for ch in cleaned if ch.isdigit())
        return int(digits) if digits else 0


def _validate_location(val: str) -> str:
    cleaned = val.strip()
    if not cleaned:
        raise ValueError("Lokasi aset wajib diisi")
    low = cleaned.lower()
    if low in PRESERVED_LEGACY_LOCATIONS:
        return PRESERVED_LEGACY_LOCATIONS[low]
    for loc in LOCATIONS:
        if loc.lower() == low:
            return loc
    if low in LOCATION_ALIASES:
        return LOCATION_ALIASES[low]
    raise ValueError(f"Lokasi '{cleaned}' tidak terdaftar di data master")


def _validate_status(
    val: str,
    kategori: str | None = None,
    *,
    preserve_ambiguous: bool = False,
) -> str:
    cleaned = val.strip()
    low = cleaned.lower()
    if (kategori or "").strip().lower() == "cctv":
        if low in CCTV_STATUS_MAP:
            return CCTV_STATUS_MAP[low]
        raise ValueError(f"Status CCTV '{cleaned}' tidak valid")
    if preserve_ambiguous and not kategori:
        ambiguous_map = {
            "aktif": "Aktif",
            "perbaikan": "Perbaikan",
            "rusak": "Rusak",
            "digunakan": "Digunakan",
            "tidak digunakan": "Tidak Digunakan",
            "cadangan": "Cadangan",
            "backup": "Backup",
            "dalam perbaikan": "Dalam Perbaikan",
            "dihapusbukukan": "Dihapusbukukan",
        }
        if low in ambiguous_map:
            return ambiguous_map[low]
    for st in ASSET_STATUSES:
        if st.lower() == low:
            return normalize_asset_status(st, kategori=kategori)
    raise ValueError(f"Status aset '{cleaned}' tidak valid")


_MONTH_SHORT_ID = {
    1: "Jan",
    2: "Feb",
    3: "Mar",
    4: "Apr",
    5: "Mei",
    6: "Jun",
    7: "Jul",
    8: "Agu",
    9: "Sep",
    10: "Okt",
    11: "Nov",
    12: "Des",
}


def format_date_id(iso_date: str | None) -> str:
    """Konversi 'YYYY-MM-DD' menjadi 'DD MMM YYYY' (mis. '10 Jan 2025')."""
    if not iso_date or not iso_date.strip() or iso_date.strip() in ("—", "-"):
        return "—"
    raw = iso_date.strip()
    parts = raw.split("-")
    if len(parts) != 3:
        return raw
    try:
        year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
        return f"{day:02d} {_MONTH_SHORT_ID.get(month, str(month))} {year}"
    except ValueError:
        return raw


def _derive_asset_jenis(asset: Asset, extra: dict[str, Any]) -> str:
    explicit = str(extra.get("jenis") or "").strip()
    if explicit in ("Operasional", "Server", "Backup"):
        return explicit
    if (
        asset.status.strip().lower() in ("backup", "cadangan")
        or "BACKUP" in asset.nama_aset.upper()
    ):
        return "Backup"
    if asset.kategori.strip().lower() == "server":
        return "Server"
    return "Operasional"


def _resolve_category_group(kategori: str) -> str:
    clean = (kategori or "").strip().lower()
    if clean in ("komputer", "laptop", "monitor", "keyboard & mouse", "ssd & hdd", "ram", "ups"):
        return "Perangkat IT"
    if clean == "jaringan":
        return "Jaringan"
    if clean == "kendaraan":
        return "Kendaraan"
    if clean in ("ac", "cctv"):
        return "Fasilitas & Keamanan"
    if clean == "furnitur":
        return "Furnitur"
    return "Lainnya"


class AssetCreate(BaseModel):
    """Payload pembuatan aset baru."""

    model_config = ConfigDict(extra="allow")

    id_aset: str | None = Field(default=None, max_length=30)
    nama_aset: str = Field(default="", max_length=150)
    kategori: str = Field(min_length=1, max_length=50)
    custom_table_id: int | None = Field(default=None)
    custom_values: dict[str, Any] | None = Field(default=None)
    peran: str | None = Field(default=None, max_length=40)
    parent_asset_id: str | None = Field(default=None, max_length=30)
    tanggal_perolehan: date | None = Field(default=None)
    nilai_perolehan: int | None = Field(default=None, ge=0)
    vendor: str = Field(default="", max_length=150)
    garansi_sampai: date | None = Field(default=None)
    purchase_item_id: int | None = Field(default=None)
    tracking: str = Field(default="unit", max_length=20)
    qty: int = Field(default=1, ge=1)
    merek: str = Field(default="", max_length=100)
    model: str = Field(default="", max_length=100)
    serial_number: str | None = Field(default=None, max_length=100)
    sn_pid: str | None = Field(default=None, max_length=100)
    kepemilikan: str = Field(default="XML", max_length=50)
    lokasi: str = Field(default="", max_length=100)
    detail_lokasi: str = Field(default="", max_length=150)
    ruangan: str | None = Field(default=None, max_length=150)
    penanggung_jawab: str = Field(default="", max_length=100)
    pengguna: str | None = Field(default=None, max_length=100)
    digunakan_oleh: str | None = Field(default=None, max_length=100)
    status: str = Field(default="Aktif", max_length=40)
    kondisi: str = Field(default="Baik", max_length=40)
    tanggal_masuk: date | None = Field(default=None)
    tanggal_masuk_gudang: date | None = Field(default=None)
    tanggal_keluar_gudang: str | None = Field(default=None)
    attributes: dict[str, Any] | None = Field(default=None)

    processor: str = Field(default="", max_length=120)
    motherboard: str = Field(default="", max_length=120)
    ram: str = Field(default="", max_length=80)
    storage: str = Field(default="", max_length=120)
    gpu: str = Field(default="", max_length=120)
    os: str = Field(default="", max_length=80)
    watt: int = Field(default=0, ge=0)

    ukuran_layar: str = Field(default="", max_length=50)
    resolusi: str = Field(default="", max_length=50)
    panel: str = Field(default="", max_length=50)
    port_display: str = Field(default="", max_length=100)

    kapasitas_va: int = Field(default=0, ge=0)
    kapasitas_watt: int = Field(default=0, ge=0)
    baterai: str = Field(default="", max_length=120)
    jumlah_baterai: int = Field(default=0, ge=0)
    beban_perangkat: str = Field(default="", max_length=255)

    ip_address: str = Field(default="", max_length=50)
    mac_address: str = Field(default="", max_length=50)
    koneksi: str = Field(default="", max_length=80)
    catatan: str = Field(default="", max_length=500)

    @field_validator("tanggal_masuk", "tanggal_masuk_gudang", mode="before")
    @classmethod
    def _empty_date_to_none(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("watt", "kapasitas_va", "kapasitas_watt", "jumlah_baterai", mode="before")
    @classmethod
    def _coerce_nonneg_int(cls, v: Any) -> int:
        return _parse_nonneg_int(v)

    @field_validator("nama_aset")
    @classmethod
    def _check_nama(cls, v: str) -> str:
        return v.strip()

    @field_validator("kategori")
    @classmethod
    def _check_kategori(cls, v: str) -> str:
        return _validate_category(v)

    @field_validator("lokasi")
    @classmethod
    def _check_lokasi(cls, v: str, info: ValidationInfo) -> str:
        kat = str(info.data.get("kategori") or "").strip().lower()
        if kat == "lainnya":
            return normalize_custom_location(v)
        return _validate_location(v)

    @field_validator("status")
    @classmethod
    def _check_status(cls, v: str, info: ValidationInfo) -> str:
        return _validate_status(v, kategori=info.data.get("kategori"))

    @field_validator("serial_number", mode="before")
    @classmethod
    def _normalize_sn(cls, v: Any) -> str | None:
        return _clean_serial_number(str(v)) if v is not None else None

    @model_validator(mode="after")
    def _sync_aliases_and_strip_forbidden(self) -> "AssetCreate":
        attrs = self.attributes or {}
        if self.custom_table_id is None and attrs.get("custom_table_id") not in (None, ""):
            try:
                self.custom_table_id = int(attrs["custom_table_id"])
            except (TypeError, ValueError):
                self.custom_table_id = None
        if self.custom_values is None and isinstance(attrs.get("custom_values"), dict):
            self.custom_values = dict(attrs["custom_values"])

        if self.kategori.strip().lower() != "lainnya":
            if not self.nama_aset.strip():
                raise ValueError("Nama aset tidak boleh kosong")
            self.lokasi = _validate_location(self.lokasi)
        else:
            self.lokasi = normalize_custom_location(self.lokasi)
            if not self.nama_aset.strip() and self.custom_table_id is None:
                cv = self.custom_values or {}
                first_val = next(
                    (str(v).strip() for v in cv.values() if str(v or "").strip()),
                    "",
                )
                if first_val:
                    self.nama_aset = first_val
                else:
                    raise ValueError("Nama aset tidak boleh kosong")

        if self.serial_number is None and self.sn_pid:
            self.serial_number = _clean_serial_number(self.sn_pid)
        if not self.detail_lokasi and self.ruangan:
            self.detail_lokasi = self.ruangan.strip()
        if not self.penanggung_jawab:
            if self.digunakan_oleh:
                self.penanggung_jawab = self.digunakan_oleh.strip()
            elif self.pengguna:
                self.penanggung_jawab = self.pengguna.strip()
        if self.tanggal_masuk is None and self.tanggal_masuk_gudang is not None:
            self.tanggal_masuk = self.tanggal_masuk_gudang
        if self.kondisi:
            matched = next(
                (c for c in ASSET_CONDITIONS if c.lower() == self.kondisi.strip().lower()),
                None,
            )
            if matched:
                self.kondisi = matched

        attrs = self.attributes or {}
        if attrs:
            if not self.processor and attrs.get("cpu"):
                self.processor = str(attrs["cpu"]).strip()
            if not self.motherboard and attrs.get("mainboard"):
                self.motherboard = str(attrs["mainboard"]).strip()
            if not self.ram and attrs.get("ram"):
                self.ram = str(attrs["ram"]).strip()
            if not self.storage and attrs.get("hdd_ssd"):
                self.storage = str(attrs["hdd_ssd"]).strip()
            if not self.gpu and attrs.get("vga"):
                self.gpu = str(attrs["vga"]).strip()
            if not self.os and (attrs.get("os") or attrs.get("operasi_system")):
                self.os = str(attrs.get("os") or attrs.get("operasi_system")).strip()
            if not self.merek and attrs.get("merk"):
                self.merek = str(attrs["merk"]).strip()
            if not self.model and attrs.get("tipe_model"):
                self.model = str(attrs["tipe_model"]).strip()
            if not self.ukuran_layar and attrs.get("ukuran_layar"):
                self.ukuran_layar = str(attrs["ukuran_layar"]).strip()
            if not self.resolusi and attrs.get("resolusi_layar"):
                self.resolusi = str(attrs["resolusi_layar"]).strip()
            if not self.port_display and attrs.get("konektivitas"):
                kon = attrs["konektivitas"]
                if isinstance(kon, list):
                    self.port_display = ", ".join(str(x).strip() for x in kon if str(x).strip())
                else:
                    self.port_display = str(kon).strip()
            if not self.kapasitas_watt and attrs.get("kapasitas_watt") not in (None, ""):
                self.kapasitas_watt = _parse_nonneg_int(attrs.get("kapasitas_watt"))
            if not self.kapasitas_va and attrs.get("kapasitas_va") not in (None, ""):
                self.kapasitas_va = _parse_nonneg_int(attrs.get("kapasitas_va"))
            if not self.baterai and attrs.get("jenis_aki"):
                self.baterai = str(attrs["jenis_aki"]).strip()
            if not self.beban_perangkat and (
                attrs.get("id_pc_terhubung") or attrs.get("beban_perangkat")
            ):
                self.beban_perangkat = str(
                    attrs.get("id_pc_terhubung") or attrs.get("beban_perangkat")
                ).strip()
            if not self.detail_lokasi and attrs.get("ruangan"):
                self.detail_lokasi = str(attrs["ruangan"]).strip()
            if not self.ip_address and attrs.get("ip_ssid"):
                self.ip_address = str(attrs["ip_ssid"]).strip()
            if not self.peran and attrs.get("jenis"):
                self.peran = str(attrs["jenis"]).strip()
        return self


class AssetUpdate(BaseModel):
    """Payload pembaruan aset (semua field opsional untuk mendukung PUT/PATCH)."""

    model_config = ConfigDict(extra="allow")

    nama_aset: str | None = Field(default=None, max_length=150)
    kategori: str | None = Field(default=None, max_length=50)
    custom_table_id: int | None = Field(default=None)
    custom_values: dict[str, Any] | None = Field(default=None)
    peran: str | None = Field(default=None, max_length=40)
    parent_asset_id: str | None = Field(default=None, max_length=30)
    tanggal_perolehan: date | None = Field(default=None)
    nilai_perolehan: int | None = Field(default=None, ge=0)
    vendor: str | None = Field(default=None, max_length=150)
    garansi_sampai: date | None = Field(default=None)
    purchase_item_id: int | None = Field(default=None)
    tracking: str | None = Field(default=None, max_length=20)
    qty: int | None = Field(default=None, ge=1)
    merek: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    serial_number: str | None = Field(default=None, max_length=100)
    sn_pid: str | None = Field(default=None, max_length=100)
    kepemilikan: str | None = Field(default=None, max_length=50)
    lokasi: str | None = Field(default=None, max_length=100)
    detail_lokasi: str | None = Field(default=None, max_length=150)
    ruangan: str | None = Field(default=None, max_length=150)
    penanggung_jawab: str | None = Field(default=None, max_length=100)
    pengguna: str | None = Field(default=None, max_length=100)
    digunakan_oleh: str | None = Field(default=None, max_length=100)
    status: str | None = Field(default=None, max_length=40)
    kondisi: str | None = Field(default=None, max_length=40)
    tanggal_masuk: date | None = Field(default=None)
    tanggal_masuk_gudang: date | None = Field(default=None)
    tanggal_keluar_gudang: str | None = Field(default=None)
    attributes: dict[str, Any] | None = Field(default=None)

    processor: str | None = None
    motherboard: str | None = None
    ram: str | None = None
    storage: str | None = None
    gpu: str | None = None
    os: str | None = None
    watt: int | None = Field(default=None, ge=0)

    ukuran_layar: str | None = None
    resolusi: str | None = None
    panel: str | None = None
    port_display: str | None = None

    kapasitas_va: int | None = Field(default=None, ge=0)
    kapasitas_watt: int | None = Field(default=None, ge=0)
    baterai: str | None = None
    jumlah_baterai: int | None = Field(default=None, ge=0)
    beban_perangkat: str | None = None

    ip_address: str | None = None
    mac_address: str | None = None
    koneksi: str | None = None
    catatan: str | None = None

    @field_validator("tanggal_masuk", "tanggal_masuk_gudang", mode="before")
    @classmethod
    def _empty_date_to_none(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("watt", "kapasitas_va", "kapasitas_watt", "jumlah_baterai", mode="before")
    @classmethod
    def _coerce_optional_nonneg_int(cls, v: Any) -> int | None:
        if v is None:
            return None
        return _parse_nonneg_int(v)

    @field_validator("kategori")
    @classmethod
    def _check_kategori(cls, v: str | None) -> str | None:
        return _validate_category(v) if v is not None else None

    @field_validator("lokasi")
    @classmethod
    def _check_lokasi(cls, v: str | None, info: ValidationInfo) -> str | None:
        if v is None:
            return None
        kat = str(info.data.get("kategori") or "").strip().lower()
        if kat == "lainnya":
            return normalize_custom_location(v)
        return v.strip()

    @field_validator("status")
    @classmethod
    def _check_status(cls, v: str | None, info: ValidationInfo) -> str | None:
        if v is None:
            return None
        return _validate_status(
            v,
            kategori=info.data.get("kategori"),
            preserve_ambiguous=True,
        )


class AssetPublic(BaseModel):
    """Representasi JSON aset yang dikembalikan ke frontend."""

    model_config = ConfigDict(extra="allow")

    id: int
    id_aset: str
    asset_tag: str = ""
    nama_aset: str
    nama: str = ""
    kategori: str
    category_id: int | None = None
    custom_table_id: int | None = None
    custom_table_name: str = ""
    custom_values: dict[str, Any] = Field(default_factory=dict)
    category_group: str = "Perangkat IT"
    peran: str = ""
    parent_asset_id: str | None = None
    tanggal_perolehan: str | None = None
    nilai_perolehan: int | None = None
    vendor: str = ""
    garansi_sampai: str | None = None
    purchase_item_id: int | None = None
    tracking: str = "unit"
    qty: int = 1
    specs: dict[str, Any] = Field(default_factory=dict)
    terkait_chips: list[str] = Field(default_factory=list)
    related_counts: dict[str, int] = Field(default_factory=dict)
    has_maintenance_records: bool = False
    merek: str
    merk: str
    model: str
    tipe_model: str
    serial_number: str
    sn_pid: str
    kepemilikan: str
    lokasi: str
    detail_lokasi: str
    ruangan: str
    penanggung_jawab: str
    pengguna: str
    digunakan_oleh: str
    status: str
    kondisi: str
    tanggal_masuk: str | None
    tanggal_masuk_gudang: str | None
    tanggal_keluar_gudang: str
    tanggal_masuk_display: str
    tanggal_keluar_display: str

    jenis: str
    processor: str
    cpu: str
    motherboard: str
    mainboard: str
    ram: str
    storage: str
    hdd_ssd: str
    gpu: str
    vga: str
    os: str
    operasi_system: str
    monitor: str
    keyboard: str
    mouse: str
    watt: int

    ukuran_layar: str
    ukuran_layar_display: str
    resolusi: str
    resolusi_layar: str
    panel: str
    port_display: str
    konektivitas: list[str]

    kapasitas_va: int
    kapasitas_watt: int
    baterai: str
    jumlah_baterai: int
    beban_perangkat: str

    ip_address: str
    mac_address: str
    koneksi: str
    catatan: str
    attributes: dict[str, Any]

    @classmethod
    def from_asset(
        cls,
        asset: Asset,
        relations_info: dict[str, Any] | None = None,
    ) -> "AssetPublic":
        rel = relations_info or {}
        extra: dict[str, Any] = {**(asset.specs or {}), **(asset.extra_specs or {})}
        tgl_perolehan = asset.tanggal_perolehan or asset.tanggal_masuk
        tgl = (
            tgl_perolehan.isoformat()
            if tgl_perolehan
            else (str(extra.get("tanggal_masuk_gudang") or "") or None)
        )
        tgl_keluar = str(extra.get("tanggal_keluar_gudang") or "")
        garansi_iso = asset.garansi_sampai.isoformat() if asset.garansi_sampai else None
        sn_val = asset.serial_number or str(extra.get("sn_pid") or "-")
        kepemilikan_val = str(extra.get("kepemilikan") or "XML")

        # Penempatan / Pengguna dinamis dari relasi bila terpasang pada induk / menyuplai server
        penempatan_rel = str(rel.get("penempatan_label") or "").strip()
        raw_pemakai = (
            penempatan_rel
            or asset.pemakai_text
            or asset.penanggung_jawab
            or str(extra.get("digunakan_oleh") or "")
        )
        if asset.kategori.lower() == "server" and raw_pemakai.lower().startswith("server produksi"):
            raw_pemakai = "—"
        pemakai_val = raw_pemakai or "—"

        jenis_val = asset.peran or _derive_asset_jenis(asset, extra)
        cpu_val = asset.processor or str(extra.get("cpu") or "—")
        mb_val = asset.motherboard or str(extra.get("mainboard") or "—")
        ram_val = asset.ram or str(extra.get("ram") or "—")
        storage_val = asset.storage or str(extra.get("hdd_ssd") or "—")
        gpu_val = asset.gpu or str(extra.get("vga") or "—")
        os_val = asset.os or str(extra.get("os") or extra.get("operasi_system") or "—")

        # Monitor pada PC diambil dari aset monitor yang tertaut (Seksi 5 & 17)
        linked_mon_label = str(rel.get("monitor_label") or "").strip()
        mon_val = linked_mon_label or str(extra.get("monitor") or "—")
        kbd_val = str(extra.get("keyboard") or "—")
        mouse_val = str(extra.get("mouse") or "—")

        merk_val = asset.merek or str(extra.get("merk") or "—")
        tipe_val = asset.model or str(extra.get("tipe_model") or "—")
        ukuran_raw = asset.ukuran_layar or str(extra.get("ukuran_layar") or "")
        ukuran_clean = ukuran_raw.replace('"', "").replace("inch", "").strip()
        ukuran_disp = f'{ukuran_clean}"' if ukuran_clean else "—"
        res_val = asset.resolusi or str(extra.get("resolusi_layar") or "—")

        if "konektivitas" in extra:
            raw_kon = extra.get("konektivitas")
            if isinstance(raw_kon, list):
                konektivitas_list = [str(x).strip() for x in raw_kon if str(x).strip()]
            elif raw_kon:
                konektivitas_list = [p.strip() for p in str(raw_kon).split(",") if p.strip()]
            else:
                konektivitas_list = []
        elif asset.port_display:
            konektivitas_list = [p.strip() for p in asset.port_display.split(",") if p.strip()]
        else:
            konektivitas_list = []

        terkait_chips: list[str] = list(rel.get("terkait_chips") or [])
        related_counts: dict[str, int] = dict(rel.get("related_counts") or {})
        has_maint_records = bool(rel.get("has_maintenance_records", False))
        rel_last_maint = str(rel.get("last_maintenance_date") or "").strip()
        rel_next_maint = str(rel.get("next_maintenance_date") or "").strip()

        kat_low = (asset.kategori or "").strip().lower()
        terakhir_cleaning_iso = (
            rel_last_maint
            if has_maint_records
            else str(extra.get("terakhir_cleaning") or "").strip()
        )
        cleaning_berikutnya_iso = (
            rel_next_maint
            if has_maint_records
            else str(extra.get("cleaning_berikutnya") or "").strip()
        )
        terakhir_service_iso = (
            rel_last_maint
            if has_maint_records
            else str(extra.get("terakhir_service") or "").strip()
        )
        service_berikutnya_iso = (
            rel_next_maint
            if has_maint_records
            else str(extra.get("service_berikutnya") or "").strip()
        )

        kapasitas_watt_val = (
            asset.kapasitas_watt
            if ("kapasitas_watt" in extra or asset.kapasitas_watt > 0)
            else asset.kapasitas_va
        )

        attrs_out: dict[str, Any] = {
            **extra,
            "jenis": jenis_val,
            "os": os_val if os_val != "—" else "",
            "operasi_system": os_val if os_val != "—" else "",
            "ram": ram_val if ram_val != "—" else "",
            "vga": gpu_val if gpu_val != "—" else "",
            "cpu": cpu_val if cpu_val != "—" else "",
            "mainboard": mb_val if mb_val != "—" else "",
            "hdd_ssd": storage_val if storage_val != "—" else "",
            "monitor": mon_val if mon_val != "—" else "",
            "keyboard": kbd_val if kbd_val != "—" else "",
            "mouse": mouse_val if mouse_val != "—" else "",
            "merk": merk_val if merk_val != "—" else "",
            "tipe_model": tipe_val if tipe_val != "—" else "",
            "ukuran_layar": ukuran_clean,
            "resolusi_layar": res_val if res_val != "—" else "",
            "konektivitas": konektivitas_list,
            "kapasitas_watt": kapasitas_watt_val if kapasitas_watt_val > 0 else "",
            "has_maintenance_records": has_maint_records,
        }
        if kat_low == "ac":
            attrs_out["terakhir_cleaning"] = terakhir_cleaning_iso
            attrs_out["cleaning_berikutnya"] = cleaning_berikutnya_iso
        elif kat_low in ("kendaraan", "mobil", "motor"):
            attrs_out["terakhir_service"] = terakhir_service_iso
            attrs_out["service_berikutnya"] = service_berikutnya_iso

        norm_status = normalize_asset_status(asset.status, kategori=asset.kategori)
        norm_kondisi = normalize_asset_condition(asset.kondisi, kategori=asset.kategori)

        merk_ukuran_val = str(
            extra.get("merk_ukuran")
            or (
                f"{asset.merek} {asset.storage or asset.ram}".strip()
                if (asset.merek or asset.storage or asset.ram)
                else asset.nama_aset
            )
            or "—"
        )
        tipe_memori_val = str(
            extra.get("tipe_memori") or extra.get("tipe") or asset.model or "—"
        )
        jenis_aki_val = str(
            extra.get("jenis_aki") or asset.baterai or "Satu Aki"
        )
        id_pc_val = str(
            extra.get("id_pc_terhubung")
            or asset.beban_perangkat
            or asset.parent_asset_id
            or "—"
        )
        pajak_1 = str(extra.get("pajak_tahunan") or extra.get("masa_pajak") or "")
        pajak_5 = str(extra.get("pajak_5tahunan") or extra.get("masa_stnk") or "")
        if pajak_1 and pajak_5:
            pajak_disp = f"{format_date_id(pajak_1)} / {format_date_id(pajak_5)}"
        elif pajak_1:
            pajak_disp = format_date_id(pajak_1)
        else:
            pajak_disp = "—"

        custom_vals_raw = extra.get("custom_values")
        custom_vals = dict(custom_vals_raw) if isinstance(custom_vals_raw, dict) else {}
        custom_tbl_name = str(extra.get("kategori_kustom") or "").strip()
        is_lainnya = (asset.kategori or "").strip().lower() in ("lainnya", "aset lain")
        loc_display = (
            normalize_custom_location(asset.lokasi)
            if is_lainnya
            else normalize_location_display(asset.lokasi)
        )

        return cls(
            id=asset.id or 0,
            id_aset=asset.id_aset,
            asset_tag=asset.asset_tag or asset.id_aset,
            nama_aset=asset.nama_aset,
            nama=asset.nama or asset.nama_aset,
            kategori=asset.kategori,
            category_id=asset.category_id,
            custom_table_id=asset.custom_table_id,
            custom_table_name=custom_tbl_name,
            custom_values=custom_vals,
            category_group=_resolve_category_group(asset.kategori),
            peran=jenis_val,
            parent_asset_id=asset.parent_asset_id,
            merek=asset.merek,
            merk=merk_val,
            model=asset.model,
            tipe_model=tipe_val,
            serial_number=sn_val,
            sn_pid=sn_val if sn_val != "-" else "—",
            kepemilikan=kepemilikan_val,
            lokasi=loc_display,
            detail_lokasi=asset.detail_lokasi,
            ruangan=str(extra.get("ruangan") or asset.detail_lokasi or "—"),
            penanggung_jawab=pemakai_val,
            pengguna=pemakai_val,
            digunakan_oleh=pemakai_val,
            status=norm_status,
            kondisi=norm_kondisi,
            tanggal_masuk=tgl,
            tanggal_perolehan=tgl,
            tanggal_masuk_gudang=tgl,
            tanggal_keluar_gudang=tgl_keluar,
            tanggal_masuk_display=format_date_id(tgl),
            tanggal_keluar_display=format_date_id(tgl_keluar),
            nilai_perolehan=asset.nilai_perolehan,
            vendor=asset.vendor,
            garansi_sampai=garansi_iso,
            purchase_item_id=asset.purchase_item_id,
            tracking=asset.tracking
            or resolve_tracking_mode(asset.kategori, asset.nilai_perolehan),
            qty=asset.qty or 1,
            specs=attrs_out,
            terkait_chips=terkait_chips,
            related_counts=related_counts,
            has_maintenance_records=has_maint_records,
            jenis=jenis_val,
            processor=asset.processor,
            cpu=cpu_val,
            motherboard=asset.motherboard,
            mainboard=mb_val,
            ram=ram_val,
            storage=asset.storage,
            hdd_ssd=storage_val,
            gpu=asset.gpu,
            vga=gpu_val,
            os=os_val,
            operasi_system=os_val,
            monitor=mon_val,
            keyboard=kbd_val,
            mouse=mouse_val,
            watt=asset.watt,
            ukuran_layar=ukuran_clean,
            ukuran_layar_display=ukuran_disp,
            resolusi=asset.resolusi,
            resolusi_layar=res_val,
            panel=asset.panel,
            port_display=asset.port_display,
            konektivitas=konektivitas_list,
            kapasitas_va=asset.kapasitas_va,
            kapasitas_watt=kapasitas_watt_val,
            baterai=asset.baterai,
            jumlah_baterai=asset.jumlah_baterai,
            beban_perangkat=asset.beban_perangkat,
            ip_address=asset.ip_address,
            mac_address=asset.mac_address,
            koneksi=asset.koneksi,
            catatan=asset.catatan or "—",
            attributes=attrs_out,
            merk_ukuran=merk_ukuran_val,
            tipe_memori=tipe_memori_val,
            jenis_aki=jenis_aki_val,
            id_pc_terhubung=id_pc_val,
            terakhir_cleaning=format_date_id(terakhir_cleaning_iso),
            cleaning_berikutnya=format_date_id(cleaning_berikutnya_iso),
            jenis_kendaraan=str(
                extra.get("jenis_kendaraan")
                or (
                    asset.kategori
                    if asset.kategori in ("Mobil", "Motor")
                    else "—"
                )
            ),
            merk_tipe=str(
                extra.get("merk_tipe")
                or f"{asset.merek} {asset.model}".strip()
                or asset.nama_aset
            ),
            plat_nomor=str(
                extra.get("plat_nomor")
                or extra.get("nomor_polisi")
                or (sn_val if sn_val != "-" else "—")
            ),
            masa_berlaku_pajak=pajak_disp,
            terakhir_service=format_date_id(terakhir_service_iso),
            service_berikutnya=format_date_id(service_berikutnya_iso),
            jenis_furnitur=str(
                extra.get("jenis_furnitur")
                or (
                    asset.kategori
                    if asset.kategori in ("Meja", "Kursi", "Lemari")
                    else "—"
                )
            ),
            jenis_perangkat=str(
                extra.get("jenis_perangkat") or asset.kategori or "—"
            ),
            ip_ssid=str(extra.get("ip_ssid") or asset.ip_address or "—"),
            kategori_kustom=custom_tbl_name or "Umum",
            ringkasan_kolom_kustom=str(
                extra.get("ringkasan_kolom_kustom") or "—"
            ),
        )


class AssetPageResponse(BaseModel):
    """Respons daftar aset berhalaman beserta tab_counts, category_counts, summary, & KPI."""

    items: list[AssetPublic]
    total: int
    page: int
    page_size: int
    tab_counts: dict[str, int]
    category_counts: dict[str, int] = Field(default_factory=dict)
    group_counts: dict[str, int] = Field(default_factory=dict)
    subcategory_counts: dict[str, int] = Field(default_factory=dict)
    summary: dict[str, int]
    category_kpi: dict[str, Any] = Field(default_factory=dict)
    custom_tables: list[CustomTablePublic] = Field(default_factory=list)
