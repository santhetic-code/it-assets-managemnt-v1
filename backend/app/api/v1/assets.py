"""Endpoint CRUD Aset TI, pencarian, filter, dan generator ID otomatis."""

import csv
import io
import re
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import and_, func, or_
from sqlmodel import Session, col, select

from app.api.v1.credentials import can_access_credential, resolve_viewer_context
from app.core.master_data import (
    CATEGORY_TREE,
    get_location_filter_values,
    get_prefix_for_category,
    normalize_asset_condition,
    normalize_asset_status,
    normalize_location_display,
)
from app.deps import AdminUserDep, CurrentUserDep, EditorUserDep, PageParamsDep, SessionDep
from app.models.asset import Asset, AssetLink, AssetMovement, Category, CustomAssetTable
from app.models.base import utcnow
from app.models.credential import Credential
from app.models.finance import Purchase
from app.models.ip_allocation import IPAllocation
from app.models.maintenance import (
    Maintenance,
    get_maintenance_completed_date,
    is_maintenance_cancelled,
    is_maintenance_done,
    is_maintenance_open,
)
from app.schemas.asset import (
    FORBIDDEN_FIELDS,
    AssetCreate,
    AssetPageResponse,
    AssetPublic,
    AssetUpdate,
    CustomColumnDef,
    CustomTableColumnAdd,
    CustomTableCreate,
    CustomTableListResponse,
    CustomTablePublic,
    CustomTableUpdate,
    _clean_serial_number,
    _parse_nonneg_int,
    _resolve_category_group,
    _validate_location,
    build_custom_summary,
    extract_semantic_custom_fields,
    format_custom_value_display,
    normalize_custom_location,
    slugify_custom_key,
    validate_and_coerce_custom_values,
)
from app.schemas.audit import record_audit_log

router = APIRouter()

ID_PATTERN = re.compile(r"^([A-Z]+)-(\d+)$")

SLUG_TO_CATEGORIES: dict[str, tuple[str, ...]] = {
    "komputer": ("Komputer", "PC", "Server"),
    "laptop": ("Laptop",),
    "monitor": ("Monitor",),
    "keyboard-mouse": ("Keyboard & Mouse", "Keyboard", "Mouse"),
    "ssd-hdd": ("SSD & HDD", "SSD", "HDD", "SSD/HDD"),
    "ram": ("RAM",),
    "ups": ("UPS",),
    "ac": ("AC",),
    "cctv": ("CCTV",),
    "kendaraan": ("Kendaraan", "Mobil", "Motor"),
    "furnitur": ("Furnitur", "Meja", "Kursi", "Lemari"),
    "jaringan": (
        "Jaringan",
        "Router",
        "Switch",
        "Router/Switch",
        "Access Point",
    ),
    "lainnya": ("Lainnya", "Aset lain"),
}


def generate_next_asset_id(
    session: Session,
    kategori: str,
    jenis: str | None = None,
) -> str:
    """Menghasilkan ID aset otomatis berikutnya dengan transaksi lock (termasuk soft-deleted)."""
    effective_kategori = (
        "Server"
        if kategori.strip().lower() == "komputer" and (jenis or "").strip().lower() == "server"
        else kategori
    )
    prefix = get_prefix_for_category(effective_kategori)
    # Lock baris kategori jika ada untuk mencegah race condition saat 2 user simpan bersamaan
    session.exec(select(Category).where(col(Category.kode) == prefix).with_for_update()).first()

    # Sertakan semua baris (termasuk deleted_at IS NOT NULL) agar ID tidak pernah dipakai ulang
    existing_ids = session.exec(
        select(Asset.id_aset).where(col(Asset.id_aset).like(f"{prefix}-%"))
    ).all()

    max_num = 0
    for code in existing_ids:
        match = ID_PATTERN.match(code.strip().upper())
        if match and match.group(1) == prefix:
            max_num = max(max_num, int(match.group(2)))

    return f"{prefix}-{max_num + 1:03d}"


def _check_duplicate_sn(
    session: Session,
    serial_number: str | None,
    exclude_asset_id: int | None = None,
) -> None:
    """Menolak serial_number yang sudah dipakai aset lain dengan HTTP 409 Conflict."""
    if not serial_number:
        return

    stmt = select(Asset).where(
        func.lower(Asset.serial_number) == serial_number.lower(),
        col(Asset.deleted_at).is_(None),
    )
    if exclude_asset_id is not None:
        stmt = stmt.where(Asset.id != exclude_asset_id)

    conflict = session.exec(stmt).first()
    if conflict is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Serial number '{serial_number}' sudah terdaftar pada aset {conflict.id_aset}"
            ),
        )


_MAINTENANCE_LOCKED_ATTRS = frozenset(
    {
        "terakhir_cleaning",
        "cleaning_berikutnya",
        "terakhir_service",
        "service_berikutnya",
        "has_maintenance_records",
    }
)


