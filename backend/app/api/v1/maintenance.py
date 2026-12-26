"""Endpoint CRUD Maintenance: Jadwal, Riwayat, Penyelesaian, & Jadwal Massal (B6)."""

import calendar as py_calendar
import csv
import io
import re
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func
from sqlmodel import Session, col, select

from app.core.master_data import (
    LOCATIONS,
    get_location_filter_values,
    normalize_asset_condition,
    normalize_asset_status,
    normalize_location_display,
)
from app.deps import AdminUserDep, CurrentUserDep, EditorUserDep, PageParamsDep, SessionDep
from app.models.asset import Asset
from app.models.base import utcnow
from app.models.maintenance import (
    MAINTENANCE_CATEGORY_TO_ASSET_CATEGORIES,
    Maintenance,
    MaintenanceTemplate,
    Vendor,
    match_maintenance_category,
    normalize_maintenance_category,
)
from app.schemas.finance import VALID_BILLING_CYCLES, advance_due_date
from app.schemas.maintenance import (
    VALID_MAINTENANCE_STATUSES,
    VALID_MAINTENANCE_TYPES,
    VALID_PRIORITIES,
    BulkMaintenanceRequest,
    BulkMaintenanceResponse,
    MaintenanceCompleteRequest,
    MaintenanceCreate,
    MaintenancePageResponse,
    MaintenancePublic,
    MaintenanceUpdate,
    normalize_maintenance_cycle,
)

router = APIRouter()

MNT_CODE_PATTERN = re.compile(r"^MNT-(\d+)$")


def generate_next_maintenance_code(session: Session) -> str:
    """Menghasilkan kode otomatis MNT-001, MNT-002, dst."""
    existing = session.exec(
        select(Maintenance.kode_maintenance).where(col(Maintenance.kode_maintenance).like("MNT-%"))
    ).all()
    max_num = 0
    for code in existing:
        match = MNT_CODE_PATTERN.match(code.strip().upper())
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"MNT-{max_num + 1:03d}"


