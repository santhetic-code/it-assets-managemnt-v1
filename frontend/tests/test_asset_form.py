import asyncio
from copy import deepcopy
from datetime import date

import pytest

import itam_pro.config as frontend_config
import itam_pro.services.api_client as api_client_module
import itam_pro.states.asset_state as asset_state_module
from itam_pro.services.api_client import api_client
from itam_pro.services.mock.ip_mock import MOCK_IP_ENTRIES, query_mock_ip_entries
from itam_pro.services.mock.seed import MOCK_ASSETS, flatten_asset_row
from itam_pro.states.asset_state import AssetState
from itam_pro.states.ip_state import IPState


@pytest.fixture(autouse=True)
def _force_mock_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pastikan unit test form tidak bergantung pada USE_MOCK di .env lokal."""
    monkeypatch.setattr(frontend_config, "USE_MOCK", True)
    monkeypatch.setattr(api_client_module, "USE_MOCK", True)
    monkeypatch.setattr(asset_state_module, "USE_MOCK", True)


def test_duplicate_count_validation() -> None:
    # Simulasi instance state (untuk pengujian method)
    state = AssetState()

    # Harus di-cap ke 50
    state.set_duplicate_count("100")
    assert state.duplicate_count_form == 50

    # Harus di-cap ke 1 (minimal)
    state.set_duplicate_count("-5")
    assert state.duplicate_count_form == 1

    # Gagal parsing integer murni (misal karakter "²" dari isdigit() bypass)
    state.set_duplicate_count("2²")
    assert state.duplicate_count_form == 1

    # Input valid
    state.set_duplicate_count("15")
    assert state.duplicate_count_form == 15


def test_all_mock_assets_edit_save_without_changes_identical() -> None:
    """Semua aset mock dibuka di Edit, disimpan tanpa ubah, hasilnya harus identik."""
    original_snapshot = deepcopy(MOCK_ASSETS)
    try:
        assert len(MOCK_ASSETS) >= 82
        state = AssetState()
        state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]

        for idx, raw_before in enumerate(original_snapshot):
            asset_id = raw_before["id_aset"]
            state.open_edit_modal(asset_id)
            assert state.form_modal_open is True, f"{asset_id} gagal membuka modal edit"
            assert state.form_id_aset == asset_id

            # Tugas 3: Merk UPS & merk_ukuran RAM/SSD lama terisi dari nilai tabel
            if raw_before["kategori"] == "UPS":
                assert str(state.form_attributes.get("merk", "")).strip() != ""
                assert str(state.form_attributes.get("kapasitas_watt", "")).strip() != ""
            elif raw_before["kategori"] in ("RAM", "SSD", "HDD", "SSD & HDD"):
                assert str(state.form_attributes.get("merk_ukuran", "")).strip() != ""
                assert str(state.form_attributes.get("tipe_memori", "")).strip() != ""

            asyncio.run(state.save_asset_form())
            assert state.form_error == "", f"{asset_id} gagal simpan: {state.form_error}"
            assert not state.form_modal_open, f"Modal tidak tertutup untuk {asset_id}"

            raw_after = next(a for a in MOCK_ASSETS if a["id_aset"] == asset_id)
            assert raw_after == raw_before, f"Data berubah diam-diam pada {asset_id} (index {idx})"
            state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]
    finally:
        MOCK_ASSETS[:] = original_snapshot


def test_edit_note_does_not_overwrite_category_name_location_dates_or_ownership() -> None:
    """Edit catatan saja tidak boleh mengubah kategori, nama, status, lokasi, tanggal, pemilik."""
    original_snapshot = deepcopy(MOCK_ASSETS)
    try:
        state = AssetState()
        state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]

        # Uji Monitor (Samsung S24D330 24")
        mon_before = deepcopy(next(a for a in MOCK_ASSETS if a["id_aset"] == "MON-001"))
        state.open_edit_modal("MON-001")
        assert state.form_lokasi == "Head Office"
        assert state.form_tanggal_masuk == mon_before["tanggal_masuk_gudang"]
        assert state.form_tanggal_keluar == mon_before["tanggal_keluar_gudang"]
        assert state.form_kepemilikan == mon_before["kepemilikan"]

        state.set_form_catatan("Catatan diperbarui QA")
        asyncio.run(state.save_asset_form())
        assert state.form_error == ""

        mon_after = next(a for a in MOCK_ASSETS if a["id_aset"] == "MON-001")
        assert mon_after["nama_aset"] == mon_before["nama_aset"]
        assert mon_after["kategori"] == "Monitor"
        assert mon_after["lokasi"] == "Head Office"
        assert mon_after["status"] == mon_before["status"]
        assert mon_after["tanggal_masuk_gudang"] == mon_before["tanggal_masuk_gudang"]
        assert mon_after["tanggal_keluar_gudang"] == mon_before["tanggal_keluar_gudang"]
        assert mon_after["kepemilikan"] == mon_before["kepemilikan"]
        assert mon_after["catatan"] == "Catatan diperbarui QA"

        # Uji PC (kategori tetap "PC", bukan berubah menjadi "Komputer")
        state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]
        pc_before = deepcopy(next(a for a in MOCK_ASSETS if a["id_aset"] == "PC-001"))
        state.open_edit_modal("PC-001")
        state.set_form_catatan("Cek rutin PC-001")
        asyncio.run(state.save_asset_form())
        assert state.form_error == ""

        pc_after = next(a for a in MOCK_ASSETS if a["id_aset"] == "PC-001")
        assert pc_after["kategori"] == "PC"
        assert pc_after["lokasi"] == pc_before["lokasi"]
        assert pc_after["nama_aset"] == pc_before["nama_aset"]
        assert pc_after["catatan"] == "Cek rutin PC-001"
    finally:
        MOCK_ASSETS[:] = original_snapshot


def test_add_modal_uses_today_date_and_three_digit_prefixes() -> None:
    """Data baru memakai tanggal hari ini (bukan 2026-10-22) dan ID 3 digit sesuai Keputusan 1."""
    state = AssetState()
    state.open_add_modal()
    assert state.form_tanggal_masuk == date.today().isoformat()
    assert state.form_tanggal_masuk != "2026-10-22"
    assert state.form_id_aset.startswith("PC-")
    assert len(state.form_id_aset.split("-")[1]) == 3

    state.set_form_sub_kategori("Server")
    assert state.form_id_aset.startswith("SRV-")
    assert len(state.form_id_aset.split("-")[1]) == 3

    expected_prefixes = {
        "Laptop": "LTP",
        "Monitor": "MON",
        "Keyboard & Mouse": "KBM",
        "SSD & HDD": "SSD",
        "RAM": "RAM",
        "UPS": "UPS",
        "AC": "AC",
        "CCTV": "CCTV",
        "Kendaraan": "KND",
        "Furnitur": "FUR",
        "Jaringan": "NET",
        "Lainnya": "AST",
    }
    for kategori, prefix in expected_prefixes.items():
        state.set_form_kategori(kategori)
        got_prefix, got_num = state.form_id_aset.split("-")
        assert got_prefix == prefix, f"Kategori {kategori} mendapat prefix {got_prefix}"
        assert len(got_num) == 3, f"ID {state.form_id_aset} bukan 3 digit"


def test_create_ups_650w_readable_as_650() -> None:
    """UPS 650 W yang dibuat melalui form terbaca 650."""
    original_snapshot = deepcopy(MOCK_ASSETS)
    try:
        state = AssetState()
        state.open_add_modal()
        state.set_form_kategori("UPS")
        state.set_form_sub_kategori("Digunakan")
        state.set_form_attr("merk", "APC")
        state.set_form_attr("jenis_aki", "Satu Aki")
        state.set_form_attr("kapasitas_watt", "650")
        state.set_form_attr("id_pc_terhubung", "PC-001")
        state.set_form_lokasi("Blok 14")

        asyncio.run(state.save_asset_form())
        assert state.form_error == ""
        assert state.form_modal_open is False

        created_ups = next(
            a
            for a in MOCK_ASSETS
            if a["kategori"] == "UPS" and str(a["attributes"].get("kapasitas_watt")) == "650"
        )
        flat = flatten_asset_row(created_ups)
        assert int(str(flat["kapasitas_watt"])) == 650
    finally:
        MOCK_ASSETS[:] = original_snapshot


def test_asset_save_and_delete_error_handling_and_double_click_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Error simpan/hapus tampil di modal, modal tetap terbuka, dan klik ganda dicegah."""
    original_snapshot = deepcopy(MOCK_ASSETS)
    try:
        state = AssetState()
        state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]

        async def _fail_update(*_args, **_kwargs):
            raise Exception("Simulasi error backend 500")

        async def _fail_delete(*_args, **_kwargs):
            raise Exception("Aset masih terpasang komponen")

        monkeypatch.setattr(api_client, "update_asset", _fail_update)
        monkeypatch.setattr(api_client, "delete_asset", _fail_delete)

        # Error saat simpan: pesan tampil di modal & modal tidak tertutup
        state.open_edit_modal("PC-001")
        state.set_form_catatan("Uji error")
        asyncio.run(state.save_asset_form())
        assert "Simulasi error backend 500" in state.form_error
        assert state.form_modal_open is True
        assert state.is_saving is False

        # Klik ganda saat is_saving=True diabaikan
        calls = 0

        async def _count_update(*_args, **_kwargs):
            nonlocal calls
            calls += 1
            return {}

        monkeypatch.setattr(api_client, "update_asset", _count_update)
        state.is_saving = True
        asyncio.run(state.save_asset_form())
        assert calls == 0
        state.is_saving = False

        # Error saat hapus: pesan tampil di dialog & dialog tidak tertutup
        state.confirm_delete_asset("PC-001")
        assert state.delete_dialog_open
        asyncio.run(state.execute_delete_asset())
        assert "Aset masih terpasang komponen" in state.delete_error
        assert state.delete_dialog_open
        assert state.is_deleting is False
    finally:
        MOCK_ASSETS[:] = original_snapshot