def _compute_asset_maintenance_dates(
    session: Session,
    asset_tags: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Hitung tanggal Terakhir (selesai terbaru) & Berikutnya (jadwal terbuka terdekat)."""
    tags_upper = {t.strip().upper() for t in asset_tags if t and t.strip()} if asset_tags else None
    if asset_tags is not None and not tags_upper:
        return {}

    rows = list(
        session.exec(
            select(Maintenance).order_by(col(Maintenance.tanggal_jadwal).asc())
        ).all()
    )
    summary_by_tag: dict[str, dict[str, Any]] = {}
    for m in rows:
        if not m.id_aset or is_maintenance_cancelled(m.status):
            continue
        m_tag = m.id_aset.strip().upper()
        if tags_upper is not None and m_tag not in tags_upper:
            continue
        entry = summary_by_tag.setdefault(
            m_tag,
            {"last_date": None, "next_date": None, "has_records": True},
        )
        if is_maintenance_done(m.status):
            done_dt = get_maintenance_completed_date(m)
            if done_dt is not None and (
                entry["last_date"] is None or done_dt > entry["last_date"]
            ):
                entry["last_date"] = done_dt
        elif is_maintenance_open(m.status) and m.tanggal_jadwal is not None:
            if entry["next_date"] is None or m.tanggal_jadwal < entry["next_date"]:
                entry["next_date"] = m.tanggal_jadwal
    return summary_by_tag


def _build_relations_map(
    session: Session,
    assets: list[Asset],
) -> dict[str, dict[str, Any]]:
    """Membangun peta relasi dua arah (Monitor, UPS, IP, VM, Kredensial) untuk setiap aset."""
    all_active = list(session.exec(select(Asset).where(col(Asset.deleted_at).is_(None))).all())
    by_tag = {a.id_aset: a for a in all_active}

    # 1. Parent-child (Monitor / Komponen terpasang ke PC/Server)
    children_by_parent: dict[str, list[Asset]] = {}
    for a in all_active:
        if a.parent_asset_id:
            children_by_parent.setdefault(a.parent_asset_id, []).append(a)

    # 2. Asset Links (UPS menyuplai Server)
    links = list(session.exec(select(AssetLink)).all())
    ups_by_server: dict[str, list[str]] = {}
    server_by_ups: dict[str, list[str]] = {}
    for lnk in links:
        ups_by_server.setdefault(lnk.linked_asset_id, []).append(lnk.asset_id)
        server_by_ups.setdefault(lnk.asset_id, []).append(lnk.linked_asset_id)

    # Fallback jika asset_links belum terisi namun beban_perangkat ada pada UPS
    servers_by_name = {
        a.nama_aset.strip().upper(): a.id_aset for a in all_active if a.kategori.lower() == "server"
    }
    for a in all_active:
        if a.kategori.lower() == "ups" and a.id_aset not in server_by_ups and a.beban_perangkat:
            b_up = a.beban_perangkat.strip().upper()
            matched_srv_tag = servers_by_name.get(b_up) or servers_by_name.get(f"SERVER {b_up}")
            if not matched_srv_tag:
                for s_name, s_tag in servers_by_name.items():
                    if b_up in s_name or s_name in b_up:
                        matched_srv_tag = s_tag
                        break
            if matched_srv_tag:
                server_by_ups.setdefault(a.id_aset, []).append(matched_srv_tag)
                ups_by_server.setdefault(matched_srv_tag, []).append(a.id_aset)

    # 3. IP Fisik & VM Host
    ips = list(session.exec(select(IPAllocation)).all())
    ip_count_by_asset: dict[str, int] = {}
    vm_count_by_host: dict[str, int] = {}
    for ip_row in ips:
        if ip_row.id_aset and not ip_row.is_vm:
            ip_count_by_asset[ip_row.id_aset] = ip_count_by_asset.get(ip_row.id_aset, 0) + 1
        if ip_row.is_vm and ip_row.id_aset_host:
            vm_count_by_host[ip_row.id_aset_host] = vm_count_by_host.get(ip_row.id_aset_host, 0) + 1

    # 4. Kredensial
    creds = list(
        session.exec(
            select(Credential).where(col(Credential.deleted_at).is_(None))
        ).all()
    )
    cred_count_by_asset: dict[str, int] = {}
    for c in creds:
        if c.linked_asset_id:
            cred_count_by_asset[c.linked_asset_id] = (
                cred_count_by_asset.get(c.linked_asset_id, 0) + 1
            )

    # 5. Jadwal Maintenance (untuk AC & Kendaraan)
    maint_dates_by_tag = _compute_asset_maintenance_dates(
        session,
        asset_tags={a.id_aset for a in assets if a.id_aset},
    )

    result: dict[str, dict[str, Any]] = {}
    for a in assets:
        tag = a.id_aset
        chips: list[str] = []
        counts: dict[str, int] = {}
        monitor_label = ""
        penempatan_label = ""

        # Cek Monitor yang terpasang pada PC ini
        child_mons = [c for c in children_by_parent.get(tag, []) if c.kategori.lower() == "monitor"]
        if child_mons:
            counts["monitor"] = len(child_mons)
            chips.append(f"Monitor {len(child_mons)}")
            m0 = child_mons[0]
            uk = (m0.ukuran_layar or "24").replace('"', "").strip()
            monitor_label = f'{uk}" FHD ({m0.id_aset})'

        # Jika aset ini adalah Monitor yang terpasang di PC induk
        if a.kategori.lower() == "monitor" and a.parent_asset_id:
            counts["pc"] = 1
            chips.append("PC 1")
            penempatan_label = f"Terpasang di {a.parent_asset_id}"

        # Jika aset ini Server yang disuplai UPS
        srv_ups = ups_by_server.get(tag, [])
        if srv_ups:
            counts["ups"] = len(srv_ups)
            chips.append(f"UPS {len(srv_ups)}")

        # Jika aset ini UPS yang menyuplai Server
        ups_srvs = server_by_ups.get(tag, [])
        if ups_srvs:
            counts["server"] = len(ups_srvs)
            chips.append(f"Server {len(ups_srvs)}")
            srv_obj = by_tag.get(ups_srvs[0])
            if srv_obj:
                penempatan_label = f"Menyuplai {srv_obj.nama_aset}"

        # IP, VM, Kredensial
        ip_cnt = ip_count_by_asset.get(tag, 0) or (1 if a.ip_address else 0)
        if ip_cnt > 0:
            counts["ip"] = ip_cnt
            chips.append(f"IP {ip_cnt}")

        vm_cnt = vm_count_by_host.get(tag, 0)
        if vm_cnt > 0:
            counts["vm"] = vm_cnt
            chips.append(f"VM {vm_cnt}")

        cred_cnt = cred_count_by_asset.get(tag, 0)
        if cred_cnt > 0:
            counts["kredensial"] = cred_cnt
            chips.append(f"Kredensial {cred_cnt}")

        m_info = maint_dates_by_tag.get(tag.upper(), {})
        last_dt = m_info.get("last_date")
        next_dt = m_info.get("next_date")
        result[tag] = {
            "terkait_chips": chips,
            "related_counts": counts,
            "monitor_label": monitor_label,
            "penempatan_label": penempatan_label,
            "has_maintenance_records": bool(m_info.get("has_records", False)),
            "last_maintenance_date": last_dt.isoformat() if isinstance(last_dt, date) else "",
            "next_maintenance_date": next_dt.isoformat() if isinstance(next_dt, date) else "",
        }
    return result


def _compute_counts_and_summary(
    session: Session,
) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    """Menghitung tab_counts, summary (termasuk 4 kartu Artboard 10), dan category_counts."""
    today = date.today()
    soon_limit = today + timedelta(days=30)

    all_assets = list(session.exec(select(Asset).where(col(Asset.deleted_at).is_(None))).all())
    total_all = len(all_assets)

    tab_counts: dict[str, int] = {"Semua": total_all, "all": total_all}
    summary: dict[str, int] = {
        "total": total_all,
        "aktif": 0,
        "gudang": 0,
        "perbaikan": 0,
        "rusak": 0,
        "perlu_perhatian": 0,
        "garansi_segera_habis": 0,
        "belum_terhubung_pembelian": 0,
    }

    for a in all_assets:
        kat = a.kategori
        tab_counts[kat] = tab_counts.get(kat, 0) + 1
        grp_name = _resolve_category_group(kat)
        tab_counts[grp_name] = tab_counts.get(grp_name, 0) + 1

        st_norm = normalize_asset_status(a.status, kategori=a.kategori)
        kd_norm = normalize_asset_condition(a.kondisi, kategori=a.kategori)

        if st_norm in ("Digunakan", "Aktif"):
            summary["aktif"] += 1
        elif st_norm in ("Cadangan", "Tidak Digunakan", "Backup"):
            summary["gudang"] += 1
        elif st_norm in ("Dalam Perbaikan", "Perbaikan"):
            summary["perbaikan"] += 1
        elif st_norm in ("Rusak", "Dihapusbukukan"):
            summary["rusak"] += 1

        if st_norm in ("Dalam Perbaikan", "Perbaikan", "Rusak") or kd_norm in (
            "Perlu Servis",
            "Rusak",
            "Rusak Ringan",
            "Rusak Berat",
        ):
            summary["perlu_perhatian"] += 1

        if a.garansi_sampai and today <= a.garansi_sampai <= soon_limit:
            summary["garansi_segera_habis"] += 1

        if a.purchase_item_id is None:
            summary["belum_terhubung_pembelian"] += 1

    tab_counts["Operasional"] = sum(
        1
        for a in all_assets
        if a.kategori in ("Komputer", "PC", "Laptop")
        and normalize_asset_status(a.status, kategori=a.kategori)
        not in ("Cadangan", "Tidak Digunakan", "Backup")
    )
    tab_counts["Backup"] = sum(
        1
        for a in all_assets
        if a.kategori in ("Komputer", "PC", "Laptop", "Server")
        and (
            normalize_asset_status(a.status, kategori=a.kategori)
            in ("Cadangan", "Tidak Digunakan", "Backup")
            or "BACKUP" in a.nama_aset.upper()
        )
    )

    category_counts: dict[str, int] = {"all": total_all}
    for slug_key, cat_tuple in SLUG_TO_CATEGORIES.items():
        low_set = {c.lower() for c in cat_tuple}
        category_counts[slug_key] = sum(
            1 for a in all_assets if (a.kategori or "").strip().lower() in low_set
        )
    category_counts["pc"] = sum(
        1
        for a in all_assets
        if (a.kategori or "").strip().lower() in ("pc", "laptop")
    )
    category_counts["server"] = sum(
        1 for a in all_assets if (a.kategori or "").strip().lower() == "server"
    )

    return tab_counts, summary, category_counts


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

_MONTH_NUM_TO_SHORT: dict[int, str] = {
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


def _format_full_date_id(raw: Any) -> str:
    """Format tanggal ke 'DD MMM YYYY' (mis. '09 Nov 2026')."""
    parsed = _parse_date_value(raw)
    if parsed is None:
        text = str(raw or "").strip()
        return text if text and text not in ("-", "—") else "—"
    month_short = _MONTH_NUM_TO_SHORT.get(parsed.month, str(parsed.month))
    return f"{parsed.day:02d} {month_short} {parsed.year}"


def _format_location_names(locations: set[str]) -> str:
    """Format himpunan nama blok menjadi string alami (mis. 'Blok 12 & Blok 14')."""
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


def _compute_category_kpi(
    session: Session,
    slug: str,
    today: date | None = None,
) -> dict[str, Any]:
    """Hitung KPI Cards untuk 13 menu aset dari SELURUH data kategori (tanpa filter/paginasi)."""
    clean_slug = (slug or "").strip().lower()
    if clean_slug not in SLUG_TO_CATEGORIES:
        return {"count": 0}

    ref_today = today or date.today()
    allowed_low = [c.lower() for c in SLUG_TO_CATEGORIES[clean_slug]]
    cat_assets = list(
        session.exec(
            select(Asset)
            .where(
                col(Asset.deleted_at).is_(None),
                func.lower(Asset.kategori).in_(allowed_low),
            )
            .order_by(col(Asset.id_aset).asc())
        ).all()
    )
    total = len(cat_assets)

    def _extra(a: Asset) -> dict[str, Any]:
        return {**(a.specs or {}), **(a.extra_specs or {})}

    def _clean_text(val: Any) -> str:
        s = str(val or "").strip()
        return "" if s in ("-", "—") else s

    def _maint_dates_for_assets(
        assets_list: list[Asset],
    ) -> tuple[dict[str, date], dict[str, date], set[str]]:
        tags = {a.id_aset.strip().upper() for a in assets_list if a.id_aset}
        if not tags:
            return {}, {}, set()
        maint_info = _compute_asset_maintenance_dates(session, asset_tags=tags)
        last_map: dict[str, date] = {}
        next_map: dict[str, date] = {}
        has_any: set[str] = set()
        for m_tag, entry in maint_info.items():
            if entry.get("has_records"):
                has_any.add(m_tag)
            if isinstance(entry.get("last_date"), date):
                last_map[m_tag] = entry["last_date"]
            if isinstance(entry.get("next_date"), date):
                next_map[m_tag] = entry["next_date"]
        return last_map, next_map, has_any

    if clean_slug == "komputer":
        ops = 0
        srv = 0
        bkp = 0
        for a in cat_assets:
            ex = _extra(a)
            st_low = (a.status or "").strip().lower()
            explicit = str(a.peran or ex.get("jenis") or "").strip()
            if explicit in ("Operasional", "Server", "Backup"):
                jenis = explicit
            elif st_low in ("backup", "cadangan") or "BACKUP" in a.nama_aset.upper():
                jenis = "Backup"
            elif (a.kategori or "").strip().lower() == "server":
                jenis = "Server"
            else:
                jenis = "Operasional"
            if jenis == "Server":
                srv += 1
            elif jenis == "Backup":
                bkp += 1
            else:
                ops += 1
        pct = round((ops / total) * 100) if total > 0 else 0
        return {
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
        for a in cat_assets:
            ex = _extra(a)
            u = _clean_text(a.pemakai_text or a.penanggung_jawab or ex.get("digunakan_oleh"))
            if u and u.lower() not in seen_users:
                seen_users.add(u.lower())
                users.append(u)
            loc = normalize_location_display(a.lokasi)
            if _clean_text(loc):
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
        used = 0
        port_counts: dict[str, int] = {}
        for a in cat_assets:
            st = normalize_asset_status(a.status, kategori=a.kategori)
            if st == "Digunakan":
                used += 1
            ex = _extra(a)
            raw_kon = ex.get("konektivitas")
            ports: list[str] = []
            if isinstance(raw_kon, list):
                ports = [str(x).strip() for x in raw_kon if str(x).strip()]
            elif raw_kon:
                ports = [p.strip() for p in str(raw_kon).split(",") if p.strip()]
            elif a.port_display:
                ports = [p.strip() for p in a.port_display.split(",") if p.strip()]
            for p in {x.upper(): x for x in ports}.values():
                p_norm = "HDMI" if p.upper() == "HDMI" else p
                port_counts[p_norm] = port_counts.get(p_norm, 0) + 1
        bkp = total - used
        pct = round((used / total) * 100) if total > 0 else 0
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
        used = sum(
            1
            for a in cat_assets
            if normalize_asset_status(a.status, kategori=a.kategori) == "Digunakan"
        )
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
        _, next_maint_map, has_maint_set = _maint_dates_for_assets(cat_assets)
        soon = 0
        overdue = 0
        for a in cat_assets:
            tag_u = a.id_aset.strip().upper()
            ex = _extra(a)
            next_dt = (
                next_maint_map.get(tag_u)
                if tag_u in has_maint_set
                else _parse_date_value(ex.get("cleaning_berikutnya"))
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
        for a in cat_assets:
            st = normalize_asset_status(a.status, kategori="CCTV")
            if st == "Aktif":
                aktif += 1
            elif st == "Perbaikan":
                perbaikan += 1
            elif st == "Rusak":
                rusak += 1
        pct = round((aktif / total) * 100) if total > 0 else 0
        return {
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
        last_maint_map, next_maint_map, has_maint_set = _maint_dates_for_assets(cat_assets)
        tax_candidates: list[tuple[date, str, str]] = []
        next_srv_candidates: list[tuple[date, str]] = []
        last_srv_candidates: list[tuple[date, str]] = []
        safe_tax_units = 0

        for a in cat_assets:
            tag_u = a.id_aset.strip().upper()
            ex = _extra(a)
            plat = (
                _clean_text(ex.get("plat_nomor"))
                or _clean_text(ex.get("nomor_polisi"))
                or _clean_text(a.serial_number)
                or a.id_aset
            )
            dt_1 = _parse_date_value(ex.get("pajak_tahunan") or ex.get("masa_pajak"))
            dt_5 = _parse_date_value(ex.get("pajak_5tahunan") or ex.get("masa_stnk"))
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
                else _parse_date_value(ex.get("service_berikutnya"))
            )
            last_srv = (
                last_maint_map.get(tag_u)
                if tag_u in has_maint_set
                else _parse_date_value(ex.get("terakhir_service"))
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
            tax_sub = f"{nearest_plat} · {nearest_kind} ({_format_full_date_id(nearest_dt)})"
        else:
            tax_val = "—"
            tax_sub = "belum ada data pajak"
            tax_tone = "default"

        if next_srv_candidates:
            next_srv_candidates.sort(key=lambda t: (t[0], t[1]))
            ns_dt, ns_plat = next_srv_candidates[0]
            ns_val = _format_full_date_id(ns_dt)
            ns_sub = f"{ns_plat} · bengkel berikutnya"
            ns_tone = "danger" if ns_dt < ref_today else "default"
        else:
            ns_val = "—"
            ns_sub = "bengkel berikutnya"
            ns_tone = "default"

        if last_srv_candidates:
            last_srv_candidates.sort(key=lambda t: (t[0], t[1]), reverse=True)
            ls_dt, ls_plat = last_srv_candidates[0]
            ls_val = _format_full_date_id(ls_dt)
            ls_sub = f"{ls_plat} · terakhir masuk bengkel"
        else:
            ls_val = "—"
            ls_sub = "terakhir masuk bengkel"

        pct = round((safe_tax_units / total) * 100) if total > 0 else 0
        return {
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
        for a in cat_assets:
            kd = normalize_asset_condition(a.kondisi, kategori="Furnitur")
            if kd == "Baik":
                baik += 1
            elif kd == "Rusak Ringan":
                rusak_ringan += 1
            elif kd == "Rusak Berat":
                rusak_berat += 1
        rusak_total = rusak_ringan + rusak_berat
        pct = round((baik / total) * 100) if total > 0 else 0
        return {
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
        for a in cat_assets:
            ex = _extra(a)
            ip_val = _clean_text(ex.get("ip_ssid") or a.ip_address)
            if ip_val:
                with_ip += 1
            loc = normalize_location_display(a.lokasi)
            if loc == "Blok 12":
                b12 += 1
            elif loc == "Blok 13":
                b13 += 1
            elif loc == "Blok 14":
                b14 += 1
            elif loc == "Ruko Konter" or "ruko" in loc.lower():
                ruko += 1
            ruangan = _clean_text(ex.get("ruangan") or a.detail_lokasi)
            if "rak server" in ruangan.lower():
                rak_server += 1
        gedung = b12 + b13 + b14
        pct = round((with_ip / total) * 100) if total > 0 else 0
        return {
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
        all_tables = list(
            session.exec(
                select(CustomAssetTable).order_by(
                    col(CustomAssetTable.created_at).desc(),
                    col(CustomAssetTable.id).desc(),
                )
            ).all()
        )
        table_by_id = {t.id: t for t in all_tables if t.id is not None}
        latest_cat = all_tables[0].nama if all_tables else "—"

        complete_count = 0
        for a in cat_assets:
            has_note = bool(_clean_text(a.catatan))
            has_loc = bool(_clean_text(a.lokasi))
            if not (has_note or has_loc):
                ex = _extra(a)
                cv = ex.get("custom_values")
                if isinstance(cv, dict):
                    tbl = table_by_id.get(a.custom_table_id or -1)
                    cols = tbl.columns if tbl else []
                    lbl_map = {
                        str(c.get("key") or ""): str(c.get("label") or "").lower()
                        for c in cols
                    }
                    for k, v in cv.items():
                        if not _clean_text(v):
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
            "hero_label": "TOTAL KATEGORI KUSTOM",
            "hero_val": str(len(all_tables)),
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


def _get_export_columns(slug: str, tab: str | None = None) -> list[tuple[str, str]]:
    """Kembalikan pasangan (field_attr, header_csv) khusus sesuai kategori & sub-tab aktif."""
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


def _sanitize_csv_cell(val: Any) -> str:
    """Format nilai sel CSV (list -> dipisah koma, sanitasi formula berbahaya)."""
    if val is None:
        return ""
    if isinstance(val, list):
        text = ", ".join(str(x).strip() for x in val if str(x).strip())
    else:
        text = str(val)
    if len(text) > 1 and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def _list_custom_tables_public(session: Session) -> list[CustomTablePublic]:
    """Ambil daftar definisi tabel kustom beserta jumlah item aktif tiap tabel."""
    tables = list(
        session.exec(
            select(CustomAssetTable).order_by(
                col(CustomAssetTable.created_at).asc(),
                col(CustomAssetTable.id).asc(),
            )
        ).all()
    )
    if not tables:
        return []

    counts_rows = session.exec(
        select(Asset.custom_table_id, func.count(col(Asset.id)))
        .where(
            col(Asset.deleted_at).is_(None),
            col(Asset.custom_table_id).is_not(None),
        )
        .group_by(col(Asset.custom_table_id))
    ).all()
    count_map: dict[int, int] = {
        tid: cnt for tid, cnt in counts_rows if tid is not None
    }
    return [
        CustomTablePublic.from_model(t, item_count=count_map.get(t.id or 0, 0))
        for t in tables
    ]


def _resolve_custom_table_columns_def(
    raw_columns: list[CustomColumnDef],
    existing_columns: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Bangun daftar kolom unik (key, label, type) tanpa duplikat."""
    seen_labels: set[str] = set()
    used_keys: set[str] = set()
    result: list[dict[str, str]] = []

    for col_old in existing_columns or []:
        k_old = str(col_old.get("key") or "").strip()
        l_old = str(col_old.get("label") or "").strip()
        if k_old:
            used_keys.add(k_old)
        if l_old:
            seen_labels.add(l_old.lower())

    for c in raw_columns:
        lbl_low = c.label.lower()
        if lbl_low in seen_labels:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Kolom '{c.label}' sudah ada pada tabel ini",
            )
        seen_labels.add(lbl_low)
        base_key = slugify_custom_key(c.key or c.label, fallback="kolom")
        key = base_key
        suffix = 2
        while key in used_keys:
            key = f"{base_key}_{suffix}"
            suffix += 1
        used_keys.add(key)
        result.append({"key": key, "label": c.label, "type": c.type})

    return result


