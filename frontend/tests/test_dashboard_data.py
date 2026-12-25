"""
Unit Tests (pytest) untuk Tahap 11B:
- Kalkulasi Power Service (total_tdp & energi_kwh_bulan)
- Seed Server dari CSV (rekap_watt_server.csv)
- Seed Pembelian dari CSV (rekap_pembelian.csv)
- Dashboard Metrics Calculation (dashboard_service.py)
- Sinkronisasi Dashboard Mock dan URL Parametrik AssetState
"""

from typing import Any
from unittest.mock import MagicMock

import pytest

from itam_pro.services.dashboard_service import calculate_dashboard_metrics
from itam_pro.services.mock.dashboard_mock import get_mock_dashboard_summary
from itam_pro.services.mock.finance_mock import MOCK_PURCHASES
from itam_pro.services.mock.seed import MOCK_ASSETS, _load_server_csv
from itam_pro.services.power_service import energi_kwh_bulan, total_tdp
from itam_pro.states.asset_state import AssetState


def test_power_service_calculations() -> None:
    """1. Uji fungsi kalkulasi TDP total dan estimasi energi kWh bulanan."""
    sample_assets: list[dict[str, Any]] = [
        {"attributes": {"tdp_total_w": "250.5"}},
        {"attributes": {"tdp_total_w": 149.5}},
        {"attributes": {"tdp_total_w": "invalid"}},
        {"attributes": {}},
        {},
    ]
    total_w = total_tdp(sample_assets)
    assert total_w == 400.0

    # Default jam = 720 (30 hari * 24 jam)
    # (400 / 1000) * 720 = 288.0 kWh
    assert energi_kwh_bulan(total_w) == 288.0
    # Custom jam = 24 jam
    assert energi_kwh_bulan(total_w, jam=24) == pytest.approx(9.6)

    # List kosong
    assert total_tdp([]) == 0.0
    assert energi_kwh_bulan(0.0) == 0.0


def test_rekap_watt_server_csv_loaded() -> None:
    """2. Uji hasil parsing rekap_watt_server.csv ke dalam format Server ITAM Pro."""
    loaded_servers = _load_server_csv()
    assert len(loaded_servers) > 0

    first_server = loaded_servers[0]
    assert first_server["kategori"] == "Server"
    assert first_server["id_aset"].startswith("SRV-")
    assert "tdp_total_w" in first_server["attributes"]
    assert "cpu" in first_server["attributes"]
    assert "ram" in first_server["attributes"]
    assert "hdd_ssd" in first_server["attributes"]

    # Pastikan server juga terdaftar di MOCK_ASSETS
    server_in_mock = [a for a in MOCK_ASSETS if a.get("kategori") == "Server"]
    assert len(server_in_mock) >= len(loaded_servers)


def test_rekap_pembelian_csv_loaded() -> None:
    """3. Uji hasil parsing rekap_pembelian.csv ke MOCK_PURCHASES."""
    assert len(MOCK_PURCHASES) > 0
    first_purchase = MOCK_PURCHASES[0]
    assert first_purchase["id_pembelian"].startswith("PRC-CSV-")
    assert "tanggal" in first_purchase
    assert "harga" in first_purchase
    assert isinstance(first_purchase["harga"], int)
    assert isinstance(first_purchase["pcs"], int)
    assert first_purchase["pcs"] >= 1
    assert first_purchase["dibeli_oleh"] == "Data CSV"


def test_calculate_dashboard_metrics() -> None:
    """4. Uji fungsi terpusat calculate_dashboard_metrics."""
    metrics = calculate_dashboard_metrics()

    assert "kpis" in metrics
    kpis = metrics["kpis"]
    assert kpis["total_assets"] == len(MOCK_ASSETS)
    assert kpis["in_use_assets"] <= kpis["total_assets"]
    assert 0 <= kpis["in_use_percent"] <= 100
    assert kpis["server_power_kw"] >= 0.0
    assert kpis["server_energy_kwh_month"] >= 0.0

    assert "monthly_purchases" in metrics
    purchases = metrics["monthly_purchases"]
    assert len(purchases) >= 1
    assert purchases[-1]["is_latest"] is True
    for p in purchases:
        assert "month" in p
        assert "amount_million" in p
        assert p["amount_million"] > 0

    expected_total_rp = sum(int(p["harga"]) * int(p["pcs"]) for p in MOCK_PURCHASES)
    assert metrics["purchase_total_rp"] == expected_total_rp

    assert "assets_by_category" in metrics
    categories = metrics["assets_by_category"]
    assert any(c["name"] == "Server" for c in categories)

    assert "ip_conflict_count" in metrics


def test_dashboard_mock_integration_with_service() -> None:
    """5. Uji get_mock_dashboard_summary menggunakan data dari calculate_dashboard_metrics."""
    summary = get_mock_dashboard_summary()
    assert "kpis" in summary
    assert "monthly_purchases" in summary
    assert "assets_by_category" in summary
    assert "ups_loads" in summary
    assert "attention_items" in summary
    assert "recent_activities" in summary

    # Total assets harus sama dengan panjang MOCK_ASSETS
    assert summary["kpis"]["total_assets"] == len(MOCK_ASSETS)
    assert len(summary["monthly_purchases"]) >= 1
    assert len(summary["ups_loads"]) <= 3