def test_edit_linked_ip_preserves_asset_id_and_handles_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Edit entri IP yang tertaut tidak menghilangkan asset_id, dan error ditangani di modal."""
    original_ips = deepcopy(MOCK_IP_ENTRIES)
    try:
        ip_state = IPState()
        res = query_mock_ip_entries(grup="Semua", filters={}, page=1, page_size=50)
        ip_state.items = [IPState._enrich_row_for_view(r) for r in res["items"]]

        target_before = deepcopy(next(e for e in MOCK_IP_ENTRIES if e["id"] == "IP-0001"))
        assert target_before["asset_id"] != ""

        ip_state.open_edit_modal("IP-0001")
        assert ip_state.form_asset_id == target_before["asset_id"]
        ip_state.set_form_fungsi("Gateway Utama Updated")
        asyncio.run(ip_state.save_ip_form())

        assert ip_state.form_error == ""
        assert ip_state.form_modal_open is False
        target_after = next(e for e in MOCK_IP_ENTRIES if e["id"] == "IP-0001")
        assert target_after["asset_id"] == target_before["asset_id"]
        assert target_after["fungsi"] == "Gateway Utama Updated"

        # Uji error simpan IP: modal tetap terbuka dan menampilkan error
        async def _fail_ip_update(*_args, **_kwargs):
            raise Exception("Konflik IP di server")

        monkeypatch.setattr(api_client, "update_ip_entry", _fail_ip_update)
        ip_state.open_edit_modal("IP-0001")
        asyncio.run(ip_state.save_ip_form())
        assert "Konflik IP di server" in ip_state.form_error
        assert ip_state.form_modal_open
        assert ip_state.is_saving is False
    finally:
        MOCK_IP_ENTRIES[:] = original_ips