def _prepare_custom_asset_fields(
    session: Session,
    *,
    custom_table_id: int | None,
    raw_custom_values: dict[str, Any] | None,
    existing_custom_values: dict[str, Any] | None = None,
    fallback_nama: str = "",
    fallback_lokasi: str = "",
    fallback_catatan: str = "",
) -> tuple[CustomAssetTable | None, dict[str, Any], str, str, str, str]:
    """Validasi dan sinkronkan nilai kolom kustom ke field standar Asset."""
    if custom_table_id is None:
        return (
            None,
            dict(existing_custom_values or {}),
            fallback_nama,
            fallback_lokasi,
            fallback_catatan,
            "—",
        )

    table = session.get(CustomAssetTable, custom_table_id)
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tabel kustom tidak ditemukan",
        )

    merged_raw = dict(existing_custom_values or {})
    if raw_custom_values is not None:
        merged_raw.update(raw_custom_values)

    try:
        coerced = validate_and_coerce_custom_values(list(table.columns or []), merged_raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    sem = extract_semantic_custom_fields(list(table.columns or []), coerced)
    final_nama = (
        sem["nama"]
        if (sem["has_nama_col"] and sem["nama"])
        else (fallback_nama.strip() or sem["first_nonempty"] or table.nama)
    )
    final_lokasi = (
        normalize_custom_location(sem["lokasi"])
        if sem["has_lokasi_col"]
        else normalize_custom_location(fallback_lokasi)
    )
    final_catatan = (
        sem["keterangan"]
        if sem["has_keterangan_col"]
        else fallback_catatan.strip()
    )
    summary = build_custom_summary(list(table.columns or []), coerced)
    return table, coerced, final_nama, final_lokasi, final_catatan, summary


def _query_filtered_public_assets(
    session: Session,
    *,
    search: str | None = None,
    q: str | None = None,
    slug: str | None = None,
    category: str | None = None,
    group: str | None = None,
    tab: str | None = None,
    custom_table_id: int | None = None,
    kategori: str | None = None,
    lokasi: str | None = None,
    pengguna: str | None = None,
    status_filter: str | None = None,
    kondisi: str | None = None,
    kepemilikan: str | None = None,
    warranty: str | None = None,
    no_purchase: str | int | None = None,
    sort_by: str | None = None,
    sort_dir: str | None = "asc",
    attr_os: str | None = None,
    attr_ram: str | None = None,
    attr_merk: str | None = None,
    attr_ukuran_layar: str | None = None,
    attr_resolusi_layar: str | None = None,
    attr_konektivitas: str | None = None,
) -> tuple[list[AssetPublic], str, dict[str, int], dict[str, int], dict[str, int]]:
    """Query & filter aset terpadu untuk endpoint list_assets dan export_assets_csv."""
    stmt = select(Asset).where(col(Asset.deleted_at).is_(None))

    slug_clean = (category or slug or "").strip().lower()
    if slug_clean in SLUG_TO_CATEGORIES:
        allowed_low = [c.lower() for c in SLUG_TO_CATEGORIES[slug_clean]]
        stmt = stmt.where(func.lower(Asset.kategori).in_(allowed_low))
    elif slug_clean == "pc":
        stmt = stmt.where(col(Asset.kategori).in_(["Komputer", "PC", "Laptop"]))
    elif slug_clean == "server":
        stmt = stmt.where(func.lower(Asset.kategori) == "server")

    if group and group.strip().lower() not in ("semua", "all", ""):
        grp_clean = group.strip().lower()
        grp_obj = next(
            (g for g in CATEGORY_TREE if g["slug"] == grp_clean or g["nama"].lower() == grp_clean),
            None,
        )
        if grp_obj:
            sub_names = [s["nama"] for s in grp_obj.get("children", [])]
            stmt = stmt.where(col(Asset.kategori).in_(sub_names))

    keyword = (search or q or "").strip()
    if keyword and slug_clean != "lainnya":
        pattern = f"%{keyword}%"
        stmt = stmt.where(
            or_(
                col(Asset.id_aset).ilike(pattern),
                col(Asset.nama_aset).ilike(pattern),
                col(Asset.serial_number).ilike(pattern),
                col(Asset.merek).ilike(pattern),
                col(Asset.model).ilike(pattern),
                col(Asset.penanggung_jawab).ilike(pattern),
                col(Asset.processor).ilike(pattern),
                col(Asset.os).ilike(pattern),
            )
        )

    if kategori and kategori.strip().lower() not in ("semua", "all", ""):
        kat_clean = kategori.strip().lower()
        if kat_clean in ("pc", "pc & laptop"):
            stmt = stmt.where(col(Asset.kategori).in_(["PC", "Laptop"]))
        else:
            stmt = stmt.where(func.lower(Asset.kategori) == kat_clean)

    if lokasi and lokasi.strip().lower() not in ("semua", "all", ""):
        loc_values = get_location_filter_values(lokasi)
        if len(loc_values) == 1:
            stmt = stmt.where(func.lower(Asset.lokasi) == loc_values[0])
        elif loc_values:
            stmt = stmt.where(func.lower(Asset.lokasi).in_(loc_values))

    if pengguna and pengguna.strip().lower() not in ("semua", "all", ""):
        stmt = stmt.where(col(Asset.penanggung_jawab).ilike(f"%{pengguna.strip()}%"))

    if str(no_purchase or "").strip().lower() in ("1", "true", "yes"):
        stmt = stmt.where(col(Asset.purchase_item_id).is_(None))

    if warranty and warranty.strip().lower() == "expiring":
        today = date.today()
        stmt = stmt.where(
            col(Asset.garansi_sampai).is_not(None),
            col(Asset.garansi_sampai) >= today,
            col(Asset.garansi_sampai) <= today + timedelta(days=30),
        )

    all_matching_rows = list(session.exec(stmt.order_by(col(Asset.id_aset).asc())).all())
    rel_map = _build_relations_map(session, all_matching_rows)
    public_items = [AssetPublic.from_asset(r, rel_map.get(r.id_aset)) for r in all_matching_rows]

    if keyword and slug_clean == "lainnya":
        kw_low = keyword.lower()
        filtered_lainnya: list[AssetPublic] = []
        for it in public_items:
            cv_text = " ".join(str(v) for v in (it.custom_values or {}).values())
            haystack = " ".join(
                [
                    it.id_aset,
                    it.nama_aset,
                    it.lokasi,
                    it.catatan,
                    it.custom_table_name,
                    cv_text,
                ]
            ).lower()
            if kw_low in haystack:
                filtered_lainnya.append(it)
        public_items = filtered_lainnya

    if status_filter and status_filter.strip().lower() not in ("semua", "all", ""):
        st_clean = status_filter.strip().lower()
        if st_clean in ("attention", "perlu_perhatian", "rusak,perbaikan"):
            public_items = [
                it
                for it in public_items
                if it.status in ("Dalam Perbaikan", "Perbaikan", "Rusak")
                or it.kondisi in ("Perlu Servis", "Rusak", "Rusak Ringan", "Rusak Berat")
            ]
        elif st_clean in ("tidak digunakan", "cadangan", "backup"):
            public_items = [
                it
                for it in public_items
                if it.status.lower() in ("tidak digunakan", "cadangan", "backup")
            ]
        elif st_clean in ("perbaikan", "dalam perbaikan"):
            public_items = [
                it for it in public_items if it.status.lower() in ("perbaikan", "dalam perbaikan")
            ]
        elif st_clean in ("aktif", "digunakan", "rusak", "dihapusbukukan"):
            public_items = [it for it in public_items if it.status.lower() == st_clean]
        else:
            public_items = [it for it in public_items if it.status.lower() == st_clean]

    if kondisi and kondisi.strip().lower() not in ("semua", "all", ""):
        kd_target = normalize_asset_condition(kondisi.strip())
        public_items = [it for it in public_items if it.kondisi.lower() == kd_target.lower()]

    tab_counts, summary, category_counts = _compute_counts_and_summary(session)

    if slug_clean == "komputer":
        tab_counts["Operasional"] = sum(
            1 for it in public_items if it.jenis == "Operasional"
        )
        tab_counts["Server"] = sum(
            1 for it in public_items if it.jenis == "Server"
        )
        tab_counts["Backup"] = sum(
            1 for it in public_items if it.jenis == "Backup"
        )
        if tab in ("Operasional", "Server", "Backup"):
            public_items = [it for it in public_items if it.jenis == tab]
    elif slug_clean in (
        "monitor",
        "keyboard-mouse",
        "ssd-hdd",
        "ram",
        "ups",
        "furnitur",
    ):
        used_cnt = sum(1 for it in public_items if it.status == "Digunakan")
        bkp_cnt = len(public_items) - used_cnt
        tab_counts["Digunakan"] = used_cnt
        tab_counts["Tidak Digunakan"] = bkp_cnt
        if tab == "Digunakan":
            public_items = [
                it for it in public_items if it.status == "Digunakan"
            ]
        elif tab == "Tidak Digunakan":
            public_items = [
                it for it in public_items if it.status != "Digunakan"
            ]
    elif slug_clean == "lainnya":
        all_custom_tables = list(
            session.exec(
                select(CustomAssetTable).order_by(
                    col(CustomAssetTable.created_at).asc(),
                    col(CustomAssetTable.id).asc(),
                )
            ).all()
        )
        for ct in all_custom_tables:
            ct_count = sum(1 for it in public_items if it.custom_table_id == ct.id)
            tab_counts[str(ct.id)] = ct_count
            tab_counts[ct.nama] = ct_count

        target_table_id = custom_table_id
        if target_table_id is None and tab and tab.strip() not in ("", "Semua", "all"):
            tab_clean = tab.strip()
            for ct in all_custom_tables:
                if str(ct.id) == tab_clean or ct.nama.lower() == tab_clean.lower():
                    target_table_id = ct.id
                    break
        if target_table_id is not None:
            public_items = [
                it for it in public_items if it.custom_table_id == target_table_id
            ]

    if kepemilikan and kepemilikan.strip().lower() not in ("semua", "all", ""):
        kep_low = kepemilikan.strip().lower()
        public_items = [
            it for it in public_items if (it.kepemilikan or "").strip().lower() == kep_low
        ]

    if attr_os and attr_os.strip().lower() not in ("semua", "all", ""):
        v_low = attr_os.strip().lower()
        public_items = [it for it in public_items if (it.os or "").strip().lower() == v_low]
    if attr_ram and attr_ram.strip().lower() not in ("semua", "all", ""):
        v_low = attr_ram.strip().lower()
        public_items = [it for it in public_items if (it.ram or "").strip().lower() == v_low]
    if attr_merk and attr_merk.strip().lower() not in ("semua", "all", ""):
        v_low = attr_merk.strip().lower()
        public_items = [it for it in public_items if (it.merk or "").strip().lower() == v_low]
    if attr_ukuran_layar and attr_ukuran_layar.strip().lower() not in ("semua", "all", ""):
        v_low = attr_ukuran_layar.strip().lower().replace('"', "")
        public_items = [
            it
            for it in public_items
            if (it.ukuran_layar or "").strip().lower().replace('"', "") == v_low
        ]
    if attr_resolusi_layar and attr_resolusi_layar.strip().lower() not in ("semua", "all", ""):
        v_low = attr_resolusi_layar.strip().lower()
        public_items = [
            it for it in public_items if (it.resolusi_layar or "").strip().lower() == v_low
        ]
    if attr_konektivitas and attr_konektivitas.strip().lower() not in ("semua", "all", ""):
        v_low = attr_konektivitas.strip().lower()
        public_items = [
            it for it in public_items if any(v_low in k.lower() for k in it.konektivitas)
        ]

    if sort_by and sort_by.strip():
        s_key = sort_by.strip()
        rev = (sort_dir or "asc").strip().lower() == "desc"
        public_items.sort(
            key=lambda it: str(getattr(it, s_key, "") or "").lower(),
            reverse=rev,
        )

    return public_items, slug_clean, tab_counts, summary, category_counts


@router.get("/next-id")
def preview_next_asset_id(
    session: SessionDep,
    _: CurrentUserDep,
    kategori: str = Query(default="PC", min_length=1),
    jenis: str | None = Query(default=None),
) -> dict[str, str]:
    """Mengembalikan pratinjau ID aset otomatis berikutnya untuk kategori tertentu."""
    return {
        "kategori": kategori,
        "id_aset": generate_next_asset_id(session, kategori, jenis=jenis),
    }


@router.get("/computer-options")
def list_computer_options(
    session: SessionDep,
    _: CurrentUserDep,
) -> dict[str, list[str]]:
    """Mengembalikan daftar ID Aset Komputer (PC & SRV) untuk dropdown RAM, SSD/HDD, dan UPS."""
    rows = session.exec(
        select(Asset.id_aset)
        .where(
            col(Asset.deleted_at).is_(None),
            func.lower(Asset.kategori).in_(["komputer", "pc", "server"]),
        )
        .order_by(col(Asset.id_aset).asc())
    ).all()
    return {"items": [r for r in rows if r]}


@router.get("/custom-tables", response_model=CustomTableListResponse)
def list_custom_tables(
    session: SessionDep,
    _: CurrentUserDep,
) -> CustomTableListResponse:
    """Mengambil semua definisi tabel kustom pada menu Lainnya beserta jumlah barisnya."""
    return CustomTableListResponse(items=_list_custom_tables_public(session))


@router.post(
    "/custom-tables",
    response_model=CustomTablePublic,
    status_code=status.HTTP_201_CREATED,
)
def create_custom_table(
    payload: CustomTableCreate,
    session: SessionDep,
    current_user: EditorUserDep,
) -> CustomTablePublic:
    """Membuat tabel kustom baru pada menu Lainnya."""
    existing_same = session.exec(
        select(CustomAssetTable).where(
            func.lower(CustomAssetTable.nama) == payload.nama.lower()
        )
    ).first()
    if existing_same is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tabel dengan nama '{payload.nama}' sudah ada",
        )

    columns_list = _resolve_custom_table_columns_def(payload.columns)

    base_slug = slugify_custom_key(payload.nama, fallback="tabel")
    slug = base_slug
    suffix = 2
    while (
        session.exec(
            select(CustomAssetTable.id).where(CustomAssetTable.slug == slug)
        ).first()
        is not None
    ):
        slug = f"{base_slug}_{suffix}"
        suffix += 1

    table = CustomAssetTable(
        slug=slug,
        nama=payload.nama,
        columns=columns_list,
        created_by=current_user.username,
    )
    session.add(table)
    session.flush()
    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi="Buat Tabel Kustom",
        modul="Inventory",
        target_id=f"TBL-{table.id}",
        detail=f"Membuat tabel kustom '{table.nama}' ({len(columns_list)} kolom)",
        level_risiko="Rendah",
    )
    session.commit()
    session.refresh(table)
    return CustomTablePublic.from_model(table, item_count=0)


@router.post(
    "/custom-tables/{table_id}/columns",
    response_model=CustomTablePublic,
)
def add_custom_table_column(
    table_id: int,
    payload: CustomTableColumnAdd,
    session: SessionDep,
    current_user: EditorUserDep,
) -> CustomTablePublic:
    """Menambahkan kolom baru ke tabel kustom tanpa menghilangkan data lama."""
    table = session.get(CustomAssetTable, table_id)
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tabel kustom tidak ditemukan",
        )

    existing_cols = list(table.columns or [])
    new_cols = _resolve_custom_table_columns_def(
        [CustomColumnDef(label=payload.label, type=payload.type)],
        existing_columns=existing_cols,
    )
    table.columns = [*existing_cols, *new_cols]
    table.updated_at = utcnow()
    session.add(table)
    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi="Tambah Kolom Tabel Kustom",
        modul="Inventory",
        target_id=f"TBL-{table.id}",
        detail=f"Menambah kolom '{payload.label}' ({payload.type}) pada tabel '{table.nama}'",
        level_risiko="Rendah",
    )
    session.commit()
    session.refresh(table)
    item_cnt = session.exec(
        select(func.count(col(Asset.id))).where(
            col(Asset.custom_table_id) == table.id,
            col(Asset.deleted_at).is_(None),
        )
    ).one()
    return CustomTablePublic.from_model(table, item_count=item_cnt)


@router.patch("/custom-tables/{table_id}", response_model=CustomTablePublic)
def update_custom_table(
    table_id: int,
    payload: CustomTableUpdate,
    session: SessionDep,
    current_user: EditorUserDep,
) -> CustomTablePublic:
    """Memperbarui nama atau menambah kolom tabel kustom tanpa menghilangkan data."""
    table = session.get(CustomAssetTable, table_id)
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tabel kustom tidak ditemukan",
        )

    item_cnt = session.exec(
        select(func.count(col(Asset.id))).where(
            col(Asset.custom_table_id) == table.id,
            col(Asset.deleted_at).is_(None),
        )
    ).one()

    if payload.nama is not None and payload.nama != table.nama:
        conflict = session.exec(
            select(CustomAssetTable).where(
                func.lower(CustomAssetTable.nama) == payload.nama.lower(),
                CustomAssetTable.id != table.id,
            )
        ).first()
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Tabel dengan nama '{payload.nama}' sudah ada",
            )
        table.nama = payload.nama
        linked_assets = list(
            session.exec(
                select(Asset).where(
                    col(Asset.custom_table_id) == table.id,
                    col(Asset.deleted_at).is_(None),
                )
            ).all()
        )
        for linked in linked_assets:
            ex = dict(linked.extra_specs or {})
            sp = dict(linked.specs or {})
            ex["kategori_kustom"] = payload.nama
            sp["kategori_kustom"] = payload.nama
            linked.extra_specs = ex
            linked.specs = sp
            session.add(linked)

    if payload.columns is not None:
        old_cols = list(table.columns or [])
        old_keys = {str(c.get("key") or "") for c in old_cols if c.get("key")}
        new_defs = _resolve_custom_table_columns_def(payload.columns)
        new_keys = {c["key"] for c in new_defs}
        if item_cnt > 0 and not old_keys.issubset(new_keys):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Kolom lama tidak boleh dihapus pada tabel yang sudah berisi data. "
                    "Tambahkan kolom baru tanpa menghapus kolom lama."
                ),
            )
        table.columns = new_defs

    table.updated_at = utcnow()
    session.add(table)
    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi="Ubah Tabel Kustom",
        modul="Inventory",
        target_id=f"TBL-{table.id}",
        detail=f"Memperbarui tabel kustom '{table.nama}'",
        level_risiko="Rendah",
    )
    session.commit()
    session.refresh(table)
    return CustomTablePublic.from_model(table, item_count=item_cnt)


@router.delete("/custom-tables/{table_id}")
def delete_custom_table(
    table_id: int,
    session: SessionDep,
    current_user: EditorUserDep,
) -> dict[str, Any]:
    """Menghapus tabel kustom hanya jika tidak lagi memiliki data aktif."""
    table = session.get(CustomAssetTable, table_id)
    if table is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tabel kustom tidak ditemukan",
        )

    item_cnt = session.exec(
        select(func.count(col(Asset.id))).where(
            col(Asset.custom_table_id) == table.id,
            col(Asset.deleted_at).is_(None),
        )
    ).one()
    if item_cnt > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Tabel '{table.nama}' masih berisi {item_cnt} data dan tidak bisa dihapus. "
                "Hapus seluruh item di dalamnya terlebih dahulu."
            ),
        )

    deleted_name = table.nama
    session.delete(table)
    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi="Hapus Tabel Kustom",
        modul="Inventory",
        target_id=f"TBL-{table_id}",
        detail=f"Menghapus tabel kustom kosong '{deleted_name}'",
        level_risiko="Sedang",
    )
    session.commit()
    return {"status": "ok", "id": table_id, "nama": deleted_name}