def _resolve_asset(session: Session, id_aset: str) -> Asset:
    asset = session.exec(
        select(Asset).where(
            func.lower(Asset.id_aset) == id_aset.strip().lower(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Aset dengan kode '{id_aset}' tidak ditemukan",
        )
    return asset


def _advance_maintenance_date(base: date, siklus: str) -> date:
    """Menghitung tanggal jatuh tempo berikutnya untuk siklus standar maupun kustom."""
    clean = (siklus or "").strip()
    if clean in VALID_BILLING_CYCLES:
        return advance_due_date(base, VALID_BILLING_CYCLES[clean])
    match = re.fullmatch(r"(\d+)\s*(hari|minggu|bulan|tahun)", clean, re.IGNORECASE)
    if match:
        return _add_interval_date(base, int(match.group(1)), match.group(2))
    return advance_due_date(base, clean)


def _collect_active_assets_for_maintenance(session: Session) -> dict[str, Any]:
    """Ambil katalog aset aktif, jumlah unit per kategori, lokasi, & ruangan dari menu Aset."""
    active_assets = list(
        session.exec(
            select(Asset)
            .where(col(Asset.deleted_at).is_(None))
            .order_by(col(Asset.id_aset).asc())
        ).all()
    )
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
    locations_ordered: list[str] = list(LOCATIONS)
    rooms_by_location: dict[str, list[str]] = {loc: [] for loc in LOCATIONS}
    catalog_items: list[dict[str, Any]] = []

    for a in active_assets:
        ex = {**(a.specs or {}), **(a.extra_specs or {})}
        loc_disp = normalize_location_display(a.lokasi) if a.lokasi else ""
        if loc_disp and loc_disp not in locations_ordered:
            locations_ordered.append(loc_disp)
        if loc_disp and loc_disp not in rooms_by_location:
            rooms_by_location[loc_disp] = []

        ruangan_raw = str(ex.get("ruangan") or a.detail_lokasi or "").strip()
        ruangan = "" if ruangan_raw in ("-", "—") else ruangan_raw
        if loc_disp and ruangan and ruangan not in rooms_by_location[loc_disp]:
            rooms_by_location[loc_disp].append(ruangan)

        maint_cat = normalize_maintenance_category(a.kategori, a.nama_aset)
        asset_counts[maint_cat] = asset_counts.get(maint_cat, 0) + 1

        plat_raw = str(ex.get("plat_nomor") or ex.get("nomor_polisi") or "").strip()
        plat = "" if plat_raw in ("-", "—") else plat_raw
        merk_raw = str(a.merek or ex.get("merk") or "").strip()
        merk = "" if merk_raw in ("-", "—") else merk_raw

        catalog_items.append(
            {
                "id_aset": a.id_aset,
                "nama_aset": a.nama_aset,
                "kategori": a.kategori,
                "maintenance_category": maint_cat,
                "lokasi": loc_disp,
                "ruangan": ruangan,
                "merk": merk,
                "plat_nomor": plat,
                "status": normalize_asset_status(a.status, kategori=a.kategori),
            }
        )

    for loc_key in rooms_by_location:
        rooms_by_location[loc_key].sort(key=str.lower)

    return {
        "assets": catalog_items,
        "asset_counts": asset_counts,
        "ac_count": asset_counts.get("AC", 0),
        "kendaraan_count": asset_counts.get("Kendaraan", 0),
        "locations": locations_ordered,
        "rooms_by_location": rooms_by_location,
    }


def _find_maintenance(session: Session, identifier: str) -> Maintenance:
    cleaned = identifier.strip()
    row: Maintenance | None = None
    if cleaned.isdigit():
        row = session.get(Maintenance, int(cleaned))
    if row is None:
        row = session.exec(
            select(Maintenance).where(func.lower(Maintenance.kode_maintenance) == cleaned.lower())
        ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Data maintenance tidak ditemukan",
        )
    return row


def _compute_maintenance_summary(
    all_rows: list[Maintenance],
    today: date | None = None,
) -> tuple[dict[str, int], dict[str, Any]]:
    ref_today = today or date.today()
    public_items = [MaintenancePublic.from_model(r, today=ref_today) for r in all_rows]

    total_all = len(public_items)
    jadwal_aktif = sum(1 for i in public_items if not i.is_history)
    terjadwal_count = sum(
        1 for i in public_items if i.status.lower() == "terjadwal" and not i.is_overdue
    )
    proses_count = sum(
        1 for i in public_items if i.status.lower() in ("dalam proses", "sedang dikerjakan")
    )
    overdue_count = sum(1 for i in public_items if i.is_overdue)
    selesai_count = sum(1 for i in public_items if i.status.lower() == "selesai")
    batal_count = sum(1 for i in public_items if i.status.lower() == "dibatalkan")
    riwayat_count = selesai_count + batal_count
    rutin_count = sum(1 for i in public_items if i.is_recurring and not i.is_history)
    total_biaya = sum(i.biaya for i in public_items if i.status.lower() != "dibatalkan")

    tab_counts = {
        "Semua": total_all,
        "all": total_all,
        "Jadwal": jadwal_aktif,
        "Terjadwal": terjadwal_count,
        "Dalam Proses": proses_count,
        "Terlambat": overdue_count,
        "Riwayat": riwayat_count,
        "Selesai": selesai_count,
        "Rutin": rutin_count,
    }

    segera_count = sum(
        1 for i in public_items if (not i.is_history) and (0 <= i.hari_menuju_jadwal <= 7)
    )
    tindak_lanjut_count = sum(1 for i in public_items if i.hasil == "Perlu Tindak Lanjut")

    summary: dict[str, Any] = {
        "total": total_all,
        "total_jadwal": jadwal_aktif,
        "aktif": jadwal_aktif,
        "terjadwal": terjadwal_count,
        "segera": segera_count,
        "dalam_proses": proses_count,
        "terlambat": overdue_count,
        "overdue": overdue_count,
        "tindak_lanjut": tindak_lanjut_count,
        "total_riwayat": riwayat_count,
        "selesai": selesai_count,
        "dibatalkan": batal_count,
        "jadwal_rutin": rutin_count,
        "total_biaya": total_biaya,
    }
    return tab_counts, summary


@router.get("", response_model=MaintenancePageResponse)
def list_maintenances(
    session: SessionDep,
    _: CurrentUserDep,
    page_params: PageParamsDep,
    search: str | None = Query(default=None),
    q: str | None = Query(default=None),
    tab: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    id_aset: str | None = Query(default=None),
    kategori: str | None = Query(default=None),
    lokasi: str | None = Query(default=None),
    jenis: str | None = Query(default=None),
    frekuensi: str | None = Query(default=None),
    pic: str | None = Query(default=None),
    hasil: str | None = Query(default=None),
    month: str | None = Query(default=None),
    prioritas: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    overdue_only: bool = Query(default=False),
    sort_by: str | None = Query(default=None),
    sort_dir: str | None = Query(default="asc"),
) -> MaintenancePageResponse:
    """Mengambil daftar jadwal dan riwayat maintenance berhalaman."""
    all_rows = list(
        session.exec(
            select(Maintenance).order_by(
                col(Maintenance.tanggal_jadwal).asc(),
                col(Maintenance.id).desc(),
            )
        ).all()
    )
    today = date.today()
    tab_counts, summary = _compute_maintenance_summary(all_rows, today=today)
    catalog_meta = _collect_active_assets_for_maintenance(session)
    summary["asset_counts"] = catalog_meta["asset_counts"]
    summary["ac_units"] = catalog_meta["ac_count"]
    summary["kendaraan_units"] = catalog_meta["kendaraan_count"]
    all_public = [MaintenancePublic.from_model(r, today=today) for r in all_rows]

    filtered = all_public

    keyword = (search or q or "").strip().lower()
    if keyword:
        filtered = [
            i
            for i in filtered
            if keyword in i.kode_maintenance.lower()
            or keyword in i.id_aset.lower()
            or keyword in i.nama_aset.lower()
            or keyword in i.judul.lower()
            or keyword in i.deskripsi.lower()
            or keyword in i.teknisi.lower()
            or keyword in i.tindakan.lower()
        ]

    active_tab = (tab or mode or "").strip().lower()
    if active_tab and active_tab not in ("semua", "all"):
        if active_tab in ("jadwal", "aktif", "schedule", "upcoming"):
            filtered = [i for i in filtered if not i.is_history]
        elif active_tab in ("riwayat", "history", "selesai"):
            filtered = [i for i in filtered if i.is_history]
        elif active_tab in ("terlambat", "overdue"):
            filtered = [i for i in filtered if i.is_overdue]
        elif active_tab in ("dalam proses", "proses"):
            filtered = [
                i for i in filtered if i.status.lower() in ("dalam proses", "sedang dikerjakan")
            ]
        elif active_tab in ("rutin", "recurring"):
            filtered = [i for i in filtered if i.is_recurring]

    if overdue_only:
        filtered = [i for i in filtered if i.is_overdue]

    if id_aset and id_aset.strip():
        code_clean = id_aset.strip().lower()
        filtered = [i for i in filtered if i.id_aset.lower() == code_clean]

    if kategori and kategori.strip().lower() not in ("semua", "all", ""):
        filtered = [
            i
            for i in filtered
            if match_maintenance_category(i.kategori, kategori, i.nama_aset)
        ]

    if lokasi and lokasi.strip().lower() not in ("semua", "all", ""):
        loc_values = set(get_location_filter_values(lokasi))
        filtered = [
            i
            for i in filtered
            if i.lokasi.strip().lower() in loc_values
            or normalize_location_display(i.lokasi).strip().lower() in loc_values
        ]

    if jenis and jenis.strip().lower() not in ("semua", "all", ""):
        j_clean = jenis.strip().lower()
        filtered = [i for i in filtered if i.jenis_maintenance.lower() == j_clean]

    if prioritas and prioritas.strip().lower() not in ("semua", "all", ""):
        p_clean = prioritas.strip().lower()
        filtered = [i for i in filtered if i.prioritas.lower() == p_clean]

    if frekuensi and frekuensi.strip().lower() not in ("semua", "all", ""):
        f_clean = VALID_BILLING_CYCLES.get(frekuensi.strip(), frekuensi.strip()).lower()
        filtered = [i for i in filtered if i.siklus.lower() == f_clean]

    if pic and pic.strip().lower() not in ("semua", "all", ""):
        pic_clean = pic.strip().lower()
        filtered = [i for i in filtered if pic_clean in i.teknisi.lower()]

    if hasil and hasil.strip().lower() not in ("semua", "all", ""):
        h_clean = hasil.strip().lower()
        filtered = [i for i in filtered if i.hasil.lower() == h_clean]

    if month and month.strip().lower() not in ("semua", "all", ""):
        m_map = {
            "januari": "-01-",
            "februari": "-02-",
            "maret": "-03-",
            "april": "-04-",
            "mei": "-05-",
            "juni": "-06-",
            "juli": "-07-",
            "agustus": "-08-",
            "september": "-09-",
            "oktober": "-10-",
            "november": "-11-",
            "desember": "-12-",
        }
        m_sub = m_map.get(month.strip().lower(), month.strip())
        filtered = [i for i in filtered if m_sub in (i.tanggal_selesai or i.tanggal_jadwal)]

    if status_filter and status_filter.strip().lower() not in ("semua", "all", ""):
        st_clean = status_filter.strip().lower()
        if st_clean in ("terlambat", "overdue"):
            filtered = [i for i in filtered if i.is_overdue]
        elif st_clean == "segera":
            filtered = [
                i for i in filtered if (not i.is_history) and (0 <= i.hari_menuju_jadwal <= 7)
            ]
        else:
            filtered = [
                i
                for i in filtered
                if i.status.lower() == st_clean or i.status_efektif.lower() == st_clean
            ]

    if sort_by and sort_by.strip():
        s_key = sort_by.strip()
        rev = (sort_dir or "asc").strip().lower() == "desc"
        filtered.sort(
            key=lambda i: str(getattr(i, s_key, "") or "").lower(),
            reverse=rev,
        )

    total = len(filtered)
    paged = filtered[page_params.offset : page_params.offset + page_params.page_size]

    return MaintenancePageResponse(
        items=paged,
        total=total,
        page=page_params.page,
        page_size=page_params.page_size,
        tab_counts=tab_counts,
        summary=summary,
        kpi=summary,
    )


@router.post("/bulk", response_model=BulkMaintenanceResponse, status_code=status.HTTP_201_CREATED)
@router.post(
    "/bulk-schedule",
    response_model=BulkMaintenanceResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def create_bulk_maintenance(
    payload: BulkMaintenanceRequest,
    session: SessionDep,
    _: EditorUserDep,
) -> BulkMaintenanceResponse:
    """Membuat jadwal maintenance massal berdasarkan aset aktif dari menu Aset."""
    stmt = select(Asset).where(col(Asset.deleted_at).is_(None))

    if payload.id_assets:
        upper_codes = [c.upper() for c in payload.id_assets]
        stmt = stmt.where(func.upper(Asset.id_aset).in_(upper_codes))
    else:
        if payload.only_active_assets:
            stmt = stmt.where(
                func.lower(Asset.status).notin_(["rusak", "nonaktif", "dihapusbukukan"])
            )
        if payload.lokasi:
            loc_values = get_location_filter_values(payload.lokasi)
            if len(loc_values) == 1:
                stmt = stmt.where(func.lower(Asset.lokasi) == loc_values[0])
            elif loc_values:
                stmt = stmt.where(func.lower(Asset.lokasi).in_(loc_values))

    candidate_assets = list(session.exec(stmt.order_by(col(Asset.id_aset).asc())).all())
    target_assets: list[Asset] = []
    target_room_low = (payload.ruangan or "").strip().lower()
    for asset in candidate_assets:
        if not payload.id_assets and payload.kategori:
            if not match_maintenance_category(asset.kategori, payload.kategori, asset.nama_aset):
                continue
        if not payload.id_assets and target_room_low:
            ex = {**(asset.specs or {}), **(asset.extra_specs or {})}
            asset_room = str(ex.get("ruangan") or asset.detail_lokasi or "").strip().lower()
            if asset_room != target_room_low:
                continue
        target_assets.append(asset)

    if not target_assets:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tidak ada aset yang cocok dengan kriteria jadwal massal",
        )

    created_rows: list[Maintenance] = []
    for asset in target_assets:
        code = generate_next_maintenance_code(session)
        row = Maintenance(
            kode_maintenance=code,
            id_aset=asset.id_aset,
            nama_aset=asset.nama_aset,
            kategori=asset.kategori,
            lokasi=normalize_location_display(asset.lokasi),
            jenis_maintenance=payload.jenis_maintenance,
            prioritas=payload.prioritas,
            judul=payload.judul,
            deskripsi=payload.deskripsi.strip(),
            tindakan="",
            teknisi=payload.teknisi.strip(),
            vendor_servis="",
            biaya=0,
            tanggal_jadwal=payload.tanggal_jadwal or date.today(),
            tanggal_selesai=None,
            status="Terjadwal",
            kondisi_setelah=asset.kondisi,
            is_recurring=payload.is_recurring,
            siklus=payload.siklus,
            catatan=payload.catatan.strip(),
        )
        session.add(row)
        session.flush()
        created_rows.append(row)

    session.commit()
    for r in created_rows:
        session.refresh(r)

    return BulkMaintenanceResponse(
        created_count=len(created_rows),
        items=[MaintenancePublic.from_model(r) for r in created_rows],
    )


@router.get("/assets-catalog")
def get_maintenance_assets_catalog(
    session: SessionDep,
    _: CurrentUserDep,
    kategori: str | None = Query(default=None),
    lokasi: str | None = Query(default=None),
    ruangan: str | None = Query(default=None),
) -> dict[str, Any]:
    """Mengambil daftar aset & jumlah unit nyata langsung dari menu Aset untuk Maintenance."""
    catalog = _collect_active_assets_for_maintenance(session)
    items = list(catalog["assets"])

    if kategori and kategori.strip().lower() not in ("semua", "all", ""):
        items = [
            it
            for it in items
            if match_maintenance_category(it["kategori"], kategori, it["nama_aset"])
        ]
    if lokasi and lokasi.strip().lower() not in ("semua", "all", ""):
        loc_values = set(get_location_filter_values(lokasi))
        items = [
            it
            for it in items
            if it["lokasi"].strip().lower() in loc_values
            or normalize_location_display(it["lokasi"]).strip().lower() in loc_values
        ]
    if ruangan and ruangan.strip().lower() not in ("semua", "all", ""):
        room_low = ruangan.strip().lower()
        items = [it for it in items if (it["ruangan"] or "").strip().lower() == room_low]

    return {
        "items": items,
        "matched_count": len(items),
        "asset_counts": catalog["asset_counts"],
        "ac_count": catalog["ac_count"],
        "kendaraan_count": catalog["kendaraan_count"],
        "locations": catalog["locations"],
        "rooms_by_location": catalog["rooms_by_location"],
        "category_mapping": {
            k: list(v) for k, v in MAINTENANCE_CATEGORY_TO_ASSET_CATEGORIES.items()
        },
    }


@router.get("/{identifier}", response_model=MaintenancePublic)
def get_maintenance_detail(
    identifier: str,
    session: SessionDep,
    _: CurrentUserDep,
) -> MaintenancePublic:
    """Mengambil detail satu jadwal atau riwayat maintenance."""
    row = _find_maintenance(session, identifier)
    return MaintenancePublic.from_model(row)


@router.post("", response_model=MaintenancePublic, status_code=status.HTTP_201_CREATED)
def create_maintenance(
    payload: MaintenanceCreate,
    session: SessionDep,
    _: EditorUserDep,
) -> MaintenancePublic:
    """Membuat jadwal atau catatan riwayat maintenance tunggal."""
    asset = _resolve_asset(session, payload.id_aset)

    if payload.kode_maintenance and payload.kode_maintenance.strip():
        final_code = payload.kode_maintenance.strip().upper()
        dup = session.exec(
            select(Maintenance).where(
                func.lower(Maintenance.kode_maintenance) == final_code.lower()
            )
        ).first()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Kode maintenance '{final_code}' sudah terdaftar",
            )
    else:
        final_code = generate_next_maintenance_code(session)

    row = Maintenance(
        kode_maintenance=final_code,
        id_aset=asset.id_aset,
        nama_aset=payload.nama_aset.strip() or asset.nama_aset,
        kategori=payload.kategori.strip() or asset.kategori,
        lokasi=payload.lokasi.strip() or normalize_location_display(asset.lokasi),
        jenis_maintenance=payload.jenis_maintenance,
        prioritas=payload.prioritas,
        judul=payload.judul.strip(),
        deskripsi=payload.deskripsi.strip(),
        tindakan=payload.tindakan.strip(),
        teknisi=payload.teknisi,
        vendor_servis=payload.vendor_servis.strip(),
        biaya=payload.biaya,
        tanggal_jadwal=payload.tanggal_jadwal or date.today(),
        tanggal_selesai=payload.tanggal_selesai,
        status=payload.status,
        kondisi_setelah=payload.kondisi_setelah,
        is_recurring=bool(payload.is_recurring),
        siklus=payload.siklus,
        catatan=payload.catatan.strip(),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return MaintenancePublic.from_model(row)


def _apply_maintenance_update(
    identifier: str,
    payload: MaintenanceUpdate,
    session: Session,
) -> MaintenancePublic:
    row = _find_maintenance(session, identifier)
    data = payload.model_dump(exclude_unset=True)

    if "jenis_maintenance" in data and data["jenis_maintenance"] is not None:
        raw_t = str(data["jenis_maintenance"]).strip()
        matched_t = next(
            (t for t in VALID_MAINTENANCE_TYPES if t.lower() == raw_t.lower()),
            None,
        )
        if not matched_t:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Jenis maintenance '{raw_t}' tidak valid",
            )
        data["jenis_maintenance"] = matched_t

    if "prioritas" in data and data["prioritas"] is not None:
        raw_p = str(data["prioritas"]).strip()
        matched_p = next(
            (p for p in VALID_PRIORITIES if p.lower() == raw_p.lower()),
            None,
        )
        if not matched_p:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Prioritas '{raw_p}' tidak valid",
            )
        data["prioritas"] = matched_p

    if "status" in data and data["status"] is not None:
        raw_st = str(data["status"]).strip()
        matched_st = next(
            (s for s in VALID_MAINTENANCE_STATUSES if s.lower() == raw_st.lower()),
            None,
        )
        if not matched_st:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Status '{raw_st}' tidak valid",
            )
        data["status"] = "Terjadwal" if matched_st == "Dijadwalkan" else matched_st

    if "siklus" in data and data["siklus"] is not None:
        raw_c = str(data["siklus"]).strip()
        try:
            data["siklus"] = normalize_maintenance_cycle(raw_c)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    for key, val in data.items():
        if key in ("id", "kode_maintenance", "created_at") or val is None:
            continue
        if hasattr(row, key):
            setattr(row, key, val.strip() if isinstance(val, str) else val)

    if row.status == "Selesai" and row.tanggal_selesai is None:
        row.tanggal_selesai = date.today()

    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return MaintenancePublic.from_model(row)