@pytest.mark.anyio
async def test_asset_state_url_parametric_query() -> None:
    """6. Uji penanganan argumen query URL ?status dan ?kategori pada AssetState."""
    mock_router = MagicMock()
    parent_state = MagicMock()
    parent_state.parent_state = None
    parent_state.dirty_substates = set()
    parent_state.router = mock_router
    parent_state._router = mock_router

    state = AssetState()
    object.__setattr__(state, "parent_state", parent_state)
    page: Any = mock_router.page

    # Simulasi ?status=Digunakan
    page.params = {"status": "Digunakan"}
    page.path = "/assets"
    mock_router.url.query_parameters = {"status": "Digunakan"}
    mock_router.url.path = "/assets"
    await state.load_view_data()

    assert state.status_filter == "Digunakan"
    assert state.kategori_filter == ""
    assert all(item.get("status") == "Digunakan" for item in state.items)

    # Simulasi ?kategori=Monitor
    page.params = {"kategori": "Monitor"}
    page.path = "/assets"
    mock_router.url.query_parameters = {"kategori": "Monitor"}
    mock_router.url.path = "/assets"
    await state.load_view_data()

    assert state.status_filter == ""
    assert state.kategori_filter == "Monitor"
    assert all(item.get("kategori") == "Monitor" for item in state.items)


def test_dashboard_consistency_ups_and_important_activities() -> None:
    """7. Uji konsistensi UPS-001 (maintenance vs seed) dan filter Aktivitas Penting."""
    from itam_pro.services.mock.maintenance_mock import query_maintenance_plans

    summary = get_mock_dashboard_summary()

    # Aktivitas Penting tidak boleh memuat login berhasil
    for act in summary["recent_activities"]:
        aksi_low = str(act.get("aksi") or act.get("action") or "").lower()
        assert not (
            aksi_low in ("user.login", "login", "login_berhasil")
            and act.get("hasil") == "Berhasil"
        )

    # UPS-001 di jadwal maintenance harus memakai nama aset dari seed.py
    plans = query_maintenance_plans(page=1, page_size=50)["items"]
    mp_ups1 = next((p for p in plans if p["id"] == "MP-011"), None)
    seed_ups1 = next((a for a in MOCK_ASSETS if a.get("id_aset") == "UPS-001"), None)
    assert mp_ups1 is not None
    assert seed_ups1 is not None
    assert seed_ups1["nama_aset"] in mp_ups1["objek_display"]


def test_dashboard_activity_failed_login_attribution() -> None:
    """8. Uji normalisasi Aktivitas Penting: login gagal & login sukses."""
    from itam_pro.states.dashboard_state import _normalize_dashboard_activity

    failed = _normalize_dashboard_activity(
        {
            "aksi": "login_gagal",
            "aksi_label": "Login gagal",
            "nama_pengguna": "Administrator IT",
            "target_id": "ADMIN",
            "tanggal_wib": "25 Nov 2026",
            "jam_wib": "13:10 WIB",
            "tingkat": "Peringatan",
            "hasil": "Ditolak",
        }
    )
    assert failed is not None
    assert failed["actor"] == "Tidak terautentikasi"
    assert "ADMIN" in failed["title"]
    assert failed["is_warning"] is True

    success = _normalize_dashboard_activity(
        {
            "aksi": "user.login",
            "aksi_label": "Login berhasil",
            "nama_pengguna": "Administrator IT",
            "hasil": "Berhasil",
        }
    )
    assert success is None


@pytest.mark.anyio
async def test_tahap4_dashboard_counts_all_categories_including_ram_and_ssd(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tahap 4: Dashboard Aset per Kategori menghitung RAM, SSD & HDD, dan seluruh kategori."""
    from copy import deepcopy

    import itam_pro.config as frontend_config
    import itam_pro.services.api_client as api_client_module
    import itam_pro.states.dashboard_state as dashboard_state_module
    from itam_pro.services.mock.seed import _PREFIX_COUNTERS, create_mock_assets
    from itam_pro.states.dashboard_state import DashboardState

    monkeypatch.setattr(frontend_config, "USE_MOCK", True)
    monkeypatch.setattr(api_client_module, "USE_MOCK", True)
    monkeypatch.setattr(dashboard_state_module, "USE_MOCK", True)

    original_snapshot = deepcopy(MOCK_ASSETS)
    original_counters = deepcopy(_PREFIX_COUNTERS)
    try:
        # 1. Data bawaan seed: total donut harus sama persis dengan len(MOCK_ASSETS)
        base_metrics = calculate_dashboard_metrics()
        base_cats = {c["name"]: c["count"] for c in base_metrics["assets_by_category"]}
        assert sum(base_cats.values()) == len(MOCK_ASSETS)
        assert base_cats.get("RAM", 0) >= 1
        assert base_cats.get("SSD & HDD", 0) >= 1

        # 2. Tambah aset di kategori umum lain & muat DashboardState
        for kat, nama in [
            ("Laptop", "Laptop Test"),
            ("AC", "AC Test"),
            ("CCTV", "CCTV Test"),
            ("Jaringan", "Switch Test"),
            ("Lainnya", "Obeng Test"),
        ]:
            create_mock_assets(
                {
                    "nama_aset": nama,
                    "kategori": kat,
                    "lokasi": "Blok 14",
                    "status": "Aktif" if kat == "CCTV" else "Digunakan",
                }
            )

        dash_state = DashboardState()
        await dash_state.load_dashboard()

        donut_sum = sum(int(item["value"]) for item in dash_state.category_assets)
        assert donut_sum == len(MOCK_ASSETS)
        donut_map = {item["name"]: item for item in dash_state.category_assets}
        for expected_name in ("RAM", "SSD & HDD", "Laptop", "AC", "CCTV", "Jaringan", "Lainnya"):
            assert expected_name in donut_map
            assert "&" not in donut_map[expected_name]["href"]
    finally:
        MOCK_ASSETS[:] = original_snapshot
        _PREFIX_COUNTERS.clear()
        _PREFIX_COUNTERS.update(original_counters)
