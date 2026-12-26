import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def alembic_cfg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    db_file = tmp_path / "mig.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    get_settings.cache_clear()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return cfg


def test_upgrade_head_creates_version_table(alembic_cfg: Config, tmp_path: Path) -> None:
    command.upgrade(alembic_cfg, "head")
    engine = create_engine(f"sqlite:///{tmp_path / 'mig.db'}")
    assert "alembic_version" in inspect(engine).get_table_names()


def test_models_and_migrations_are_in_sync(alembic_cfg: Config) -> None:
    command.upgrade(alembic_cfg, "head")
    command.check(alembic_cfg)  # gagal bila model berbeda dari migrasi


def test_downgrade_base_works(alembic_cfg: Config) -> None:
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")


def test_migration_0015_migrates_legacy_lainnya_and_downgrade_minus_1(
    alembic_cfg: Config,
    tmp_path: Path,
) -> None:
    """Migrasi 0015 memindahkan item lama Lainnya tanpa hilang dan downgrade -1 berjalan bersih."""
    command.upgrade(alembic_cfg, "0014")
    engine = create_engine(f"sqlite:///{tmp_path / 'mig.db'}")

    def _build_legacy_row(table: sa.Table, overrides: dict[str, Any]) -> dict[str, Any]:
        row: dict[str, Any] = {}
        now_utc = datetime.now(UTC)
        for col in table.columns:
            if col.name == "id":
                continue
            if col.name in overrides:
                row[col.name] = overrides[col.name]
                continue
            if col.nullable:
                continue
            if isinstance(col.type, sa.Boolean):
                row[col.name] = False
            elif isinstance(col.type, sa.Integer):
                row[col.name] = 1 if col.name == "qty" else 0
            elif isinstance(col.type, sa.DateTime):
                row[col.name] = now_utc
            elif isinstance(col.type, sa.Date):
                row[col.name] = date.today()
            elif isinstance(col.type, sa.JSON):
                row[col.name] = {}
            else:
                row[col.name] = ""
        return row

    with engine.begin() as conn:
        assets_tbl = sa.Table("assets", sa.MetaData(), autoload_with=conn)
        conn.execute(
            assets_tbl.insert(),
            [
                _build_legacy_row(
                    assets_tbl,
                    {
                        "id_aset": "AST-001",
                        "asset_tag": "AST-001",
                        "nama_aset": "Obeng Set Tekiro",
                        "nama": "Obeng Set Tekiro",
                        "kategori": "Lainnya",
                        "lokasi": "Blok 12",
                        "status": "Digunakan",
                        "kondisi": "Baik",
                        "catatan": "Untuk teknisi",
                        "extra_specs": {
                            "kategori_kustom": "Alat Kerja",
                            "custom_fields": [{"label": "Harga", "value": "75000"}],
                        },
                        "specs": {},
                    },
                ),
                _build_legacy_row(
                    assets_tbl,
                    {
                        "id_aset": "AST-002",
                        "asset_tag": "AST-002",
                        "nama_aset": "Tangga Lipat 2M",
                        "nama": "Tangga Lipat 2M",
                        "kategori": "Lainnya",
                        "lokasi": "Blok 14",
                        "status": "Digunakan",
                        "kondisi": "Baik",
                        "catatan": "",
                        "extra_specs": {
                            "ringkasan_kolom_kustom": "Bahan: Aluminium | Tinggi: 2m",
                        },
                        "specs": {},
                    },
                ),
            ],
        )

    command.upgrade(alembic_cfg, "head")
    assert "custom_asset_tables" in inspect(engine).get_table_names()
    assert "custom_table_id" in [c["name"] for c in inspect(engine).get_columns("assets")]

    with engine.connect() as conn:
        tables = conn.execute(
            sa.text("SELECT id, nama, columns FROM custom_asset_tables ORDER BY id")
        ).fetchall()
        table_by_name = {t[1]: t[0] for t in tables}
        assert "Alat Kerja" in table_by_name
        assert "Umum" in table_by_name

        migrated = conn.execute(
            sa.text(
                "SELECT id_aset, custom_table_id, extra_specs FROM assets ORDER BY id_aset"
            )
        ).fetchall()
        assert len(migrated) == 2

        by_id = {m[0]: (m[1], m[2]) for m in migrated}
        tid_1, raw_ex_1 = by_id["AST-001"]
        ex_1 = json.loads(raw_ex_1) if isinstance(raw_ex_1, str) else raw_ex_1
        assert tid_1 == table_by_name["Alat Kerja"]
        assert ex_1["custom_values"]["nama"] == "Obeng Set Tekiro"
        assert ex_1["custom_values"]["harga"] == "75000"
        assert ex_1["custom_values"]["lokasi"] == "Blok 12"
        assert ex_1["custom_values"]["keterangan"] == "Untuk teknisi"

        tid_2, raw_ex_2 = by_id["AST-002"]
        ex_2 = json.loads(raw_ex_2) if isinstance(raw_ex_2, str) else raw_ex_2
        assert tid_2 == table_by_name["Umum"]
        assert ex_2["custom_values"]["nama"] == "Tangga Lipat 2M"
        assert ex_2["custom_values"]["bahan"] == "Aluminium"
        assert ex_2["custom_values"]["tinggi"] == "2m"
        assert ex_2["custom_values"]["lokasi"] == "Blok 14"

    command.downgrade(alembic_cfg, "-1")
    assert "custom_asset_tables" not in inspect(engine).get_table_names()
    assert "custom_table_id" not in [c["name"] for c in inspect(engine).get_columns("assets")]

    with engine.connect() as conn:
        remaining = conn.execute(
            sa.text("SELECT id_aset FROM assets ORDER BY id_aset")
        ).fetchall()
        assert [r[0] for r in remaining] == ["AST-001", "AST-002"]

    command.upgrade(alembic_cfg, "head")
    assert "custom_asset_tables" in inspect(engine).get_table_names()