@router.get("", response_model=AssetPageResponse)
def list_assets(
    session: SessionDep,
    _: CurrentUserDep,
    page_params: PageParamsDep,
    search: str | None = Query(default=None),
    q: str | None = Query(default=None),
    slug: str | None = Query(default=None),
    category: str | None = Query(default=None),
    group: str | None = Query(default=None),
    tab: str | None = Query(default=None),
    custom_table_id: int | None = Query(default=None),
    kategori: str | None = Query(default=None),
    lokasi: str | None = Query(default=None),
    pengguna: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    kondisi: str | None = Query(default=None),
    kepemilikan: str | None = Query(default=None),
    warranty: str | None = Query(default=None),
    no_purchase: str | int | None = Query(default=None),
    sort_by: str | None = Query(default=None),
    sort_dir: str | None = Query(default="asc"),
    attr_os: str | None = Query(default=None),
    attr_ram: str | None = Query(default=None),
    attr_merk: str | None = Query(default=None),
    attr_ukuran_layar: str | None = Query(default=None),
    attr_resolusi_layar: str | None = Query(default=None),
    attr_konektivitas: str | None = Query(default=None),
) -> AssetPageResponse:
    """Mengambil daftar aset dari tabel induk assets dengan filter server-side & relasi."""
    public_items, slug_clean, tab_counts, summary, category_counts = _query_filtered_public_assets(
        session,
        search=search,
        q=q,
        slug=slug,
        category=category,
        group=group,
        tab=tab,
        custom_table_id=custom_table_id,
        kategori=kategori,
        lokasi=lokasi,
        pengguna=pengguna,
        status_filter=status_filter,
        kondisi=kondisi,
        kepemilikan=kepemilikan,
        warranty=warranty,
        no_purchase=no_purchase,
        sort_by=sort_by,
        sort_dir=sort_dir,
        attr_os=attr_os,
        attr_ram=attr_ram,
        attr_merk=attr_merk,
        attr_ukuran_layar=attr_ukuran_layar,
        attr_resolusi_layar=attr_resolusi_layar,
        attr_konektivitas=attr_konektivitas,
    )
    total = len(public_items)
    paged_items = public_items[page_params.offset : page_params.offset + page_params.page_size]
    category_kpi = _compute_category_kpi(session, slug_clean)
    custom_tables = _list_custom_tables_public(session) if slug_clean == "lainnya" else []

    return AssetPageResponse(
        items=paged_items,
        total=total,
        page=page_params.page,
        page_size=page_params.page_size,
        tab_counts=tab_counts,
        summary=summary,
        category_counts=category_counts,
        category_kpi=category_kpi,
        custom_tables=custom_tables,
        group_counts={
            "all": summary["total"],
            "komputer": category_counts.get("komputer", 0),
            "laptop": category_counts.get("laptop", 0),
            "monitor": category_counts.get("monitor", 0),
            "keyboard-mouse": category_counts.get("keyboard-mouse", 0),
            "ssd-hdd": category_counts.get("ssd-hdd", 0),
            "ram": category_counts.get("ram", 0),
            "ups": category_counts.get("ups", 0),
            "ac": category_counts.get("ac", 0),
            "cctv": category_counts.get("cctv", 0),
            "kendaraan": category_counts.get("kendaraan", 0),
            "furnitur": category_counts.get("furnitur", 0),
            "jaringan": category_counts.get("jaringan", 0),
            "lainnya": category_counts.get("lainnya", 0),
        },
        subcategory_counts={
            "komputer": category_counts.get("komputer", 0),
            "laptop": category_counts.get("laptop", 0),
            "monitor": category_counts.get("monitor", 0),
            "ups": category_counts.get("ups", 0),
        },
    )


# Status Stock Opname in-memory / session-backed
_STOCK_OPNAME_STATE: dict[str, dict[str, Any]] = {}


def _compute_depreciation_info(asset: Asset) -> dict[str, Any]:
    """Menghitung depresiasi garis lurus (4 tahun / 48 bulan) dan nilai buku saat ini (Seksi 14)."""
    harga = asset.nilai_perolehan or 0
    tgl_awal = asset.tanggal_perolehan or asset.tanggal_masuk
    if harga <= 0 or tgl_awal is None:
        return {
            "nilai_perolehan": harga,
            "umur_ekonomis_bulan": 48,
            "bulan_berjalan": 0,
            "akumulasi_depresiasi": 0,
            "nilai_buku": harga,
            "persentase_sisa": 100.0 if harga > 0 else 0.0,
        }
    today = date.today()
    months_elapsed = max(0, (today.year - tgl_awal.year) * 12 + (today.month - tgl_awal.month))
    useful_months = 48
    dep_per_month = harga / useful_months
    accumulated = min(harga, round(dep_per_month * min(months_elapsed, useful_months)))
    book_value = max(0, harga - accumulated)
    pct_left = round((book_value / harga) * 100.0, 1) if harga > 0 else 0.0
    return {
        "nilai_perolehan": harga,
        "umur_ekonomis_bulan": useful_months,
        "bulan_berjalan": months_elapsed,
        "akumulasi_depresiasi": accumulated,
        "nilai_buku": book_value,
        "persentase_sisa": pct_left,
    }


@router.get("/check-duplicate")
def check_potential_duplicate_asset(
    session: SessionDep,
    _: CurrentUserDep,
    nama_aset: str = Query(default=""),
    kategori: str = Query(default=""),
    pengguna: str = Query(default=""),
    exclude_id: str = Query(default=""),
) -> dict[str, Any]:
    """Mendeteksi kemungkinan duplikat jika nama, kategori, dan pengguna mirip (Seksi 13)."""
    nama_clean = nama_aset.strip().lower()
    kat_clean = kategori.strip().lower()
    user_clean = pengguna.strip().lower()
    if not nama_clean:
        return {"has_duplicate": False, "matches": [], "warning": ""}

    candidates = list(
        session.exec(
            select(Asset).where(
                col(Asset.deleted_at).is_(None),
                func.lower(Asset.kategori) == kat_clean if kat_clean else True,
            )
        ).all()
    )
    matches: list[dict[str, str]] = []
    for c in candidates:
        if exclude_id and c.id_aset.lower() == exclude_id.strip().lower():
            continue
        c_nama = c.nama_aset.strip().lower()
        c_user = (c.pemakai_text or c.penanggung_jawab or "").strip().lower()
        if c_nama == nama_clean or (
            nama_clean in c_nama and user_clean and user_clean in c_user
        ):
            matches.append(
                {
                    "id_aset": c.id_aset,
                    "nama_aset": c.nama_aset,
                    "pengguna": c.pemakai_text or c.penanggung_jawab or "—",
                    "lokasi": c.lokasi,
                }
            )
    warn = (
        f"Kemungkinan duplikat dengan {matches[0]['id_aset']} ({matches[0]['nama_aset']})"
        if matches
        else ""
    )
    return {"has_duplicate": len(matches) > 0, "matches": matches[:5], "warning": warn}


@router.get("/export/csv")
def export_assets_csv(
    session: SessionDep,
    _current_user: CurrentUserDep,
    search: str | None = Query(default=None),
    q: str | None = Query(default=None),
    slug: str | None = Query(default=None),
    category: str | None = Query(default=None),
    group: str | None = Query(default=None),
    tab: str | None = Query(default=None),
    custom_table_id: int | None = Query(default=None),
    kategori: str | None = Query(default=None),
    lokasi: str | None = Query(default=None),
    pengguna: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    kondisi: str | None = Query(default=None),
    kepemilikan: str | None = Query(default=None),
    warranty: str | None = Query(default=None),
    no_purchase: str | int | None = Query(default=None),
    sort_by: str | None = Query(default=None),
    sort_dir: str | None = Query(default="asc"),
    attr_os: str | None = Query(default=None),
    attr_ram: str | None = Query(default=None),
    attr_merk: str | None = Query(default=None),
    attr_ukuran_layar: str | None = Query(default=None),
    attr_resolusi_layar: str | None = Query(default=None),
    attr_konektivitas: str | None = Query(default=None),
) -> Response:
    """Export seluruh baris aset sesuai filter aktif dengan kolom khusus kategori."""
    public_items, slug_clean, _, _, _ = _query_filtered_public_assets(
        session,
        search=search,
        q=q,
        slug=slug,
        category=category,
        group=group,
        tab=tab,
        custom_table_id=custom_table_id,
        kategori=kategori,
        lokasi=lokasi,
        pengguna=pengguna,
        status_filter=status_filter,
        kondisi=kondisi,
        kepemilikan=kepemilikan,
        warranty=warranty,
        no_purchase=no_purchase,
        sort_by=sort_by,
        sort_dir=sort_dir,
        attr_os=attr_os,
        attr_ram=attr_ram,
        attr_merk=attr_merk,
        attr_ukuran_layar=attr_ukuran_layar,
        attr_resolusi_layar=attr_resolusi_layar,
        attr_konektivitas=attr_konektivitas,
    )

    active_custom_table: CustomAssetTable | None = None
    if slug_clean == "lainnya":
        if custom_table_id is not None:
            active_custom_table = session.get(CustomAssetTable, custom_table_id)
        elif tab and tab.strip() not in ("", "Semua", "all"):
            tab_clean = tab.strip()
            all_cts = list(session.exec(select(CustomAssetTable)).all())
            for ct in all_cts:
                if str(ct.id) == tab_clean or ct.nama.lower() == tab_clean.lower():
                    active_custom_table = ct
                    break

    buf = io.StringIO()
    writer = csv.writer(buf)

    if active_custom_table is not None:
        ct_cols = list(active_custom_table.columns or [])
        ct_headers = [str(c.get("label") or c.get("key") or "").upper() for c in ct_cols]
        writer.writerow(["ID ASET", *ct_headers])
        for item in public_items:
            cv = item.custom_values or {}
            row_cells = [
                _sanitize_csv_cell(item.id_aset),
                *[
                    _sanitize_csv_cell(
                        format_custom_value_display(
                            str(c.get("type") or "Teks"),
                            cv.get(str(c.get("key") or ""), ""),
                        )
                    )
                    for c in ct_cols
                ],
            ]
            writer.writerow(row_cells)
        file_suffix = active_custom_table.slug
    else:
        export_cols = _get_export_columns(slug_clean, tab=tab)
        writer.writerow([hdr for _, hdr in export_cols])
        for item in public_items:
            item_dict = item.model_dump()
            writer.writerow(
                [_sanitize_csv_cell(item_dict.get(attr_key, "")) for attr_key, _ in export_cols]
            )
        file_suffix = slug_clean.replace("-", "_") if slug_clean else "semua"

    filename = f"Export_Aset_{file_suffix}_ITAM_Pro.csv"
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/stock-opname")
def get_stock_opname_report(
    session: SessionDep,
    _: CurrentUserDep,
    lokasi: str | None = Query(default=None),
) -> dict[str, Any]:
    """Mengambil laporan Stock Opname & selisih hasil pindai QR (Seksi 14 & 18)."""
    stmt = select(Asset).where(col(Asset.deleted_at).is_(None))
    if lokasi and lokasi.strip().lower() not in ("", "semua", "all"):
        stmt = stmt.where(func.lower(Asset.lokasi) == lokasi.strip().lower())
    assets = list(session.exec(stmt.order_by(col(Asset.id_aset).asc())).all())

    items: list[dict[str, Any]] = []
    found_cnt = 0
    missing_cnt = 0
    unscanned_cnt = 0

    for a in assets:
        rec = _STOCK_OPNAME_STATE.get(a.id_aset.upper())
        st_scan = rec["status"] if rec else "Belum dipindai"
        if st_scan == "Ditemukan":
            found_cnt += 1
        elif st_scan == "Tidak ditemukan":
            missing_cnt += 1
        else:
            unscanned_cnt += 1
        items.append(
            {
                "id_aset": a.id_aset,
                "nama_aset": a.nama_aset,
                "kategori": a.kategori,
                "lokasi": a.lokasi,
                "pengguna": a.pemakai_text or a.penanggung_jawab or "—",
                "opname_status": st_scan,
                "scanned_at": rec["scanned_at"] if rec else "—",
                "catatan": rec["catatan"] if rec else "",
            }
        )

    return {
        "summary": {
            "total_terdaftar": len(assets),
            "ditemukan": found_cnt,
            "tidak_ditemukan": missing_cnt,
            "belum_dipindai": unscanned_cnt,
            "selisih": missing_cnt + unscanned_cnt,
        },
        "items": items,
    }


@router.post("/stock-opname/scan")
def scan_stock_opname_qr(
    payload: dict[str, Any],
    session: SessionDep,
    current_user: EditorUserDep,
) -> dict[str, Any]:
    """Memproses pindai QR (URL detail aset atau Aset ID) pada Stock Opname (Seksi 9 & 14)."""
    raw_input = str(payload.get("qr_code") or payload.get("id_aset") or "").strip()
    if "/assets/" in raw_input:
        raw_input = raw_input.split("/assets/", 1)[1].split("?")[0].strip("/")
    clean_tag = raw_input.upper()
    if not clean_tag:
        raise HTTPException(status_code=422, detail="Kode QR atau Aset ID tidak boleh kosong")

    asset = session.exec(
        select(Asset).where(
            func.upper(Asset.id_aset) == clean_tag,
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if asset is None:
        raise HTTPException(
            status_code=404,
            detail=f"Aset '{clean_tag}' tidak ditemukan di daftar induk",
        )

    opname_status = str(payload.get("status") or "Ditemukan").strip()
    if opname_status not in ("Ditemukan", "Tidak ditemukan"):
        opname_status = "Ditemukan"
    catatan = str(payload.get("catatan") or "").strip()

    _STOCK_OPNAME_STATE[asset.id_aset.upper()] = {
        "status": opname_status,
        "scanned_at": date.today().isoformat(),
        "scanned_by": current_user.username,
        "catatan": catatan,
    }
    return {
        "status": "ok",
        "id_aset": asset.id_aset,
        "nama_aset": asset.nama_aset,
        "opname_status": opname_status,
    }


@router.post("/import-preview")
def preview_assets_import(
    payload: dict[str, Any],
    session: SessionDep,
    _: EditorUserDep,
) -> dict[str, Any]:
    """Validasi CSV/baris impor aset lama dengan laporan baris valid & error (Seksi 14)."""
    csv_text = str(payload.get("csv_text") or "").strip()
    if not csv_text:
        return {
            "valid_count": 0,
            "error_count": 1,
            "valid_rows": [],
            "errors": [{"row": 1, "reason": "Data CSV kosong"}],
        }

    first_line = csv_text.split("\n", 1)[0]
    delim = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = list(csv.reader(io.StringIO(csv_text), delimiter=delim))
    if len(reader) <= 1:
        return {
            "valid_count": 0,
            "error_count": 1,
            "valid_rows": [],
            "errors": [{"row": 1, "reason": "Tidak ada baris data setelah header"}],
        }

    existing_sns = {
        (sn or "").lower()
        for sn in session.exec(
            select(Asset.serial_number).where(col(Asset.serial_number).is_not(None))
        ).all()
        if sn
    }
    seen_sns: set[str] = set()
    valid_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for idx, cols in enumerate(reader[1:], start=2):
        padded = [*cols, "", "", "", "", "", "", ""][:7]
        nama_val, kat_val, user_val, lok_val, st_val, kd_val, sn_val = [c.strip() for c in padded]
        if not any([nama_val, kat_val]):
            continue
        if not nama_val:
            errors.append({"row": idx, "nama": "—", "reason": "Nama aset wajib diisi"})
            continue
        if not kat_val:
            errors.append({"row": idx, "nama": nama_val, "reason": "Kategori wajib diisi"})
            continue
        if sn_val and sn_val not in ("-", "—"):
            if sn_val.lower() in existing_sns or sn_val.lower() in seen_sns:
                errors.append(
                    {"row": idx, "nama": nama_val, "reason": f"Serial number '{sn_val}' duplikat"}
                )
                continue
            seen_sns.add(sn_val.lower())

        valid_rows.append(
            {
                "row": idx,
                "nama_aset": nama_val,
                "kategori": kat_val,
                "penanggung_jawab": user_val or "Operasional",
                "lokasi": lok_val or "Head Office (Office Blok 14)",
                "status": normalize_asset_status(st_val or "Digunakan"),
                "kondisi": normalize_asset_condition(kd_val or "Baik"),
                "serial_number": sn_val if sn_val not in ("", "-", "—") else None,
            }
        )

    return {
        "valid_count": len(valid_rows),
        "error_count": len(errors),
        "valid_rows": valid_rows,
        "errors": errors,
    }


@router.post("/import-commit")
def commit_assets_import(
    payload: dict[str, Any],
    session: SessionDep,
    current_user: EditorUserDep,
) -> dict[str, Any]:
    """Menyimpan seluruh baris valid hasil import aset lama dalam satu transaksi (Seksi 13 & 14)."""
    rows = payload.get("valid_rows") or []
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=400, detail="Tidak ada baris valid untuk diimpor")

    created_tags: list[str] = []
    for r in rows:
        kat = str(r.get("kategori") or "PC").strip()
        new_tag = generate_next_asset_id(session, kat)
        nama_v = str(r.get("nama_aset") or new_tag).strip()
        user_v = str(r.get("penanggung_jawab") or "Operasional").strip()
        lok_v = str(r.get("lokasi") or "Head Office (Office Blok 14)").strip()
        asset = Asset(
            id_aset=new_tag,
            asset_tag=new_tag,
            nama_aset=nama_v,
            nama=nama_v,
            kategori=kat,
            serial_number=r.get("serial_number") or None,
            lokasi=lok_v,
            penanggung_jawab=user_v,
            pemakai_text=user_v,
            status=normalize_asset_status(r.get("status")),
            kondisi=normalize_asset_condition(r.get("kondisi")),
            tanggal_masuk=date.today(),
            tanggal_perolehan=date.today(),
            tracking="unit",
            qty=1,
            created_by=current_user.username,
        )
        session.add(asset)
        session.flush()
        created_tags.append(new_tag)

    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi="Import Aset Lama",
        modul="Inventory",
        target_id="IMPORT-ASET",
        detail=f"Berhasil mengimpor {len(created_tags)} aset baru",
        level_risiko="Sedang",
    )
    session.commit()
    return {"status": "ok", "imported_count": len(created_tags), "created_assets": created_tags}


