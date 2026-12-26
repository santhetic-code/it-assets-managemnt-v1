"""tambah tabel kustom untuk menu Lainnya dan migrasi item lama

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-26 09:00:00.000000
"""

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _as_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            return {}
    return {}


def _slugify(text: str, fallback: str = "kolom") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", (text or "").strip().lower()).strip("_")
    return cleaned or fallback


def _extract_legacy_pairs(extra: dict[str, Any]) -> list[tuple[str, str]]:
    """Ekstrak pasangan (label, nilai) dari struktur lama Lainnya tanpa menghilangkan data."""
    pairs: list[tuple[str, str]] = []
    seen_labels: set[str] = set()

    def _add(label: str, val: Any) -> None:
        lbl = str(label or "").strip()
        v_str = "" if val is None else str(val).strip()
        if not lbl:
            return
        low = lbl.lower()
        if low in seen_labels:
            return
        seen_labels.add(low)
        pairs.append((lbl, v_str))

    raw_cv = extra.get("custom_values")
    if isinstance(raw_cv, dict):
        for k, v in raw_cv.items():
            _add(str(k).replace("_", " ").strip().title(), v)

    for list_key in ("kolom_kustom", "custom_fields"):
        raw_list = extra.get(list_key)
        if isinstance(raw_list, list):
            for entry in raw_list:
                if isinstance(entry, dict):
                    lbl = str(entry.get("label") or entry.get("key") or "").strip()
                    val = entry.get("value")
                    if val is None:
                        val = entry.get("nilai", "")
                    _add(lbl, val)
        elif isinstance(raw_list, dict):
            for k, v in raw_list.items():
                _add(str(k), v)

    summary_str = str(extra.get("ringkasan_kolom_kustom") or "").strip()
    if summary_str and summary_str not in ("-", "—"):
        chunks = re.split(r"\s*[|;·]\s*", summary_str)
        for chunk in chunks:
            part = chunk.strip()
            if not part:
                continue
            if ":" in part:
                lbl, val = part.split(":", 1)
                _add(lbl.strip(), val.strip())
            else:
                _add("Detail", part)

    return pairs