@router.put("/{identifier}", response_model=MaintenancePublic)
def update_maintenance_put(
    identifier: str,
    payload: MaintenanceUpdate,
    session: SessionDep,
    _: EditorUserDep,
) -> MaintenancePublic:
    """Memperbarui data jadwal/riwayat maintenance (PUT)."""
    return _apply_maintenance_update(identifier, payload, session)


@router.patch("/{identifier}", response_model=MaintenancePublic)
def update_maintenance_patch(
    identifier: str,
    payload: MaintenanceUpdate,
    session: SessionDep,
    _: EditorUserDep,
) -> MaintenancePublic:
    """Memperbarui sebagian data jadwal/riwayat maintenance (PATCH)."""
    return _apply_maintenance_update(identifier, payload, session)


@router.post("/{identifier}/complete", response_model=MaintenancePublic)
def complete_maintenance(
    identifier: str,
    session: SessionDep,
    _: EditorUserDep,
    payload: MaintenanceCompleteRequest | None = None,
) -> MaintenancePublic:
    """Menandai jadwal maintenance selesai, memperbarui aset, & membuat jadwal baru."""
    row = _find_maintenance(session, identifier)
    req = payload or MaintenanceCompleteRequest()
    done_date = req.tanggal_selesai or date.today()

    row.status = "Selesai"
    row.tanggal_selesai = done_date
    if req.tindakan is not None:
        row.tindakan = req.tindakan.strip()
    elif req.hasil is not None:
        row.tindakan = req.hasil.strip()

    if req.teknisi is not None:
        row.teknisi = req.teknisi.strip()
    elif req.pic is not None:
        row.teknisi = req.pic.strip()
    elif req.dikerjakan_oleh is not None:
        row.teknisi = req.dikerjakan_oleh.strip()

    if req.biaya is not None:
        row.biaya = req.biaya
    if req.catatan is not None:
        row.catatan = req.catatan.strip()
    if req.kondisi_setelah is not None:
        resolved_kondisi = req.kondisi_setelah
    elif req.hasil and "tindak lanjut" in req.hasil.lower():
        resolved_kondisi = "Perlu Pengecekan"
    else:
        resolved_kondisi = "Baik"
    row.kondisi_setelah = resolved_kondisi
    row.updated_at = utcnow()
    session.add(row)

    # Sinkronkan kondisi & status aset hanya bila dikirim eksplisit (tidak mengubah diam-diam)
    asset = session.exec(
        select(Asset).where(
            func.lower(Asset.id_aset) == row.id_aset.lower(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if asset is not None:
        asset_changed = False
        if "kondisi_setelah" in req.model_fields_set and req.kondisi_setelah:
            asset.kondisi = normalize_asset_condition(
                req.kondisi_setelah, kategori=asset.kategori
            )
            asset_changed = True
        if "status_aset_setelah" in req.model_fields_set and req.status_aset_setelah:
            asset.status = normalize_asset_status(
                req.status_aset_setelah, kategori=asset.kategori
            )
            asset_changed = True
        if asset_changed:
            asset.updated_at = utcnow()
            session.add(asset)

    session.flush()

    # Bila jadwal rutin berulang, buat jadwal periode berikutnya secara otomatis
    if row.is_recurring and req.create_next_schedule and row.siklus != "Sekali":
        if req.next_due_date is not None:
            next_date = req.next_due_date
        else:
            base_date = (
                row.tanggal_jadwal
                if (req.hitung_dari or "").strip().lower() == "tanggal_jadwal"
                else done_date
            )
            next_date = _advance_maintenance_date(base_date, row.siklus)
        next_code = generate_next_maintenance_code(session)
        next_row = Maintenance(
            kode_maintenance=next_code,
            id_aset=row.id_aset,
            nama_aset=row.nama_aset,
            kategori=row.kategori,
            lokasi=row.lokasi,
            jenis_maintenance=row.jenis_maintenance,
            prioritas=row.prioritas,
            judul=row.judul,
            deskripsi=row.deskripsi,
            tindakan="",
            teknisi=row.teknisi,
            vendor_servis=row.vendor_servis,
            biaya=0,
            tanggal_jadwal=next_date,
            tanggal_selesai=None,
            status="Terjadwal",
            kondisi_setelah=resolved_kondisi,
            is_recurring=True,
            siklus=row.siklus,
            catatan=row.catatan,
        )
        session.add(next_row)

    session.commit()
    session.refresh(row)
    return MaintenancePublic.from_model(row)


@router.delete("/{identifier}")
def delete_maintenance(
    identifier: str,
    session: SessionDep,
    _: AdminUserDep,
) -> dict[str, Any]:
    """Menghapus jadwal/riwayat maintenance (hanya Administrator)."""
    row = _find_maintenance(session, identifier)
    deleted_code = row.kode_maintenance
    deleted_id = row.id
    session.delete(row)
    session.commit()
    return {"status": "ok", "id": deleted_id, "kode_maintenance": deleted_code}


INITIAL_TEMPLATES_SEED: list[dict[str, Any]] = [
    {
        "nama": "PC",
        "kategori_objek": "PC & Server",
        "kegiatan": "Pembersihan debu internal & ganti thermal paste",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "interval_pemakaian": None,
        "checklist": [
            "Bersihkan kipas & heatsink",
            "Cek suhu CPU",
            "Rapikan manajemen kabel",
        ],
        "pelaksana_default": "Internal",
    },
    {
        "nama": "Server",
        "kategori_objek": "PC & Server",
        "kegiatan": "Pembersihan debu heatsink & verifikasi snapshot VM",
        "jenis": "Preventif",
        "interval_nilai": 1,
        "interval_satuan": "bulan",
        "interval_pemakaian": None,
        "checklist": [
            "Bersihkan filter udara",
            "Cek kesehatan SMART disk",
            "Verifikasi backup VM",
        ],
        "pelaksana_default": "Internal",
    },
    {
        "nama": "UPS",
        "kategori_objek": "UPS",
        "kegiatan": "Cek voltase aki & kalibrasi beban",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "interval_pemakaian": None,
        "checklist": [
            "Ukur voltase baterai",
            "Uji backup saat beban penuh",
            "Cek terminal aki",
        ],
        "pelaksana_default": "Internal",
    },
    {
        "nama": "AC",
        "kategori_objek": "AC",
        "kegiatan": "Cuci AC (cleaning)",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "interval_pemakaian": None,
        "checklist": [
            "Cuci indoor",
            "Cuci outdoor",
            "Cek freon / tekanan",
            "Cek saluran pembuangan",
        ],
        "pelaksana_default": "Vendor",
    },
    {
        "nama": "Genset",
        "kategori_objek": "Genset",
        "kegiatan": "Pemanasan mesin, cek solar, oli & aki starter Krisbow KRPI80",
        "jenis": "Inspeksi",
        "interval_nilai": 1,
        "interval_satuan": "bulan",
        "interval_pemakaian": 250,
        "checklist": [
            "Cek level oli & solar",
            "Cek tegangan aki starter",
            "Pemanasan tanpa beban 15 menit",
        ],
        "pelaksana_default": "Internal",
    },
    {
        "nama": "Jaringan",
        "kategori_objek": "Jaringan",
        "kegiatan": "Backup konfigurasi MikroTik & cek redaman fiber optic",
        "jenis": "Preventif",
        "interval_nilai": 1,
        "interval_satuan": "bulan",
        "interval_pemakaian": None,
        "checklist": [
            "Export backup RouterOS",
            "Cek port switch & suhu",
            "Cek log trafik",
        ],
        "pelaksana_default": "Internal",
    },
    {
        "nama": "Kendaraan",
        "kategori_objek": "Kendaraan",
        "kegiatan": "Servis berkala & ganti oli mesin",
        "jenis": "Preventif",
        "interval_nilai": 3,
        "interval_satuan": "bulan",
        "interval_pemakaian": 5000,
        "checklist": [
            "Ganti oli mesin",
            "Cek rem & ban",
            "Cek lampu & kelistrikan",
        ],
        "pelaksana_default": "Vendor",
    },
    {
        "nama": "Fasilitas",
        "kategori_objek": "Fasilitas",
        "kegiatan": "Inspeksi instalasi listrik & APAR gedung",
        "jenis": "Inspeksi",
        "interval_nilai": 6,
        "interval_satuan": "bulan",
        "interval_pemakaian": None,
        "checklist": ["Cek tekanan tabung APAR", "Cek panel MCB utama"],
        "pelaksana_default": "Internal",
    },
]


def _add_interval_date(base: date, nilai: int, satuan: str) -> date:
    val = max(1, nilai or 1)
    u = (satuan or "bulan").strip().lower()
    if u in ("hari", "day", "harian"):
        return base + timedelta(days=val)
    if u in ("minggu", "week", "mingguan"):
        return base + timedelta(days=val * 7)
    months = val * 12 if u in ("tahun", "tahunan") else val
    m_idx = base.month - 1 + months
    yr = base.year + m_idx // 12
    mn = m_idx % 12 + 1
    max_d = py_calendar.monthrange(yr, mn)[1]
    return date(yr, mn, min(base.day, max_d))


def _ensure_templates_and_locations(session: Session) -> None:
    if session.exec(select(MaintenanceTemplate.id).limit(1)).first() is None:
        for t in INITIAL_TEMPLATES_SEED:
            session.add(
                MaintenanceTemplate(
                    nama=t["nama"],
                    kategori_objek=t["kategori_objek"],
                    kegiatan=t["kegiatan"],
                    jenis=t["jenis"],
                    interval_nilai=t["interval_nilai"],
                    interval_satuan=t["interval_satuan"],
                    interval_pemakaian=t["interval_pemakaian"],
                    checklist=t["checklist"],
                    pelaksana_default=t["pelaksana_default"],
                )
            )
        session.commit()

    if session.exec(select(Vendor.id).limit(1)).first() is None:
        for v_nama, v_layanan in [
            ("Teknisi AC", "Cuci & Servis AC"),
            ("Vendor Genset Krisbow", "Servis Genset & Panel ATS"),
            ("Bengkel Resmi", "Servis Kendaraan Operasional"),
        ]:
            session.add(Vendor(nama=v_nama, jenis_layanan=v_layanan))
        session.commit()

@router.get("/templates/meta")
def get_maintenance_templates_and_meta(
    session: SessionDep,
    _: CurrentUserDep,
) -> dict[str, Any]:
    """Mengambil template, vendor, lokasi, ruangan, dan katalog aset nyata dari menu Aset."""
    _ensure_templates_and_locations(session)
    templates = list(
        session.exec(
            select(MaintenanceTemplate).order_by(col(MaintenanceTemplate.id).asc())
        ).all()
    )
    vendors = list(
        session.exec(select(Vendor).order_by(col(Vendor.id).asc())).all()
    )
    catalog = _collect_active_assets_for_maintenance(session)
    return {
        "templates": [
            {
                "id": t.id,
                "nama": t.nama,
                "kategori_objek": t.kategori_objek,
                "kegiatan": t.kegiatan,
                "jenis": t.jenis,
                "interval_nilai": t.interval_nilai,
                "interval_satuan": t.interval_satuan,
                "interval_pemakaian": t.interval_pemakaian,
                "checklist": t.checklist,
                "pelaksana_default": t.pelaksana_default,
            }
            for t in templates
        ],
        "vendors": [
            {"id": v.id, "nama": v.nama, "jenis_layanan": v.jenis_layanan}
            for v in vendors
        ],
        "locations": catalog["locations"],
        "rooms_by_location": catalog["rooms_by_location"],
        "assets": catalog["assets"],
        "asset_counts": catalog["asset_counts"],
        "ac_count": catalog["ac_count"],
        "kendaraan_count": catalog["kendaraan_count"],
    }


@router.post("/import-ac-preview")
def preview_import_ac_sheet(
    payload: dict[str, Any],
    _: EditorUserDep,
) -> dict[str, Any]:
    """Pratinjau import Google Sheet AC."""
    csv_text = str(payload.get("csv_text") or "").strip()
    if not csv_text:
        return {
            "valid_count": 0,
            "error_count": 1,
            "valid_rows": [],
            "errors": [{"row": 1, "reason": "CSV kosong"}],
        }

    first_line = csv_text.split("\n", 1)[0]
    delim = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = list(csv.DictReader(io.StringIO(csv_text), delimiter=delim))

    valid_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for idx, r in enumerate(reader, start=2):
        norm = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        lokasi = norm.get("lokasi") or norm.get("kantor") or ""
        ruangan = norm.get("jenis ruangan") or norm.get("ruangan") or ""
        jml_str = norm.get("jumlah ac") or norm.get("jumlah") or "1"
        tgl_raw = (
            norm.get("tanggal cuci terakhir")
            or norm.get("terakhir dikerjakan")
            or ""
        )
        int_str = norm.get("interval (bulan)") or norm.get("interval") or "3"

        if not lokasi or not ruangan:
            errors.append(
                {"row": idx, "reason": "Kolom Lokasi dan Jenis Ruangan wajib diisi"}
            )
            continue

        parsed_last: date | None = None
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                parsed_last = datetime.strptime(tgl_raw, fmt).date()
                break
            except ValueError:
                continue
        if parsed_last is None:
            errors.append(
                {
                    "row": idx,
                    "reason": (
                        f"Format Tanggal Cuci Terakhir '{tgl_raw}' tidak valid "
                        "(gunakan dd/mm/yyyy)"
                    ),
                }
            )
            continue

        digits_jml = re.sub(r"[^\d]", "", jml_str)
        digits_int = re.sub(r"[^\d]", "", int_str)
        jml_val = int(digits_jml) if digits_jml else 1
        int_val = int(digits_int) if digits_int else 3
        next_due = _add_interval_date(parsed_last, int_val, "bulan")

        valid_rows.append(
            {
                "row": idx,
                "lokasi": lokasi,
                "ruangan": ruangan,
                "jumlah_unit_manual": jml_val,
                "last_done_at": parsed_last.isoformat(),
                "interval_nilai": int_val,
                "interval_satuan": "bulan",
                "next_due_at": next_due.isoformat(),
                "kegiatan": "Cuci AC (cleaning)",
                "pelaksana_tipe": "Vendor",
                "pelaksana_nama": "Teknisi AC",
            }
        )

    return {
        "valid_count": len(valid_rows),
        "error_count": len(errors),
        "valid_rows": valid_rows,
        "errors": errors,
    }