@router.post("/merge")
def merge_duplicate_assets(
    payload: dict[str, Any],
    session: SessionDep,
    current_user: AdminUserDep,
) -> dict[str, Any]:
    """Menggabungkan aset ganda (source -> target) dalam satu transaksi atomik (Seksi 13)."""
    src_tag = str(payload.get("source_id_aset") or "").strip().upper()
    tgt_tag = str(payload.get("target_id_aset") or "").strip().upper()
    if not src_tag or not tgt_tag or src_tag == tgt_tag:
        raise HTTPException(
            status_code=422,
            detail="Pilih aset duplikat (sumber) dan aset induk (tujuan) yang berbeda",
        )

    source = session.exec(
        select(Asset)
        .where(func.upper(Asset.id_aset) == src_tag, col(Asset.deleted_at).is_(None))
        .with_for_update()
    ).first()
    target = session.exec(
        select(Asset)
        .where(func.upper(Asset.id_aset) == tgt_tag, col(Asset.deleted_at).is_(None))
        .with_for_update()
    ).first()
    if source is None or target is None:
        raise HTTPException(status_code=404, detail="Aset sumber atau tujuan tidak ditemukan")

    # 1. Pindahkan child assets (Monitor & Komponen)
    for child in session.exec(
        select(Asset).where(col(Asset.parent_asset_id) == source.id_aset)
    ).all():
        child.parent_asset_id = target.id_aset
        child.pemakai_text = f"Terpasang di {target.id_aset}"
        child.penanggung_jawab = child.pemakai_text
        session.add(child)

    # 2. Pindahkan AssetLink
    for lnk in session.exec(
        select(AssetLink).where(col(AssetLink.asset_id) == source.id_aset)
    ).all():
        lnk.asset_id = target.id_aset
        session.add(lnk)
    for lnk2 in session.exec(
        select(AssetLink).where(col(AssetLink.linked_asset_id) == source.id_aset)
    ).all():
        lnk2.linked_asset_id = target.id_aset
        session.add(lnk2)

    # 3. Pindahkan IPAllocation, Credential, & Maintenance
    for ip_r in session.exec(
        select(IPAllocation).where(col(IPAllocation.id_aset) == source.id_aset)
    ).all():
        ip_r.id_aset = target.id_aset
        session.add(ip_r)
    for vm_r in session.exec(
        select(IPAllocation).where(col(IPAllocation.id_aset_host) == source.id_aset)
    ).all():
        vm_r.id_aset_host = target.id_aset
        session.add(vm_r)
    for crd in session.exec(
        select(Credential).where(col(Credential.linked_asset_id) == source.id_aset)
    ).all():
        crd.linked_asset_id = target.id_aset
        session.add(crd)
    for mnt in session.exec(
        select(Maintenance).where(col(Maintenance.id_aset) == source.id_aset)
    ).all():
        mnt.id_aset = target.id_aset
        session.add(mnt)

    # 4. Catat di AssetMovement & Soft-delete source
    source.deleted_at = utcnow()
    source.status = "Dihapusbukukan"
    source.catatan = f"{source.catatan or ''} [Digabungkan ke {target.id_aset}]".strip()
    session.add(source)

    session.add(
        AssetMovement(
            asset_id=target.id_aset,
            jenis="ubah_status",
            dari=source.id_aset,
            ke=target.id_aset,
            alasan="Gabungkan aset duplikat",
            catatan=f"Seluruh relasi dari {source.id_aset} digabung ke {target.id_aset}",
            tanggal=date.today(),
            oleh=current_user.username,
        )
    )
    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi="Gabungkan Aset",
        modul="Inventory",
        target_id=target.id_aset,
        detail=f"Menggabungkan aset duplikat {source.id_aset} ke {target.id_aset}",
        level_risiko="Tinggi",
    )
    session.commit()
    return {"status": "ok", "merged_from": source.id_aset, "merged_into": target.id_aset}