def upgrade() -> None:
    op.create_table(
        "custom_asset_tables",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("nama", sa.String(length=120), nullable=False),
        sa.Column("columns", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column(
            "created_by",
            sa.String(length=80),
            nullable=False,
            server_default="system",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_custom_asset_tables"),
    )
    op.create_index(
        "ix_custom_asset_tables_slug",
        "custom_asset_tables",
        ["slug"],
        unique=True,
    )
    op.create_index(
        "ix_custom_asset_tables_nama",
        "custom_asset_tables",
        ["nama"],
        unique=False,
    )

    op.add_column(
        "assets",
        sa.Column("custom_table_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_assets_custom_table_id",
        "assets",
        ["custom_table_id"],
        unique=False,
    )

    # Pindahkan item lama kategori "Lainnya" / "Aset lain" ke tabel kustom tanpa kehilangan data
    conn = op.get_bind()
    assets_tbl = sa.table(
        "assets",
        sa.column("id", sa.Integer),
        sa.column("nama_aset", sa.String),
        sa.column("kategori", sa.String),
        sa.column("lokasi", sa.String),
        sa.column("catatan", sa.String),
        sa.column("extra_specs", sa.JSON),
        sa.column("specs", sa.JSON),
        sa.column("custom_table_id", sa.Integer),
    )
    custom_tables_tbl = sa.table(
        "custom_asset_tables",
        sa.column("id", sa.Integer),
        sa.column("slug", sa.String),
        sa.column("nama", sa.String),
        sa.column("columns", sa.JSON),
        sa.column("created_by", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )

    legacy_rows = conn.execute(
        sa.select(
            assets_tbl.c.id,
            assets_tbl.c.nama_aset,
            assets_tbl.c.lokasi,
            assets_tbl.c.catatan,
            assets_tbl.c.extra_specs,
            assets_tbl.c.specs,
        ).where(sa.func.lower(assets_tbl.c.kategori).in_(["lainnya", "aset lain"]))
    ).fetchall()

    if not legacy_rows:
        return

    grouped: dict[str, dict[str, Any]] = {}
    for row in legacy_rows:
        extra = {**_as_dict(row.specs), **_as_dict(row.extra_specs)}
        raw_name = str(extra.get("kategori_kustom") or "").strip()
        table_name = raw_name if raw_name and raw_name not in ("-", "—") else "Umum"
        group_key = table_name.lower()
        if group_key not in grouped:
            grouped[group_key] = {"nama": table_name, "rows": []}
        grouped[group_key]["rows"].append((row, extra))

    now_utc = datetime.now(UTC)
    used_slugs: set[str] = set()

    for grp in grouped.values():
        table_name = grp["nama"]
        base_slug = _slugify(table_name, fallback="tabel")
        slug = base_slug
        suffix = 2
        while slug in used_slugs:
            slug = f"{base_slug}_{suffix}"
            suffix += 1
        used_slugs.add(slug)

        columns_by_key: dict[str, dict[str, str]] = {
            "nama": {"key": "nama", "label": "Nama", "type": "Teks"}
        }
        row_extracted: list[tuple[Any, dict[str, Any], list[tuple[str, str]]]] = []
        has_lokasi = False
        has_keterangan = False

        for row, extra in grp["rows"]:
            pairs = _extract_legacy_pairs(extra)
            row_extracted.append((row, extra, pairs))
            if str(row.lokasi or "").strip() not in ("", "-", "—"):
                has_lokasi = True
            if str(row.catatan or "").strip() not in ("", "-", "—"):
                has_keterangan = True
            for lbl, _ in pairs:
                col_key = _slugify(lbl, fallback="kolom")
                if col_key not in columns_by_key:
                    columns_by_key[col_key] = {
                        "key": col_key,
                        "label": lbl,
                        "type": "Teks",
                    }

        if has_lokasi and "lokasi" not in columns_by_key:
            columns_by_key["lokasi"] = {
                "key": "lokasi",
                "label": "Lokasi",
                "type": "Teks",
            }
        if has_keterangan and "keterangan" not in columns_by_key:
            columns_by_key["keterangan"] = {
                "key": "keterangan",
                "label": "Keterangan",
                "type": "Teks",
            }

        columns_list = list(columns_by_key.values())
        conn.execute(
            custom_tables_tbl.insert().values(
                slug=slug,
                nama=table_name,
                columns=columns_list,
                created_by="migration",
                created_at=now_utc,
                updated_at=now_utc,
            )
        )
        table_id = conn.execute(
            sa.select(custom_tables_tbl.c.id).where(custom_tables_tbl.c.slug == slug)
        ).scalar_one()

        for row, extra, pairs in row_extracted:
            custom_values: dict[str, Any] = {}
            if str(row.nama_aset or "").strip():
                custom_values["nama"] = str(row.nama_aset).strip()
            for lbl, val in pairs:
                col_key = _slugify(lbl, fallback="kolom")
                if val != "" or col_key not in custom_values:
                    custom_values[col_key] = val
            if "lokasi" in columns_by_key and not str(custom_values.get("lokasi") or "").strip():
                loc_str = str(row.lokasi or "").strip()
                if loc_str not in ("-", "—"):
                    custom_values["lokasi"] = loc_str
            if (
                "keterangan" in columns_by_key
                and not str(custom_values.get("keterangan") or "").strip()
            ):
                cat_str = str(row.catatan or "").strip()
                if cat_str not in ("-", "—"):
                    custom_values["keterangan"] = cat_str

            summary_parts = [
                f"{c['label']}: {custom_values[c['key']]}"
                for c in columns_list
                if str(custom_values.get(c["key"], "")).strip()
            ]

            new_extra = dict(extra)
            new_extra["custom_table_id"] = table_id
            new_extra["kategori_kustom"] = table_name
            new_extra["custom_values"] = custom_values
            if summary_parts:
                new_extra["ringkasan_kolom_kustom"] = " | ".join(summary_parts)

            new_specs = {**_as_dict(row.specs), **new_extra}
            conn.execute(
                assets_tbl.update()
                .where(assets_tbl.c.id == row.id)
                .values(
                    custom_table_id=table_id,
                    extra_specs=new_extra,
                    specs=new_specs,
                )
            )


def downgrade() -> None:
    op.drop_index("ix_assets_custom_table_id", table_name="assets")
    op.drop_column("assets", "custom_table_id")
    op.drop_index("ix_custom_asset_tables_nama", table_name="custom_asset_tables")
    op.drop_index("ix_custom_asset_tables_slug", table_name="custom_asset_tables")
    op.drop_table("custom_asset_tables")