@router.get("/{id_aset}", response_model=AssetPublic)
def get_asset_detail(
    id_aset: str,
    session: SessionDep,
    _: CurrentUserDep,
) -> AssetPublic:
    """Mengambil detail satu aset berdasarkan id_aset."""
    asset = session.exec(
        select(Asset).where(
            func.lower(Asset.id_aset) == id_aset.strip().lower(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aset tidak ditemukan",
        )
    rel_map = _build_relations_map(session, [asset])
    return AssetPublic.from_asset(asset, rel_map.get(asset.id_aset))


COMPONENT_CATEGORIES = {"ram", "ssd", "hdd", "ssd/hdd", "vga", "psu"}


def _parse_capacity_gb(raw_val: Any) -> int:
    """Mengekstrak angka kapasitas GB dari angka atau teks (mis. '512 GB', '1 TB' -> 1024)."""
    if isinstance(raw_val, (int, float)):
        return int(raw_val)
    text = str(raw_val or "").strip().upper()
    if not text:
        return 0
    m_tb = re.search(r"(\d+(?:[.,]\d+)?)\s*TB", text)
    if m_tb:
        return int(float(m_tb.group(1).replace(",", ".")) * 1024)
    m_gb = re.search(r"(\d+)\s*GB", text)
    if m_gb:
        return int(m_gb.group(1))
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else 0


def _compute_pc_component_totals(
    session: Session,
    parent_tag: str,
) -> dict[str, Any]:
    """Menghitung total RAM (GB & modul) dan Storage (GB & disk) dari komponen terpasang."""
    children = list(
        session.exec(
            select(Asset).where(
                func.upper(Asset.parent_asset_id) == parent_tag.strip().upper(),
                col(Asset.deleted_at).is_(None),
            )
        ).all()
    )
    comp_children = [c for c in children if c.kategori.strip().lower() in COMPONENT_CATEGORIES]

    ram_gb = 0
    ram_modules = 0
    ram_types: set[str] = set()
    storage_gb = 0
    storage_disks = 0
    storage_labels: list[str] = []

    for c in comp_children:
        kat_low = c.kategori.strip().lower()
        sp = {**(c.extra_specs or {}), **(c.specs or {})}
        cap = _parse_capacity_gb(sp.get("kapasitas_gb") or c.ram or c.storage or c.nama_aset)
        tipe = str(sp.get("tipe") or c.model or "").strip().upper()
        if kat_low == "ram":
            ram_modules += 1
            ram_gb += cap or 8
            if tipe:
                ram_types.add(tipe)
        elif kat_low in ("ssd", "hdd", "ssd/hdd"):
            storage_disks += 1
            storage_gb += cap or 256
            st_type = tipe or ("NVMe" if "NVME" in c.nama_aset.upper() else "SSD")
            storage_labels.append(f"{st_type} {cap or 256}GB")

    ram_type_str = "/".join(sorted(ram_types)) or "DDR4"
    return {
        "is_tracked": len(comp_children) > 0,
        "ram_total_gb": ram_gb,
        "ram_modules": ram_modules,
        "ram_summary_chip": f"RAM total {ram_gb} GB · {ram_modules} modul",
        "ram_text": f"{ram_gb}GB {ram_type_str}" if ram_modules > 0 else "",
        "storage_total_gb": storage_gb,
        "storage_disks": storage_disks,
        "storage_summary_chip": f"Storage total {storage_gb} GB · {storage_disks} disk",
        "storage_text": ", ".join(storage_labels) if storage_disks > 0 else "",
        "components": comp_children,
    }


def _recalculate_parent_component_totals(session: Session, parent_tag: str | None) -> None:
    """Sinkronkan field teks RAM & Storage pada PC/Server induk setiap ada mutasi komponen."""
    if not parent_tag:
        return
    parent = session.exec(
        select(Asset).where(
            func.upper(Asset.id_aset) == parent_tag.strip().upper(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if parent is None:
        return

    totals = _compute_pc_component_totals(session, parent.id_aset)
    extra = dict(parent.extra_specs or {})
    specs = dict(parent.specs or {})
    extra["component_tracked"] = totals["is_tracked"]
    specs["component_tracked"] = totals["is_tracked"]

    if totals["ram_modules"] > 0:
        parent.ram = totals["ram_text"]
        extra["ram"] = totals["ram_text"]
        specs["ram"] = totals["ram_text"]
    if totals["storage_disks"] > 0:
        parent.storage = totals["storage_text"]
        extra["hdd_ssd"] = totals["storage_text"]
        specs["storage"] = totals["storage_text"]

    parent.extra_specs = extra
    parent.specs = specs
    parent.updated_at = utcnow()
    session.add(parent)


def format_date_id(dt_or_str: Any) -> str:
    """Format tanggal ke 'Mon YYYY' mis. 'Nov 2026'."""
    bulan = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Ags", "Sep", "Okt", "Nov", "Des"]
    if isinstance(dt_or_str, str):
        try:
            d = date.fromisoformat(dt_or_str[:10])
        except Exception:
            return dt_or_str
    elif isinstance(dt_or_str, date):
        d = dt_or_str
    else:
        return str(dt_or_str)
    return f"{bulan[d.month - 1]} {d.year}"


def _format_component_row(c: Asset) -> dict[str, Any]:
    sp = {**(c.extra_specs or {}), **(c.specs or {})}
    kat_up = c.kategori.upper()
    cap = _parse_capacity_gb(sp.get("kapasitas_gb") or c.ram or c.storage or c.nama_aset)
    tipe = str(sp.get("tipe") or ("DDR4" if kat_up == "RAM" else "NVMe")).strip()
    slot = str(sp.get("slot") or ("DIMM 1" if kat_up == "RAM" else "M.2")).strip()
    data_status = str(
        sp.get("data_status") or ("Kosong" if kat_up == "RAM" else "Siap pakai")
    ).strip()
    dipasang_sejak = str(sp.get("dipasang_sejak") or "Jun 2025")
    spec_label = f"{tipe} · {cap} GB" if cap > 0 else (c.model or c.nama_aset)
    return {
        "id_aset": c.id_aset,
        "komponen": "SSD" if kat_up in ("SSD", "HDD", "SSD/HDD") else kat_up,
        "nama_aset": c.nama_aset,
        "spesifikasi": spec_label,
        "tipe": tipe,
        "kapasitas_gb": cap,
        "slot": slot,
        "dipasang_sejak": dipasang_sejak,
        "lokasi": f"{c.status} · {c.lokasi}",
        "status": c.status,
        "parent_asset_id": c.parent_asset_id or "",
        "data_status": data_status,
        "catatan_chip": (
            "Berisi data, belum di-wipe"
            if data_status.lower() == "berisi data"
            else "Siap pakai"
        ),
        "needs_wipe": data_status.lower() == "berisi data",
    }


@router.get("/{id_aset}/full-detail")
def get_asset_full_detail(
    id_aset: str,
    session: SessionDep,
    current_user: CurrentUserDep,
) -> dict[str, Any]:
    """Mengambil detail lengkap aset beserta seluruh relasi lintas modul (Artboard 11)."""
    clean_tag = id_aset.strip().upper()
    asset = session.exec(
        select(Asset).where(
            func.upper(Asset.id_aset) == clean_tag,
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aset tidak ditemukan",
        )

    rel_map = _build_relations_map(session, [asset])
    pub = AssetPublic.from_asset(asset, rel_map.get(asset.id_aset))

    # 1. Monitor terpasang (jika aset ini PC/Server) atau PC induk (jika aset ini Monitor)
    child_monitors = list(
        session.exec(
            select(Asset).where(
                col(Asset.parent_asset_id) == asset.id_aset,
                func.lower(Asset.kategori) == "monitor",
                col(Asset.deleted_at).is_(None),
            )
        ).all()
    )
    parent_asset = (
        session.exec(
            select(Asset).where(
                col(Asset.id_aset) == asset.parent_asset_id,
                col(Asset.deleted_at).is_(None),
            )
        ).first()
        if asset.parent_asset_id
        else None
    )

    # 2. Relasi UPS <-> Server dari asset_links
    ups_links = list(
        session.exec(
            select(AssetLink).where(
                or_(
                    col(AssetLink.asset_id) == asset.id_aset,
                    col(AssetLink.linked_asset_id) == asset.id_aset,
                )
            )
        ).all()
    )
    linked_tags = {
        lnk.linked_asset_id if lnk.asset_id == asset.id_aset else lnk.asset_id for lnk in ups_links
    }
    linked_power_assets = (
        list(
            session.exec(
                select(Asset).where(
                    col(Asset.id_aset).in_(linked_tags),
                    col(Asset.deleted_at).is_(None),
                )
            ).all()
        )
        if linked_tags
        else []
    )

    # 3. Jaringan (IP Fisik & VM yang berjalan di host ini)
    ip_entries = list(
        session.exec(
            select(IPAllocation).where(
                or_(
                    func.upper(IPAllocation.id_aset) == asset.id_aset.upper(),
                    func.upper(IPAllocation.id_aset_host) == asset.id_aset.upper(),
                )
            )
        ).all()
    )

    # 4. Kredensial terkait (difilter sesuai hak akses pengguna saat ini - Seksi 7 & 9)
    v_ctx = resolve_viewer_context(session, current_user)
    raw_creds = list(
        session.exec(
            select(Credential).where(
                col(Credential.deleted_at).is_(None),
                or_(
                    func.upper(Credential.linked_asset_id) == asset.id_aset.upper(),
                    func.upper(Credential.id_aset) == asset.id_aset.upper(),
                ),
            )
        ).all()
    )
    accessible_creds = [
        {
            "kode_kredensial": c.kode_kredensial,
            "nama": c.nama or c.nama_layanan,
            "jenis": c.jenis_kredensial,
            "username": c.username,
        }
        for c in raw_creds
        if can_access_credential(session, v_ctx, c, action="view")
    ]

    # 5. Pembelian & Garansi
    purchase_row = None
    if asset.purchase_item_id:
        purchase_row = session.get(Purchase, asset.purchase_item_id)
    if purchase_row is None:
        purchase_row = session.exec(
            select(Purchase).where(func.upper(Purchase.id_aset) == asset.id_aset.upper())
        ).first()

    # 6. Jadwal & Riwayat Maintenance
    maintenances = list(
        session.exec(
            select(Maintenance)
            .where(func.upper(Maintenance.id_aset) == asset.id_aset.upper())
            .order_by(col(Maintenance.tanggal_jadwal).desc())
        ).all()
    )

    # 7. Riwayat Mutasi & Serah Terima (asset_movements)
    movements = list(
        session.exec(
            select(AssetMovement)
            .where(func.upper(AssetMovement.asset_id) == asset.id_aset.upper())
            .order_by(col(AssetMovement.tanggal).desc(), col(AssetMovement.id).desc())
        ).all()
    )

    # 8. Komponen Terpasang & Stok Komponen Cadangan (Seksi 6 & Artboard 12)
    comp_totals = _compute_pc_component_totals(session, asset.id_aset)
    installed_components = [_format_component_row(c) for c in comp_totals["components"]]

    spare_rows = list(
        session.exec(
            select(Asset).where(
                col(Asset.parent_asset_id).is_(None),
                func.lower(Asset.kategori).in_(
                    ["ram", "ssd", "hdd", "ssd/hdd", "vga", "psu"]
                ),
                func.lower(Asset.status).in_(["cadangan", "backup", "gudang"]),
                col(Asset.deleted_at).is_(None),
            )
        ).all()
    )
    spare_components = [_format_component_row(s) for s in spare_rows]

    pc_targets = [
        f"{p.id_aset} · {p.nama_aset}"
        for p in session.exec(
            select(Asset)
            .where(
                func.lower(Asset.kategori).in_(["pc", "laptop", "server"]),
                col(Asset.id_aset) != asset.id_aset,
                col(Asset.deleted_at).is_(None),
            )
            .order_by(col(Asset.id_aset).asc())
        ).all()
    ]

    return {
        "asset": pub,
        "relations": {
            "monitors": [
                {
                    "id_aset": m.id_aset,
                    "nama_aset": m.nama_aset,
                    "summary": (
                        f"{m.id_aset} · {m.nama_aset} · "
                        f'{(m.ukuran_layar or "24").replace('"', "")}" FHD'
                    ),
                }
                for m in child_monitors
            ],
            "parent_asset": (
                {
                    "id_aset": parent_asset.id_aset,
                    "nama_aset": parent_asset.nama_aset,
                    "kategori": parent_asset.kategori,
                }
                if parent_asset
                else None
            ),
            "power_links": [
                {
                    "id_aset": p.id_aset,
                    "nama_aset": p.nama_aset,
                    "kategori": p.kategori,
                    "summary": f"{p.id_aset} · {p.nama_aset}",
                }
                for p in linked_power_assets
            ],
            "ips": [
                {
                    "id": ip.id,
                    "ip_address": ip.ip_address,
                    "nama_perangkat": ip.nama_perangkat,
                    "is_vm": ip.is_vm,
                    "status": ip.status,
                    "summary": f"{ip.ip_address} · {ip.status}",
                }
                for ip in ip_entries
            ],
            "credentials": accessible_creds,
            "credentials_summary": (
                f"{len(accessible_creds)} entri "
                f"({', '.join(sorted({c['jenis'] for c in accessible_creds}))}) · "
                "sesuai hak akses Anda"
                if accessible_creds
                else "Belum ada kredensial tertaut"
            ),
            "purchase": (
                {
                    "kode_pembelian": purchase_row.kode_pembelian,
                    "nomor_invoice": purchase_row.nomor_invoice,
                    "nama_item": purchase_row.nama_item,
                    "vendor": purchase_row.vendor,
                    "harga_satuan": purchase_row.harga_satuan,
                    "tanggal_beli": (
                        purchase_row.tanggal_beli.isoformat() if purchase_row.tanggal_beli else ""
                    ),
                }
                if purchase_row
                else None
            ),
            "maintenances": [
                {
                    "kode_maintenance": m.kode_maintenance,
                    "judul": m.judul,
                    "jenis_maintenance": m.jenis_maintenance,
                    "tanggal_jadwal": m.tanggal_jadwal.isoformat() if m.tanggal_jadwal else "",
                    "status": m.status,
                    "teknisi": m.teknisi,
                }
                for m in maintenances
            ],
        },
        "movements": [
            {
                "id": mv.id,
                "jenis": mv.jenis,
                "dari": mv.dari,
                "ke": mv.ke,
                "alasan": mv.alasan,
                "catatan": mv.catatan,
                "tanggal": mv.tanggal.isoformat(),
                "oleh": mv.oleh,
            }
            for mv in movements
        ],
        "components": {
            "is_tracked": comp_totals["is_tracked"],
            "ram_summary_chip": comp_totals["ram_summary_chip"],
            "storage_summary_chip": comp_totals["storage_summary_chip"],
            "installed": installed_components,
            "spares": spare_components,
            "pc_targets": pc_targets,
        },
        "depreciation": _compute_depreciation_info(asset),
    }


@router.post("/{id_aset}/handover")
def handover_or_move_asset(
    id_aset: str,
    payload: dict[str, Any],
    session: SessionDep,
    current_user: EditorUserDep,
) -> dict[str, Any]:
    """Mencatat Serah Terima atau Pindah Lokasi ke asset_movements secara atomik (Seksi 4.4 & 9)."""
    asset = session.exec(
        select(Asset).where(
            func.lower(Asset.id_aset) == id_aset.strip().lower(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aset tidak ditemukan",
        )

    jenis_mutasi = str(payload.get("jenis") or "serah_terima").strip().lower()
    if jenis_mutasi not in ("serah_terima", "pindah", "ubah_status"):
        jenis_mutasi = "serah_terima"

    new_user = str(payload.get("pengguna_baru") or "").strip()
    new_loc = str(payload.get("lokasi_baru") or "").strip()
    new_status = str(payload.get("status_baru") or "").strip()
    alasan = str(payload.get("alasan") or "Serah terima operasional").strip()
    catatan = str(payload.get("catatan") or "").strip()
    raw_tgl = str(payload.get("tanggal") or "").strip()
    tgl_mutasi = date.fromisoformat(raw_tgl) if raw_tgl else date.today()

    old_user = asset.pemakai_text or asset.penanggung_jawab or "Gudang"
    old_loc = asset.lokasi
    dari_str = f"{old_user} ({old_loc})"

    if new_user:
        asset.penanggung_jawab = new_user
        asset.pemakai_text = new_user
    if new_loc:
        asset.lokasi = new_loc
    if new_status:
        asset.status = normalize_asset_status(new_status)

    ke_str = f"{asset.pemakai_text or asset.penanggung_jawab} ({asset.lokasi})"
    asset.updated_at = utcnow()
    session.add(asset)

    movement = AssetMovement(
        asset_id=asset.id_aset,
        jenis=jenis_mutasi,
        dari=dari_str[:150],
        ke=ke_str[:150],
        alasan=alasan[:150],
        catatan=catatan[:500],
        tanggal=tgl_mutasi,
        oleh=current_user.username,
    )
    session.add(movement)

    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi="Serah Terima / Pindah Aset",
        modul="Inventory",
        target_id=asset.id_aset,
        detail=f"{jenis_mutasi}: {dari_str} -> {ke_str}. Catatan: {catatan}",
        level_risiko="Rendah",
    )
    session.commit()
    session.refresh(asset)
    return {"status": "ok", "id_aset": asset.id_aset, "ke": ke_str}


@router.post("/{id_aset}/links")
def manage_asset_relation_link(
    id_aset: str,
    payload: dict[str, Any],
    session: SessionDep,
    current_user: EditorUserDep,
) -> dict[str, Any]:
    """Menautkan atau melepas relasi Monitor <-> PC atau UPS <-> Server (Seksi 4.4 & 9)."""
    source = session.exec(
        select(Asset).where(
            func.lower(Asset.id_aset) == id_aset.strip().lower(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    target_tag = str(payload.get("target_asset_id") or "").strip().upper()
    action = str(payload.get("action") or "link").strip().lower()
    rel_type = str(payload.get("tipe") or "terpasang").strip().lower()

    if source is None:
        raise HTTPException(status_code=404, detail="Aset sumber tidak ditemukan")

    if action == "unlink":
        if source.kategori.lower() == "monitor":
            old_parent = source.parent_asset_id or "—"
            source.parent_asset_id = None
            source.status = "Cadangan"
            source.pemakai_text = "Cadangan Gudang IT"
            source.penanggung_jawab = "Cadangan Gudang IT"
            session.add(source)
            session.add(
                AssetMovement(
                    asset_id=source.id_aset,
                    jenis="lepas",
                    dari=old_parent,
                    ke="Cadangan (Gudang)",
                    alasan="Lepas tautan monitor",
                    oleh=current_user.username,
                )
            )
        elif target_tag:
            child_mon = session.exec(
                select(Asset).where(
                    func.upper(Asset.id_aset) == target_tag,
                    col(Asset.parent_asset_id) == source.id_aset,
                )
            ).first()
            if child_mon:
                child_mon.parent_asset_id = None
                child_mon.status = "Cadangan"
                child_mon.pemakai_text = "Cadangan Gudang IT"
                child_mon.penanggung_jawab = "Cadangan Gudang IT"
                session.add(child_mon)
            existing_lnk = session.exec(
                select(AssetLink).where(
                    or_(
                        and_(
                            col(AssetLink.asset_id) == source.id_aset,
                            col(AssetLink.linked_asset_id) == target_tag,
                        ),
                        and_(
                            col(AssetLink.asset_id) == target_tag,
                            col(AssetLink.linked_asset_id) == source.id_aset,
                        ),
                    )
                )
            ).first()
            if existing_lnk:
                session.delete(existing_lnk)
        session.commit()
        return {"status": "ok", "action": "unlink"}

    target = session.exec(
        select(Asset).where(
            func.upper(Asset.id_aset) == target_tag,
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if target is None:
        raise HTTPException(
            status_code=404,
            detail=f"Aset tujuan '{target_tag}' tidak ditemukan",
        )

    # Jika menautkan Monitor ke PC
    if (
        source.kategori.lower() in ("pc", "laptop", "server")
        and target.kategori.lower() == "monitor"
    ):
        target.parent_asset_id = source.id_aset
        target.status = "Digunakan"
        target.lokasi = source.lokasi
        target.pemakai_text = f"Terpasang di {source.id_aset}"
        target.penanggung_jawab = f"Terpasang di {source.id_aset}"
        session.add(target)
        session.add(
            AssetMovement(
                asset_id=target.id_aset,
                jenis="pasang",
                dari="Cadangan",
                ke=source.id_aset,
                alasan=f"Dipasang ke {source.id_aset}",
                oleh=current_user.username,
            )
        )
    elif source.kategori.lower() == "monitor" and target.kategori.lower() in (
        "pc",
        "laptop",
        "server",
    ):
        source.parent_asset_id = target.id_aset
        source.status = "Digunakan"
        source.lokasi = target.lokasi
        source.pemakai_text = f"Terpasang di {target.id_aset}"
        source.penanggung_jawab = f"Terpasang di {target.id_aset}"
        session.add(source)
    else:
        # Tautan UPS <-> Server melalui asset_links
        ups_asset = source if source.kategori.lower() == "ups" else target
        srv_asset = target if source.kategori.lower() == "ups" else source
        existing = session.exec(
            select(AssetLink).where(
                col(AssetLink.asset_id) == ups_asset.id_aset,
                col(AssetLink.linked_asset_id) == srv_asset.id_aset,
            )
        ).first()
        if existing is None:
            session.add(
                AssetLink(
                    asset_id=ups_asset.id_aset,
                    linked_asset_id=srv_asset.id_aset,
                    tipe=rel_type if rel_type != "terpasang" else "menyuplai_daya",
                )
            )
        ups_asset.beban_perangkat = srv_asset.nama_aset
        ups_asset.pemakai_text = f"Menyuplai {srv_asset.nama_aset}"
        ups_asset.penanggung_jawab = ups_asset.pemakai_text
        ups_asset.status = "Digunakan"
        session.add(ups_asset)

    session.commit()
    return {"status": "ok", "source": source.id_aset, "target": target.id_aset}


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
def create_assets_bulk(
    payload: dict,
    session: SessionDep,
    _: EditorUserDep,
) -> dict:
    """Membuat satu atau beberapa aset sekaligus (mendukung duplicate_count dari frontend)."""
    raw_asset = dict(payload.get("asset") or payload)
    duplicate_count = max(1, int(payload.get("duplicate_count", 1) or 1))
    created_items: list[AssetPublic] = []

    for idx in range(duplicate_count):
        item_data = dict(raw_asset)
        if duplicate_count > 1:
            item_data.pop("id_aset", None)
            item_data["serial_number"] = None
            item_data["sn_pid"] = ""
            if isinstance(item_data.get("attributes"), dict):
                attrs = dict(item_data["attributes"])
                attrs.pop("sn_pid", None)
                item_data["attributes"] = attrs

        parsed = AssetCreate.model_validate(item_data)
        _check_duplicate_sn(session, parsed.serial_number)
        jenis_hint = parsed.peran or str((parsed.attributes or {}).get("jenis") or "")
        if parsed.id_aset and parsed.id_aset.strip() and idx == 0:
            final_id_aset = parsed.id_aset.strip().upper()
            existing_code = session.exec(
                select(Asset).where(func.lower(Asset.id_aset) == final_id_aset.lower())
            ).first()
            if existing_code is not None:
                final_id_aset = generate_next_asset_id(session, parsed.kategori, jenis=jenis_hint)
        else:
            final_id_aset = generate_next_asset_id(session, parsed.kategori, jenis=jenis_hint)

        extra_raw = dict(parsed.model_extra or {})
        if parsed.attributes:
            extra_raw.update(parsed.attributes)
        if parsed.kepemilikan:
            extra_raw["kepemilikan"] = parsed.kepemilikan
        if parsed.tanggal_keluar_gudang:
            extra_raw["tanggal_keluar_gudang"] = parsed.tanggal_keluar_gudang
        if parsed.kapasitas_watt > 0:
            extra_raw["kapasitas_watt"] = parsed.kapasitas_watt

        final_nama = parsed.nama_aset
        final_lokasi = parsed.lokasi
        final_catatan = parsed.catatan.strip()
        final_custom_table_id = parsed.custom_table_id
        if parsed.kategori.strip().lower() == "lainnya" and final_custom_table_id is not None:
            ct_obj, coerced_vals, final_nama, final_lokasi, final_catatan, ct_summary = (
                _prepare_custom_asset_fields(
                    session,
                    custom_table_id=final_custom_table_id,
                    raw_custom_values=parsed.custom_values,
                    fallback_nama=final_nama,
                    fallback_lokasi=final_lokasi,
                    fallback_catatan=final_catatan,
                )
            )
            if ct_obj is not None:
                extra_raw["custom_table_id"] = ct_obj.id
                extra_raw["kategori_kustom"] = ct_obj.nama
                extra_raw["custom_values"] = coerced_vals
                extra_raw["ringkasan_kolom_kustom"] = ct_summary

        clean_extra = {k: v for k, v in extra_raw.items() if k.lower() not in FORBIDDEN_FIELDS}

        asset = Asset(
            id_aset=final_id_aset,
            asset_tag=final_id_aset,
            nama_aset=final_nama,
            nama=final_nama,
            kategori=parsed.kategori,
            custom_table_id=final_custom_table_id,
            peran=parsed.peran,
            merek=parsed.merek.strip(),
            model=parsed.model.strip(),
            serial_number=parsed.serial_number,
            lokasi=final_lokasi,
            detail_lokasi=parsed.detail_lokasi.strip(),
            penanggung_jawab=parsed.penanggung_jawab.strip(),
            pemakai_text=parsed.penanggung_jawab.strip(),
            status=parsed.status,
            kondisi=parsed.kondisi,
            tanggal_masuk=parsed.tanggal_masuk,
            tanggal_perolehan=parsed.tanggal_perolehan or parsed.tanggal_masuk,
            processor=parsed.processor.strip(),
            motherboard=parsed.motherboard.strip(),
            ram=parsed.ram.strip(),
            storage=parsed.storage.strip(),
            gpu=parsed.gpu.strip(),
            os=parsed.os.strip(),
            watt=parsed.watt,
            ukuran_layar=parsed.ukuran_layar.strip(),
            resolusi=parsed.resolusi.strip(),
            panel=parsed.panel.strip(),
            port_display=parsed.port_display.strip(),
            kapasitas_va=parsed.kapasitas_va,
            kapasitas_watt=parsed.kapasitas_watt,
            baterai=parsed.baterai.strip(),
            jumlah_baterai=parsed.jumlah_baterai,
            beban_perangkat=parsed.beban_perangkat.strip(),
            ip_address=parsed.ip_address.strip(),
            mac_address=parsed.mac_address.strip(),
            koneksi=parsed.koneksi.strip(),
            catatan=final_catatan,
            extra_specs=clean_extra,
            specs=dict(clean_extra),
        )
        session.add(asset)
        session.commit()
        session.refresh(asset)
        created_items.append(AssetPublic.from_asset(asset))

    return {"created_count": len(created_items), "items": created_items}


@router.post("", response_model=AssetPublic, status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetCreate,
    session: SessionDep,
    _: EditorUserDep,
) -> AssetPublic:
    """Membuat aset baru dengan ID otomatis dan validasi duplikat SN."""
    _check_duplicate_sn(session, payload.serial_number)
    jenis_hint = payload.peran or str((payload.attributes or {}).get("jenis") or "")

    if payload.id_aset and payload.id_aset.strip():
        final_id_aset = payload.id_aset.strip().upper()
        existing_code = session.exec(
            select(Asset).where(func.lower(Asset.id_aset) == final_id_aset.lower())
        ).first()
        if existing_code is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"ID aset '{final_id_aset}' sudah digunakan",
            )
    else:
        final_id_aset = generate_next_asset_id(session, payload.kategori, jenis=jenis_hint)

    extra_raw = dict(payload.model_extra or {})
    if payload.attributes:
        extra_raw.update(payload.attributes)
    if payload.kepemilikan:
        extra_raw["kepemilikan"] = payload.kepemilikan
    if payload.tanggal_keluar_gudang:
        extra_raw["tanggal_keluar_gudang"] = payload.tanggal_keluar_gudang
    if payload.kapasitas_watt > 0:
        extra_raw["kapasitas_watt"] = payload.kapasitas_watt

    final_nama = payload.nama_aset
    final_lokasi = payload.lokasi
    final_catatan = payload.catatan.strip()
    final_custom_table_id = payload.custom_table_id
    if payload.kategori.strip().lower() == "lainnya" and final_custom_table_id is not None:
        ct_obj, coerced_vals, final_nama, final_lokasi, final_catatan, ct_summary = (
            _prepare_custom_asset_fields(
                session,
                custom_table_id=final_custom_table_id,
                raw_custom_values=payload.custom_values,
                fallback_nama=final_nama,
                fallback_lokasi=final_lokasi,
                fallback_catatan=final_catatan,
            )
        )
        if ct_obj is not None:
            extra_raw["custom_table_id"] = ct_obj.id
            extra_raw["kategori_kustom"] = ct_obj.nama
            extra_raw["custom_values"] = coerced_vals
            extra_raw["ringkasan_kolom_kustom"] = ct_summary

    clean_extra = {k: v for k, v in extra_raw.items() if k.lower() not in FORBIDDEN_FIELDS}

    asset = Asset(
        id_aset=final_id_aset,
        asset_tag=final_id_aset,
        nama_aset=final_nama,
        nama=final_nama,
        kategori=payload.kategori,
        custom_table_id=final_custom_table_id,
        peran=payload.peran,
        merek=payload.merek.strip(),
        model=payload.model.strip(),
        serial_number=payload.serial_number,
        lokasi=final_lokasi,
        detail_lokasi=payload.detail_lokasi.strip(),
        penanggung_jawab=payload.penanggung_jawab.strip(),
        pemakai_text=payload.penanggung_jawab.strip(),
        status=payload.status,
        kondisi=payload.kondisi,
        tanggal_masuk=payload.tanggal_masuk,
        tanggal_perolehan=payload.tanggal_perolehan or payload.tanggal_masuk,
        processor=payload.processor.strip(),
        motherboard=payload.motherboard.strip(),
        ram=payload.ram.strip(),
        storage=payload.storage.strip(),
        gpu=payload.gpu.strip(),
        os=payload.os.strip(),
        watt=payload.watt,
        ukuran_layar=payload.ukuran_layar.strip(),
        resolusi=payload.resolusi.strip(),
        panel=payload.panel.strip(),
        port_display=payload.port_display.strip(),
        kapasitas_va=payload.kapasitas_va,
        kapasitas_watt=payload.kapasitas_watt,
        baterai=payload.baterai.strip(),
        jumlah_baterai=payload.jumlah_baterai,
        beban_perangkat=payload.beban_perangkat.strip(),
        ip_address=payload.ip_address.strip(),
        mac_address=payload.mac_address.strip(),
        koneksi=payload.koneksi.strip(),
        catatan=final_catatan,
        extra_specs=clean_extra,
        specs=dict(clean_extra),
    )
    session.add(asset)
    session.commit()
    session.refresh(asset)
    return AssetPublic.from_asset(asset)


_ATTR_TO_STR_COLUMN: dict[str, str] = {
    "cpu": "processor",
    "mainboard": "motherboard",
    "ram": "ram",
    "hdd_ssd": "storage",
    "vga": "gpu",
    "os": "os",
    "operasi_system": "os",
    "merk": "merek",
    "tipe_model": "model",
    "ukuran_layar": "ukuran_layar",
    "resolusi_layar": "resolusi",
    "jenis_aki": "baterai",
    "id_pc_terhubung": "beban_perangkat",
    "beban_perangkat": "beban_perangkat",
    "ruangan": "detail_lokasi",
    "ip_ssid": "ip_address",
    "jenis": "peran",
}

_COLUMN_TO_ATTR_KEYS: dict[str, tuple[str, ...]] = {
    "processor": ("cpu",),
    "motherboard": ("mainboard",),
    "ram": ("ram",),
    "storage": ("hdd_ssd", "storage"),
    "gpu": ("vga",),
    "os": ("os", "operasi_system"),
    "merek": ("merk",),
    "model": ("tipe_model",),
    "ukuran_layar": ("ukuran_layar",),
    "resolusi": ("resolusi_layar",),
    "baterai": ("jenis_aki",),
    "beban_perangkat": ("beban_perangkat", "id_pc_terhubung"),
    "detail_lokasi": ("ruangan",),
    "ip_address": ("ip_ssid",),
    "peran": ("jenis",),
}


def _apply_asset_update(
    id_aset: str,
    payload: AssetUpdate,
    session: Session,
) -> AssetPublic:
    asset = session.exec(
        select(Asset).where(func.lower(Asset.id_aset) == id_aset.strip().lower())
    ).first()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aset tidak ditemukan",
        )

    update_data = payload.model_dump(exclude_unset=True)

    if "ruangan" in update_data and "detail_lokasi" not in update_data:
        update_data["detail_lokasi"] = update_data.pop("ruangan") or ""
    else:
        update_data.pop("ruangan", None)

    if "pengguna" in update_data and "penanggung_jawab" not in update_data:
        update_data["penanggung_jawab"] = update_data.pop("pengguna") or ""
    else:
        update_data.pop("pengguna", None)

    if "digunakan_oleh" in update_data and "penanggung_jawab" not in update_data:
        update_data["penanggung_jawab"] = update_data.pop("digunakan_oleh") or ""
    else:
        update_data.pop("digunakan_oleh", None)

    if "tanggal_masuk_gudang" in update_data and "tanggal_masuk" not in update_data:
        update_data["tanggal_masuk"] = update_data.pop("tanggal_masuk_gudang")
    else:
        update_data.pop("tanggal_masuk_gudang", None)

    if "sn_pid" in update_data and "serial_number" not in update_data:
        update_data["serial_number"] = update_data.pop("sn_pid")
    else:
        update_data.pop("sn_pid", None)

    if "serial_number" in update_data:
        cleaned_sn = _clean_serial_number(update_data["serial_number"])
        _check_duplicate_sn(session, cleaned_sn, exclude_asset_id=asset.id)
        update_data["serial_number"] = cleaned_sn

    extra_specs = dict(asset.extra_specs or {})
    specs = dict(asset.specs or {})
    maint_lock_map = _compute_asset_maintenance_dates(
        session,
        asset_tags={asset.id_aset.strip().upper()},
    )
    maint_dates_locked = bool(
        maint_lock_map.get(asset.id_aset.strip().upper(), {}).get("has_records", False)
    )

    if "attributes" in update_data and isinstance(update_data["attributes"], dict):
        attrs_payload = update_data.pop("attributes")
        for k, v in attrs_payload.items():
            if k.lower() in FORBIDDEN_FIELDS:
                continue
            if maint_dates_locked and k.lower() in _MAINTENANCE_LOCKED_ATTRS:
                continue
            if k in _ATTR_TO_STR_COLUMN:
                col_name = _ATTR_TO_STR_COLUMN[k]
                str_val = "" if v is None else str(v).strip()
                extra_specs[k] = str_val
                specs[k] = str_val
                if k in ("os", "operasi_system"):
                    extra_specs["os"] = str_val
                    extra_specs["operasi_system"] = str_val
                    specs["os"] = str_val
                    specs["operasi_system"] = str_val
                elif k == "hdd_ssd":
                    specs["storage"] = str_val
                elif k == "id_pc_terhubung":
                    extra_specs["beban_perangkat"] = str_val
                    specs["beban_perangkat"] = str_val
                if col_name not in update_data:
                    update_data[col_name] = str_val
            elif k == "konektivitas":
                if isinstance(v, list):
                    kon_list = [str(x).strip() for x in v if str(x).strip()]
                elif v is None or not str(v).strip():
                    kon_list = []
                else:
                    kon_list = [p.strip() for p in str(v).split(",") if p.strip()]
                extra_specs["konektivitas"] = kon_list
                specs["konektivitas"] = kon_list
                if "port_display" not in update_data:
                    update_data["port_display"] = ", ".join(kon_list)
            elif k in ("kapasitas_watt", "kapasitas_va"):
                int_val = _parse_nonneg_int(v)
                stored_attr = int_val if int_val > 0 else ""
                extra_specs[k] = stored_attr
                specs[k] = stored_attr
                if k not in update_data:
                    update_data[k] = int_val
            else:
                extra_specs[k] = v
                specs[k] = v

    for col_name, attr_keys in _COLUMN_TO_ATTR_KEYS.items():
        if col_name in update_data:
            raw_v = update_data[col_name]
            str_val = "" if raw_v is None else str(raw_v).strip()
            update_data[col_name] = str_val
            for ak in attr_keys:
                extra_specs[ak] = str_val
                specs[ak] = str_val

    if "port_display" in update_data:
        pd_str = (
            ""
            if update_data["port_display"] is None
            else str(update_data["port_display"]).strip()
        )
        update_data["port_display"] = pd_str
        kon_list = [p.strip() for p in pd_str.split(",") if p.strip()] if pd_str else []
        extra_specs["konektivitas"] = kon_list
        specs["konektivitas"] = kon_list

    if "kapasitas_watt" in update_data:
        kw_val = _parse_nonneg_int(update_data["kapasitas_watt"])
        update_data["kapasitas_watt"] = kw_val
        extra_specs["kapasitas_watt"] = kw_val if kw_val > 0 else ""
        specs["kapasitas_watt"] = kw_val if kw_val > 0 else ""

    if "kapasitas_va" in update_data:
        kva_val = _parse_nonneg_int(update_data["kapasitas_va"])
        update_data["kapasitas_va"] = kva_val
        extra_specs["kapasitas_va"] = kva_val if kva_val > 0 else ""
        specs["kapasitas_va"] = kva_val if kva_val > 0 else ""

    if "kepemilikan" in update_data and update_data["kepemilikan"] is not None:
        kep_val = str(update_data.pop("kepemilikan")).strip()
        extra_specs["kepemilikan"] = kep_val
        specs["kepemilikan"] = kep_val

    if "tanggal_keluar_gudang" in update_data and update_data["tanggal_keluar_gudang"] is not None:
        tgl_keluar_val = str(update_data.pop("tanggal_keluar_gudang")).strip()
        extra_specs["tanggal_keluar_gudang"] = tgl_keluar_val
        specs["tanggal_keluar_gudang"] = tgl_keluar_val

    if "tanggal_masuk" in update_data:
        tgl_masuk_val = update_data["tanggal_masuk"]
        tgl_iso = tgl_masuk_val.isoformat() if isinstance(tgl_masuk_val, date) else ""
        extra_specs["tanggal_masuk_gudang"] = tgl_iso
        specs["tanggal_masuk_gudang"] = tgl_iso
        if "tanggal_perolehan" not in update_data:
            update_data["tanggal_perolehan"] = tgl_masuk_val

    if "penanggung_jawab" in update_data:
        pj_val = (
            ""
            if update_data["penanggung_jawab"] is None
            else str(update_data["penanggung_jawab"]).strip()
        )
        update_data["penanggung_jawab"] = pj_val
        update_data["pemakai_text"] = pj_val
        extra_specs["digunakan_oleh"] = pj_val
        specs["digunakan_oleh"] = pj_val

    if "nama_aset" in update_data and update_data["nama_aset"] is not None:
        nama_val = str(update_data["nama_aset"]).strip()
        update_data["nama_aset"] = nama_val
        update_data["nama"] = nama_val

    target_kat = str(update_data.get("kategori") or asset.kategori).strip().lower()

    if "lokasi" in update_data and update_data["lokasi"] is not None:
        if target_kat == "lainnya":
            update_data["lokasi"] = normalize_custom_location(str(update_data["lokasi"]))
        else:
            try:
                update_data["lokasi"] = _validate_location(str(update_data["lokasi"]))
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc),
                ) from exc

    incoming_custom_values = update_data.pop("custom_values", None)
    if (
        incoming_custom_values is None
        and isinstance(extra_specs.get("custom_values"), dict)
        and payload.attributes is not None
        and "custom_values" in payload.attributes
    ):
        incoming_custom_values = dict(payload.attributes["custom_values"])

    target_custom_table_id = (
        update_data["custom_table_id"]
        if "custom_table_id" in update_data
        else asset.custom_table_id
    )
    if target_kat == "lainnya" and target_custom_table_id is not None and (
        incoming_custom_values is not None or "custom_table_id" in update_data
    ):
        existing_cv = (
            dict((asset.extra_specs or {}).get("custom_values") or {})
            if isinstance((asset.extra_specs or {}).get("custom_values"), dict)
            else {}
        )
        ct_obj, coerced_vals, synced_nama, synced_lokasi, synced_catatan, ct_summary = (
            _prepare_custom_asset_fields(
                session,
                custom_table_id=target_custom_table_id,
                raw_custom_values=incoming_custom_values,
                existing_custom_values=existing_cv,
                fallback_nama=str(update_data.get("nama_aset") or asset.nama_aset),
                fallback_lokasi=str(
                    update_data["lokasi"] if "lokasi" in update_data else asset.lokasi
                ),
                fallback_catatan=str(
                    update_data["catatan"] if "catatan" in update_data else asset.catatan
                ),
            )
        )
        if ct_obj is not None:
            update_data["custom_table_id"] = ct_obj.id
            update_data["nama_aset"] = synced_nama
            update_data["nama"] = synced_nama
            update_data["lokasi"] = synced_lokasi
            update_data["catatan"] = synced_catatan
            extra_specs["custom_table_id"] = ct_obj.id
            extra_specs["kategori_kustom"] = ct_obj.nama
            extra_specs["custom_values"] = coerced_vals
            extra_specs["ringkasan_kolom_kustom"] = ct_summary
            specs["custom_table_id"] = ct_obj.id
            specs["kategori_kustom"] = ct_obj.nama
            specs["custom_values"] = coerced_vals
            specs["ringkasan_kolom_kustom"] = ct_summary

    if "status" in update_data and update_data["status"] is not None:
        update_data["status"] = normalize_asset_status(
            str(update_data["status"]),
            kategori=target_kat,
        )
    if "kondisi" in update_data and update_data["kondisi"] is not None:
        update_data["kondisi"] = normalize_asset_condition(
            str(update_data["kondisi"]),
            kategori=target_kat,
        )

    asset.extra_specs = extra_specs
    asset.specs = specs

    for field_name, val in update_data.items():
        if field_name.lower() in FORBIDDEN_FIELDS:
            continue
        if hasattr(asset, field_name) and field_name not in ("id", "id_aset", "created_at"):
            setattr(asset, field_name, val.strip() if isinstance(val, str) else val)

    asset.updated_at = utcnow()
    session.add(asset)
    session.commit()
    session.refresh(asset)
    rel_map = _build_relations_map(session, [asset])
    return AssetPublic.from_asset(asset, rel_map.get(asset.id_aset))


@router.put("/{id_aset}", response_model=AssetPublic)
def update_asset_put(
    id_aset: str,
    payload: AssetUpdate,
    session: SessionDep,
    _: EditorUserDep,
) -> AssetPublic:
    """Memperbarui data aset berdasarkan id_aset (PUT)."""
    return _apply_asset_update(id_aset, payload, session)


@router.patch("/{id_aset}", response_model=AssetPublic)
def update_asset_patch(
    id_aset: str,
    payload: AssetUpdate,
    session: SessionDep,
    _: EditorUserDep,
) -> AssetPublic:
    """Memperbarui sebagian data aset berdasarkan id_aset (PATCH)."""
    return _apply_asset_update(id_aset, payload, session)


@router.delete("/{id_aset}")
def delete_asset(
    id_aset: str,
    session: SessionDep,
    _: AdminUserDep,
) -> dict[str, str]:
    """Soft-delete aset berdasarkan id_aset setelah memastikan tidak ada relasi aktif (Seksi 13)."""
    asset = session.exec(
        select(Asset).where(
            func.lower(Asset.id_aset) == id_aset.strip().lower(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aset tidak ditemukan",
        )

    has_child = session.exec(
        select(Asset.id_aset).where(
            col(Asset.parent_asset_id) == asset.id_aset,
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if has_child:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Aset {asset.id_aset} masih memiliki komponen/perangkat terpasang "
                f"({has_child}). Lepas terlebih dahulu."
            ),
        )

    asset.deleted_at = utcnow()
    asset.updated_at = utcnow()
    session.add(asset)
    session.commit()
    return {"status": "ok", "id_aset": asset.id_aset}


@router.get("/{id_aset}/components/preview-impact")
def preview_component_move_impact(
    id_aset: str,
    session: SessionDep,
    _: CurrentUserDep,
    action: str = Query(default="pindah"),
    target_pc_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Menghitung dampak kapasitas sebelum & sesudah pemindahan komponen (Artboard 12)."""
    comp = session.exec(
        select(Asset).where(
            func.upper(Asset.id_aset) == id_aset.strip().upper(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if comp is None:
        raise HTTPException(status_code=404, detail="Komponen tidak ditemukan")

    sp = {**(comp.extra_specs or {}), **(comp.specs or {})}
    cap = _parse_capacity_gb(sp.get("kapasitas_gb") or comp.ram or comp.storage or comp.nama_aset)
    is_ram = comp.kategori.strip().lower() == "ram"
    label_metric = "RAM" if is_ram else "Storage"
    default_cap = 8 if is_ram else 256
    delta = cap or default_cap

    source_id = comp.parent_asset_id
    impacts: list[dict[str, str]] = []
    warning_msg = ""

    if source_id:
        src_totals = _compute_pc_component_totals(session, source_id)
        before_src = src_totals["ram_total_gb"] if is_ram else src_totals["storage_total_gb"]
        if before_src == 0:
            before_src = delta * 2
        after_src = max(0, before_src - delta)
        impacts.append(
            {
                "label": f"{source_id} {label_metric}",
                "change": f"{before_src} GB → {after_src} GB",
            }
        )

    clean_target = (target_pc_id or "").split("·")[0].strip().upper()
    if action.lower() in ("pindah", "pasang") and clean_target:
        tgt_asset = session.exec(
            select(Asset).where(
                func.upper(Asset.id_aset) == clean_target,
                col(Asset.deleted_at).is_(None),
            )
        ).first()
        if tgt_asset:
            tgt_totals = _compute_pc_component_totals(session, tgt_asset.id_aset)
            before_tgt = tgt_totals["ram_total_gb"] if is_ram else tgt_totals["storage_total_gb"]
            if before_tgt == 0:
                raw_spec = tgt_asset.ram if is_ram else tgt_asset.storage
                before_tgt = _parse_capacity_gb(raw_spec) or delta
            after_tgt = before_tgt + delta
            impacts.append(
                {
                    "label": f"{tgt_asset.id_aset} {label_metric}",
                    "change": f"{before_tgt} GB → {after_tgt} GB",
                }
            )
            # Peringatan non-blocking jika tipe DDR tidak cocok (Seksi 6)
            comp_tipe = str(sp.get("tipe") or "").upper()
            if is_ram and comp_tipe and tgt_asset.ram and comp_tipe not in tgt_asset.ram.upper():
                warning_msg = (
                    f"Peringatan: Tipe memori {comp_tipe} mungkin berbeda dengan spesifikasi "
                    f"induk {tgt_asset.id_aset} ({tgt_asset.ram})."
                )

    return {
        "component_id": comp.id_aset,
        "impacts": impacts,
        "warning": warning_msg,
        "needs_wipe_confirmation": (
            comp.kategori.strip().lower() in ("ssd", "hdd", "ssd/hdd")
            and str(sp.get("data_status") or "").lower() == "berisi data"
        ),
    }


@router.post("/components/mutate")
def mutate_component_unit(
    payload: dict[str, Any],
    session: SessionDep,
    current_user: EditorUserDep,
) -> dict[str, Any]:
    """Operasi atomik Pasang, Lepas, Pindah, dan Tandai Rusak komponen per unit (Seksi 6)."""
    comp_id = str(payload.get("component_id") or "").strip().upper()
    action = str(payload.get("action") or "pindah").strip().lower()
    raw_target = str(payload.get("target_pc_id") or "").strip()
    target_pc_id = raw_target.split("·")[0].strip().upper() if raw_target else ""
    slot = str(payload.get("slot") or "").strip()
    lokasi_cadangan = str(payload.get("lokasi") or "Gudang").strip()
    alasan = str(payload.get("alasan") or "Upgrade / Mutasi Komponen").strip()
    catatan = str(payload.get("catatan") or "").strip()
    raw_tgl = str(payload.get("tanggal") or "").strip()
    confirm_wipe = bool(payload.get("confirm_wipe", False))
    data_status_new = str(payload.get("data_status") or "").strip()

    try:
        tgl_mutasi = date.fromisoformat(raw_tgl) if raw_tgl else date.today()
    except ValueError:
        tgl_mutasi = date.today()

    # Kunci baris komponen (FOR UPDATE) agar tidak bisa dipasang ke 2 PC bersamaan (Seksi 6 & 19)
    comp = session.exec(
        select(Asset)
        .where(
            func.upper(Asset.id_aset) == comp_id,
            col(Asset.deleted_at).is_(None),
        )
        .with_for_update()
    ).first()
    if comp is None:
        raise HTTPException(status_code=404, detail=f"Komponen '{comp_id}' tidak ditemukan")

    old_parent_id = comp.parent_asset_id
    sp = {**(comp.extra_specs or {}), **(comp.specs or {})}
    is_disk = comp.kategori.strip().lower() in ("ssd", "hdd", "ssd/hdd")
    current_data_status = str(sp.get("data_status") or "Kosong").strip()

    if action in ("pasang", "pindah"):
        if not target_pc_id:
            raise HTTPException(status_code=422, detail="PC atau Server tujuan wajib dipilih")
        if old_parent_id and target_pc_id == old_parent_id.upper():
            raise HTTPException(
                status_code=422,
                detail="PC tujuan tidak boleh sama dengan PC asal",
            )
        target_pc = session.exec(
            select(Asset)
            .where(
                func.upper(Asset.id_aset) == target_pc_id,
                col(Asset.deleted_at).is_(None),
            )
            .with_for_update()
        ).first()
        if target_pc is None:
            raise HTTPException(
                status_code=404,
                detail=f"PC tujuan '{target_pc_id}' tidak ditemukan",
            )
        if target_pc.kategori.strip().lower() not in ("pc", "laptop", "server"):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Aset tujuan '{target_pc.id_aset}' ({target_pc.kategori}) bukan "
                    "PC/Laptop/Server"
                ),
            )
        # Validasi ketat Wipe Disk SSD/HDD (Seksi 6 & 19)
        if is_disk and current_data_status.lower() == "berisi data" and not confirm_wipe:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Disk {comp.id_aset} berstatus 'Berisi data'. Harap centang konfirmasi "
                    "bahwa data pada disk sudah dihapus (wipe) atau dipindah dengan aman."
                ),
            )
        if is_disk and confirm_wipe:
            sp["data_status"] = "Sudah di-wipe"

        if slot:
            sp["slot"] = slot
        sp["dipasang_sejak"] = format_date_id(tgl_mutasi.isoformat())

        comp.parent_asset_id = target_pc.id_aset
        comp.status = "Digunakan"
        comp.lokasi = target_pc.lokasi
        comp.pemakai_text = f"Terpasang di {target_pc.id_aset}"
        comp.penanggung_jawab = comp.pemakai_text
        dari_label = old_parent_id or f"Cadangan ({comp.lokasi})"
        ke_label = f"{target_pc.id_aset} ({slot or 'Slot Default'})"
        jenis_mv = "pindah" if old_parent_id else "pasang"

    elif action == "lepas":
        comp.parent_asset_id = None
        comp.status = "Cadangan"
        comp.lokasi = lokasi_cadangan or "Head Office (Office Blok 14)"
        comp.pemakai_text = "Cadangan · Gudang"
        comp.penanggung_jawab = "Cadangan · Gudang"
        if is_disk:
            sp["data_status"] = data_status_new or (
                "Sudah di-wipe" if confirm_wipe else "Berisi data"
            )
        dari_label = old_parent_id or "PC Induk"
        ke_label = f"Cadangan · {lokasi_cadangan}"
        jenis_mv = "lepas"

    elif action in ("rusak", "tandai_rusak"):
        comp.parent_asset_id = None
        comp.status = "Rusak"
        comp.kondisi = "Rusak"
        comp.pemakai_text = "Rusak · Gudang"
        comp.penanggung_jawab = "Rusak · Gudang"
        dari_label = old_parent_id or comp.lokasi
        ke_label = "Status: Rusak"
        jenis_mv = "ubah_status"
    else:
        raise HTTPException(status_code=422, detail=f"Tindakan '{action}' tidak dikenal")

    comp.specs = sp
    comp.extra_specs = sp
    comp.updated_at = utcnow()
    session.add(comp)
    session.flush()

    # Rekalkulasi otomatis kapasitas RAM & Storage pada PC asal dan PC tujuan
    if old_parent_id:
        _recalculate_parent_component_totals(session, old_parent_id)
    if comp.parent_asset_id:
        _recalculate_parent_component_totals(session, comp.parent_asset_id)

    session.add(
        AssetMovement(
            asset_id=comp.id_aset,
            jenis=jenis_mv,
            dari=dari_label[:150],
            ke=ke_label[:150],
            alasan=alasan[:150],
            catatan=catatan[:500],
            tanggal=tgl_mutasi,
            oleh=current_user.username,
        )
    )
    if old_parent_id:
        session.add(
            AssetMovement(
                asset_id=old_parent_id,
                jenis=jenis_mv,
                dari=f"{comp.id_aset} ({old_parent_id})",
                ke=ke_label[:150],
                alasan=alasan[:150],
                catatan=f"Komponen {comp.id_aset}: {catatan}"[:500],
                tanggal=tgl_mutasi,
                oleh=current_user.username,
            )
        )
    if comp.parent_asset_id and comp.parent_asset_id != old_parent_id:
        session.add(
            AssetMovement(
                asset_id=comp.parent_asset_id,
                jenis=jenis_mv,
                dari=dari_label[:150],
                ke=f"{comp.id_aset} -> {comp.parent_asset_id}",
                alasan=alasan[:150],
                catatan=f"Komponen {comp.id_aset}: {catatan}"[:500],
                tanggal=tgl_mutasi,
                oleh=current_user.username,
            )
        )

    record_audit_log(
        session,
        username=current_user.username,
        nama_pengguna=getattr(current_user, "full_name", current_user.username),
        role=current_user.role,
        aksi=f"Komponen {jenis_mv.title()}",
        modul="Inventory",
        target_id=comp.id_aset,
        detail=f"{comp.id_aset}: {dari_label} -> {ke_label} ({alasan})",
        level_risiko="Sedang",
    )
    session.commit()
    return {"status": "ok", "component_id": comp.id_aset, "action": jenis_mv}


@router.post("/{id_aset}/components/convert-wizard")
def convert_legacy_specs_to_components(
    id_aset: str,
    payload: dict[str, Any],
    session: SessionDep,
    current_user: EditorUserDep,
) -> dict[str, Any]:
    """Wizard Konversi spesifikasi teks lama PC/Server menjadi komponen per unit (Seksi 15.5)."""
    parent = session.exec(
        select(Asset).where(
            func.upper(Asset.id_aset) == id_aset.strip().lower().upper(),
            col(Asset.deleted_at).is_(None),
        )
    ).first()
    if parent is None:
        raise HTTPException(status_code=404, detail="Aset induk tidak ditemukan")

    items = payload.get("items")
    if not isinstance(items, list) or not items:
        # Buat usulan otomatis dari teks parent.ram dan parent.storage
        ram_cap = _parse_capacity_gb(parent.ram) or 16
        parent_ram_u = (parent.ram or "").upper()
        if "DDR5" in parent_ram_u:
            ram_type = "DDR5"
        elif "DDR3" in parent_ram_u:
            ram_type = "DDR3"
        else:
            ram_type = "DDR4"

        st_cap = _parse_capacity_gb(parent.storage) or 512
        parent_st_u = (parent.storage or "").upper()
        if "NVME" in parent_st_u:
            st_type = "NVMe"
        elif "HDD" in parent_st_u:
            st_type = "HDD"
        else:
            st_type = "SATA"

        if ram_cap >= 16:
            items = [
                {
                    "kategori": "RAM",
                    "tipe": ram_type,
                    "kapasitas_gb": ram_cap // 2,
                    "slot": "DIMM 1",
                },
                {
                    "kategori": "RAM",
                    "tipe": ram_type,
                    "kapasitas_gb": ram_cap // 2,
                    "slot": "DIMM 2",
                },
            ]
        else:
            items = [
                {
                    "kategori": "RAM",
                    "tipe": ram_type,
                    "kapasitas_gb": ram_cap,
                    "slot": "DIMM 1",
                },
            ]
        items.append(
            {
                "kategori": "SSD",
                "tipe": st_type,
                "kapasitas_gb": st_cap,
                "slot": "M.2" if st_type == "NVMe" else "SATA 1",
            }
        )

    created_tags: list[str] = []
    for it in items:
        kat = str(it.get("kategori") or "RAM").strip().upper()
        if kat not in ("RAM", "SSD", "HDD", "VGA", "PSU"):
            kat = "RAM"
        tipe = str(it.get("tipe") or ("DDR4" if kat == "RAM" else "NVMe")).strip()
        cap_gb = int(it.get("kapasitas_gb") or (8 if kat == "RAM" else 512))
        slot = str(it.get("slot") or ("DIMM 1" if kat == "RAM" else "M.2")).strip()
        new_tag = generate_next_asset_id(session, kat)
        nama_comp = f"{kat} {tipe} {cap_gb} GB"
        sp_comp = {
            "tipe": tipe,
            "kapasitas_gb": cap_gb,
            "slot": slot,
            "dipasang_sejak": "Jun 2025",
            "data_status": "Berisi data" if kat in ("SSD", "HDD") else "Kosong",
            "kepemilikan": "XML",
        }
        comp_asset = Asset(
            id_aset=new_tag,
            asset_tag=new_tag,
            nama_aset=nama_comp,
            nama=nama_comp,
            kategori=kat,
            merek="Kingston" if kat == "RAM" else "Samsung",
            model=f"{tipe} {cap_gb}GB",
            lokasi=parent.lokasi,
            penanggung_jawab=f"Terpasang di {parent.id_aset}",
            pemakai_text=f"Terpasang di {parent.id_aset}",
            parent_asset_id=parent.id_aset,
            status="Digunakan",
            kondisi="Baik",
            tanggal_masuk=parent.tanggal_masuk or date.today(),
            tanggal_perolehan=parent.tanggal_perolehan or date.today(),
            ram=f"{cap_gb}GB {tipe}" if kat == "RAM" else "",
            storage=f"{tipe} {cap_gb}GB" if kat in ("SSD", "HDD") else "",
            specs=sp_comp,
            extra_specs=sp_comp,
            tracking="unit",
            qty=1,
            created_by=current_user.username,
        )
        session.add(comp_asset)
        session.flush()
        created_tags.append(new_tag)

    _recalculate_parent_component_totals(session, parent.id_aset)
    session.add(
        AssetMovement(
            asset_id=parent.id_aset,
            jenis="pasang",
            dari="Konversi Spesifikasi Teks",
            ke=", ".join(created_tags),
            alasan="Wizard Konversi Komponen per Unit",
            tanggal=date.today(),
            oleh=current_user.username,
        )
    )
    session.commit()
    return {"status": "ok", "parent_id": parent.id_aset, "created_components": created_tags}
