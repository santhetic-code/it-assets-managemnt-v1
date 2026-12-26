import asyncio
from copy import deepcopy
from datetime import date

import pytest

import itam_pro.config as frontend_config
import itam_pro.services.api_client as api_client_module
import itam_pro.states.asset_state as asset_state_module
from itam_pro.services.api_client import api_client
from itam_pro.services.mock.ip_mock import MOCK_IP_ENTRIES, query_mock_ip_entries
from itam_pro.services.mock.seed import (
    MOCK_ASSETS,
    MOCK_CUSTOM_TABLES,
    create_mock_custom_table,
    flatten_asset_row,
)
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


def test_tahap3_all_13_menus_add_edit_delete_and_cctv_furnitur_preserved() -> None:
    """Tahap 3: Tambah, edit, hapus semua 13 menu di mode mock; CCTV & Furnitur tidak dikonversi."""
    original_snapshot = deepcopy(MOCK_ASSETS)
    original_tables = deepcopy(MOCK_CUSTOM_TABLES)
    try:
        MOCK_CUSTOM_TABLES.clear()
        create_mock_custom_table(
            "Obeng",
            [
                {"label": "Nama", "type": "Teks"},
                {"label": "Harga", "type": "Rupiah"},
                {"label": "Lokasi", "type": "Teks"},
            ],
        )
        state = AssetState()

        def _create_and_verify(setup_fn, slug: str, expected_prefix: str) -> str:
            state.current_slug = slug
            state.open_add_modal()
            assert state.form_lokasi == ""
            setup_fn(state)
            asyncio.run(state.save_asset_form())
            assert state.form_error == "", f"Gagal tambah {slug}: {state.form_error}"
            assert state.form_modal_open is False
            new_item = MOCK_ASSETS[0]
            assert new_item["id_aset"].startswith(f"{expected_prefix}-")
            return str(new_item["id_aset"])

        def _setup_komputer(s: AssetState) -> None:
            s.set_form_sub_kategori("Operasional")
            s.set_form_nama_aset("PC QA Tahap 3")
            s.set_form_digunakan_oleh("Budi")
            s.set_form_attr("os", "Windows 11 Pro")
            s.set_form_attr("ram", "16GB DDR4")
            s.set_form_attr("cpu", "Intel Core i5-12400")
            s.set_form_attr("mainboard", "ASUS H610M")
            s.set_form_attr("hdd_ssd", "NVMe 512GB")
            s.set_form_lokasi("Blok 14")

        def _setup_laptop(s: AssetState) -> None:
            s.set_form_digunakan_oleh("Sari")
            s.set_form_attr("os", "Windows 11 Pro")
            s.set_form_attr("merk", "ThinkPad")
            s.set_form_lokasi("Blok 13")

        def _setup_monitor(s: AssetState) -> None:
            s.set_form_sub_kategori("Digunakan")
            s.set_form_digunakan_oleh("Budi")
            s.set_form_attr("merk", "Samsung")
            s.set_form_attr("ukuran_layar", "21,5")
            s.toggle_form_multiselect("konektivitas", "HDMI")
            s.set_form_lokasi("Blok 14")

        def _setup_kbm(s: AssetState) -> None:
            s.set_form_sub_kategori("Digunakan")
            s.set_form_digunakan_oleh("Budi")
            s.set_form_attr("merk", "Logitech MK120")
            s.set_form_lokasi("Blok 12")

        def _setup_ssd(s: AssetState) -> None:
            s.set_form_sub_kategori("Digunakan")
            s.set_form_digunakan_oleh("PC-001")
            s.set_form_attr("merk_ukuran", "Samsung PM893 480GB")
            s.set_form_attr("tipe_memori", "SATA")
            s.set_form_sn_pid("SN-SSD-T3-01")
            s.set_form_lokasi("Blok 14")

        def _setup_ram(s: AssetState) -> None:
            s.set_form_sub_kategori("Digunakan")
            s.set_form_digunakan_oleh("SRV-001")
            s.set_form_attr("merk_ukuran", "Corsair 8GB")
            s.set_form_attr("tipe_memori", "DDR4")
            s.set_form_lokasi("Blok 14")

        def _setup_ups(s: AssetState) -> None:
            s.set_form_sub_kategori("Digunakan")
            s.set_form_attr("merk", "APC")
            s.set_form_attr("jenis_aki", "Satu Aki")
            s.set_form_attr("kapasitas_watt", "650")
            s.add_ups_pc("PC-001")
            s.add_ups_pc("SRV-001")
            s.set_form_lokasi("Blok 14")

        def _setup_ac(s: AssetState) -> None:
            s.set_form_attr("merk", "Daikin 1 PK")
            s.set_form_attr("ruangan", "Ruang Programmer")
            s.set_form_lokasi("Blok 14")

        def _setup_cctv(s: AssetState) -> None:
            s.set_form_attr("merk", "Hikvision")
            s.set_form_attr("ruangan", "Lobby")
            s.set_form_status("Aktif")
            s.set_form_lokasi("Ruko Konter")

        def _setup_kendaraan(s: AssetState) -> None:
            s.set_form_attr("jenis_kendaraan", "Motor")
            s.set_form_attr("merk_tipe", "Honda Vario 160")
            s.set_form_attr("plat_nomor", "R 1234 AB")
            s.set_form_attr("pajak_tahunan", "2027-05-10")
            s.set_form_attr("pajak_5tahunan", "2030-05-10")
            s.set_form_lokasi("Blok 12")

        def _setup_furnitur(s: AssetState) -> None:
            s.set_form_sub_kategori("Digunakan")
            s.set_form_attr("jenis_furnitur", "Meja")
            s.set_form_digunakan_oleh("Admin")
            s.set_form_kondisi("Rusak Ringan")
            s.set_form_lokasi("Blok 13")

        def _setup_jaringan(s: AssetState) -> None:
            s.set_form_attr("jenis_perangkat", "Router")
            s.set_form_attr("merk_tipe", "MikroTik RB4011")
            s.set_form_attr("ip_ssid", "192.168.1.1")
            s.set_form_attr("ruangan", "Rak Server Utama")
            s.set_form_lokasi("Blok 14")

        def _setup_lainnya(s: AssetState) -> None:
            s.select_form_custom_table_by_name("Obeng")
            s.set_form_custom_value("nama", "Obeng Set Tekiro")
            s.set_form_custom_value("harga", "Rp 75.000")
            s.set_form_custom_value("lokasi", "Blok 12")

        cases = [
            (_setup_komputer, "komputer", "PC"),
            (_setup_laptop, "laptop", "LTP"),
            (_setup_monitor, "monitor", "MON"),
            (_setup_kbm, "keyboard-mouse", "KBM"),
            (_setup_ssd, "ssd-hdd", "SSD"),
            (_setup_ram, "ram", "RAM"),
            (_setup_ups, "ups", "UPS"),
            (_setup_ac, "ac", "AC"),
            (_setup_cctv, "cctv", "CCTV"),
            (_setup_kendaraan, "kendaraan", "KND"),
            (_setup_furnitur, "furnitur", "FUR"),
            (_setup_jaringan, "jaringan", "NET"),
            (_setup_lainnya, "lainnya", "AST"),
        ]

        created_ids: list[tuple[str, str]] = []
        for fn, slug, prefix in cases:
            created_ids.append((slug, _create_and_verify(fn, slug, prefix)))

        # Verifikasi Keputusan 8: CCTV Aktif tetap Aktif & Furnitur Rusak Ringan tetap Rusak Ringan
        cctv_id = next(cid for sl, cid in created_ids if sl == "cctv")
        cctv_rec = next(a for a in MOCK_ASSETS if a["id_aset"] == cctv_id)
        assert cctv_rec["status"] == "Aktif"

        fur_id = next(cid for sl, cid in created_ids if sl == "furnitur")
        fur_rec = next(a for a in MOCK_ASSETS if a["id_aset"] == fur_id)
        assert fur_rec["kondisi"] == "Rusak Ringan"

        # Verifikasi Keputusan 5: UPS menyimpan lebih dari satu ID PC
        ups_id = next(cid for sl, cid in created_ids if sl == "ups")
        ups_rec = next(a for a in MOCK_ASSETS if a["id_aset"] == ups_id)
        assert ups_rec["attributes"]["id_pc_terhubung"] == "PC-001, SRV-001"

        # Edit & Hapus semua 13 menu
        for slug, cid in created_ids:
            state.current_slug = slug
            state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]
            state.open_edit_modal(cid)
            state.set_form_catatan(f"Edit {slug}")
            asyncio.run(state.save_asset_form())
            assert state.form_error == "", f"Gagal edit {slug}: {state.form_error}"
            updated = next(a for a in MOCK_ASSETS if a["id_aset"] == cid)
            assert updated["catatan"] == f"Edit {slug}"

            state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]
            state.confirm_delete_asset(cid)
            asyncio.run(state.execute_delete_asset())
            assert all(a["id_aset"] != cid for a in MOCK_ASSETS)
    finally:
        MOCK_ASSETS[:] = original_snapshot
        MOCK_CUSTOM_TABLES[:] = original_tables


def test_tahap3_keputusan_2_3_4_5_7_and_filters() -> None:
    """Verifikasi Keputusan 2, 3, 4, 5, 7 serta filter lokasi/status dan tab Tidak Digunakan."""
    from itam_pro.services.category_config import build_table_columns_for_slug
    from itam_pro.services.mock.seed import query_mock_assets

    original_snapshot = deepcopy(MOCK_ASSETS)
    try:
        # Keputusan 4: Tabel SSD/HDD punya kolom tipe_memori & sn_pid di kedua tab
        ssd_used_keys = [c["key"] for c in build_table_columns_for_slug("ssd-hdd", "Digunakan")]
        ssd_bkp_keys = [
            c["key"] for c in build_table_columns_for_slug("ssd-hdd", "Tidak Digunakan")
        ]
        assert "tipe_memori" in ssd_used_keys and "sn_pid" in ssd_used_keys
        assert "tipe_memori" in ssd_bkp_keys and "sn_pid" in ssd_bkp_keys

        # Keputusan 2 & 3: Komputer Server tidak pakai User/Pengguna & wajib Lokasi
        state = AssetState()
        state.current_slug = "komputer"
        state.open_add_modal()
        assert state.form_lokasi == ""
        state.set_form_sub_kategori("Server")
        state.set_form_nama_aset("SERVER BARU")
        state.set_form_attr("os", "Ubuntu 24.04")
        state.set_form_attr("ram", "32GB DDR4")
        state.set_form_attr("cpu", "Intel Xeon")
        state.set_form_attr("mainboard", "Supermicro")
        state.set_form_attr("hdd_ssd", "2x SSD")
        # Tanpa lokasi harus ditolak untuk data baru (Keputusan 2 & 7)
        asyncio.run(state.save_asset_form())
        assert "Lokasi" in state.form_error
        assert state.form_modal_open

        state.set_form_lokasi("Blok 14")
        asyncio.run(state.save_asset_form())
        assert state.form_error == ""
        srv_created = MOCK_ASSETS[0]
        assert srv_created["id_aset"].startswith("SRV-")
        assert srv_created["digunakan_oleh"] == ""
        assert srv_created["lokasi"] == "Blok 14"

        # Keputusan 5: Dropdown komputer memuat PC dan SRV, UPS multi-PC bisa tambah & hapus
        assert any(x.startswith("PC-") for x in state.form_computer_select_options)
        assert any(x.startswith("SRV-") for x in state.form_computer_select_options)
        state.current_slug = "ups"
        state.open_add_modal()
        state.add_ups_pc("PC-001")
        state.add_ups_pc("SRV-001")
        assert state.form_ups_selected_pcs == ["PC-001", "SRV-001"]
        state.remove_ups_pc("PC-001")
        assert state.form_ups_selected_pcs == ["SRV-001"]

        # Keputusan 7: Data lama kosong field wajib boleh disimpan dengan peringatan
        state.current_slug = "komputer"
        state.items = [flatten_asset_row(a) for a in MOCK_ASSETS]
        state.open_edit_modal("SRV-001")
        assert state.form_warning != ""
        asyncio.run(state.save_asset_form())
        assert state.form_error == ""
        assert not state.form_modal_open

        # Tugas 3: Filter lokasi Blok 14 cocok dengan Head Office (Blok 14)
        # dan tab Tidak Digunakan cocok dengan Cadangan
        res_b14 = query_mock_assets({"lokasi": "Blok 14"}, page=1, page_size=100)
        assert any(it["id_aset"] == "SRV-001" for it in res_b14["items"])
        assert all(it["id_aset"] != "PC-001" for it in res_b14["items"])

        res_mon_bkp = query_mock_assets(
            {"category": "monitor", "tab": "Tidak Digunakan"},
            page=1,
            page_size=20,
        )
        assert res_mon_bkp["tab_counts"]["Tidak Digunakan"] >= 1
        assert any(it["id_aset"] == "MON-004" for it in res_mon_bkp["items"])

        state.current_slug = "cctv"
        assert state.filter_status_options == ["Aktif", "Perbaikan", "Rusak"]
        state.current_slug = "monitor"
        assert state.filter_status_options == ["Digunakan", "Tidak Digunakan"]
    finally:
        MOCK_ASSETS[:] = original_snapshot


def test_tahap4_mock_kpi_and_csv_more_than_10_items_per_category() -> None:
    """Tahap 4 (Mock): >10 data per kategori -> KPI independen halaman/filter & CSV penuh."""
    import csv
    import io
    from datetime import timedelta

    from itam_pro.services.mock.seed import (
        _PREFIX_COUNTERS,
        create_mock_assets,
        export_mock_assets_csv,
        query_mock_assets,
    )

    original_snapshot = deepcopy(MOCK_ASSETS)
    original_tables = deepcopy(MOCK_CUSTOM_TABLES)
    original_counters = deepcopy(_PREFIX_COUNTERS)
    today = date.today()

    def _parse_csv(raw_bytes: bytes) -> tuple[list[str], list[list[str]]]:
        rows = list(csv.reader(io.StringIO(raw_bytes.decode("utf-8-sig"))))
        return rows[0], rows[1:]

    try:
        MOCK_ASSETS.clear()
        MOCK_CUSTOM_TABLES.clear()

        # 1. Laptop (12 unit)
        for i in range(1, 13):
            create_mock_assets(
                {
                    "nama_aset": f"Laptop {i}",
                    "kategori": "Laptop",
                    "lokasi": ["Blok 12", "Blok 13", "Blok 14"][(i - 1) % 3],
                    "status": "Digunakan",
                    "digunakan_oleh": f"Staf {i}",
                    "attributes": {"os": "Windows 11 Pro", "merk": "Lenovo"},
                }
            )

        # 2. Monitor (12 unit: 8 Digunakan, 4 Tidak Digunakan; HDMI=11 dominan, VGA=6)
        for i in range(1, 13):
            used = i <= 8
            create_mock_assets(
                {
                    "nama_aset": f'Monitor {i} 24"',
                    "kategori": "Monitor",
                    "lokasi": "Blok 14",
                    "status": "Digunakan" if used else "Tidak Digunakan",
                    "digunakan_oleh": f"PC-{i:03d}" if used else "",
                    "attributes": {
                        "merk": "Samsung",
                        "ukuran_layar": "24",
                        "konektivitas": (
                            ["HDMI", "VGA"]
                            if i <= 5
                            else (["HDMI"] if i <= 11 else ["VGA"])
                        ),
                    },
                }
            )

        # 3. AC (12 unit: 2 overdue < today, 3 soon 0..14 hari, 7 aman > 14 hari)
        for idx, offset in enumerate([-4, -1, 0, 7, 14, 15, 25, 30, 45, 60, 75, 90], start=1):
            create_mock_assets(
                {
                    "nama_aset": f"AC {idx}",
                    "kategori": "AC",
                    "lokasi": "Blok 14",
                    "status": "Digunakan",
                    "attributes": {
                        "merk": "Daikin",
                        "ruangan": f"Ruang {idx}",
                        "terakhir_cleaning": (today - timedelta(days=90)).isoformat(),
                        "cleaning_berikutnya": (today + timedelta(days=offset)).isoformat(),
                    },
                }
            )

        # 4. CCTV (12 unit: 7 Aktif, 3 Perbaikan, 2 Rusak)
        for idx, st in enumerate(["Aktif"] * 7 + ["Perbaikan"] * 3 + ["Rusak"] * 2, start=1):
            create_mock_assets(
                {
                    "nama_aset": f"CCTV {idx}",
                    "kategori": "CCTV",
                    "lokasi": "Ruko Konter",
                    "status": st,
                    "attributes": {"merk": "Hikvision", "ruangan": f"Titik {idx}"},
                }
            )

        # 5. Kendaraan (12 unit: pajak terdekat 20 hari lagi di item ke-12)
        for i in range(1, 13):
            p1 = (today + timedelta(days=100 + i)).isoformat()
            p5 = (
                (today + timedelta(days=20)).isoformat()
                if i == 12
                else (today + timedelta(days=400)).isoformat()
            )
            create_mock_assets(
                {
                    "nama_aset": f"Motor {i}",
                    "kategori": "Kendaraan",
                    "lokasi": "Blok 12",
                    "status": "Digunakan",
                    "attributes": {
                        "jenis_kendaraan": "Motor",
                        "merk_tipe": f"Honda Vario {i}",
                        "plat_nomor": f"R {2000 + i} XY",
                        "pajak_tahunan": p1,
                        "pajak_5tahunan": p5,
                        "terakhir_service": (today - timedelta(days=10 + i)).isoformat(),
                        "service_berikutnya": (today + timedelta(days=30 + i)).isoformat(),
                    },
                }
            )

        # 6. Furnitur (12 unit: 6 Baik, 4 Rusak Ringan, 2 Rusak Berat)
        fur_conds = ["Baik"] * 6 + ["Rusak Ringan"] * 4 + ["Rusak Berat"] * 2
        for idx, kd in enumerate(fur_conds, start=1):
            create_mock_assets(
                {
                    "nama_aset": f"Meja {idx}",
                    "kategori": "Furnitur",
                    "lokasi": "Blok 13",
                    "status": "Digunakan" if idx <= 10 else "Tidak Digunakan",
                    "kondisi": kd,
                    "attributes": {"jenis_furnitur": "Meja"},
                }
            )

        # 7. Jaringan (12 unit: 9 ber-IP, 3 tiap lokasi Blok 12/13/14/Ruko, 5 di Rak Server)
        for i in range(1, 13):
            lok = ["Blok 12", "Blok 13", "Blok 14", "Ruko Konter"][(i - 1) % 4]
            create_mock_assets(
                {
                    "nama_aset": f"AP {i}",
                    "kategori": "Jaringan",
                    "lokasi": lok,
                    "status": "Digunakan",
                    "attributes": {
                        "jenis_perangkat": "Switch",
                        "merk_tipe": f"MikroTik {i}",
                        "ip_ssid": f"192.168.1.{150 + i}" if i <= 9 else "",
                        "ruangan": "Rak Server Utama" if i <= 5 else f"Ruang {i}",
                    },
                }
            )

        # 8. Lainnya (12 unit across 3 tabel kustom: Obeng, Tangga, Bor -> terbaru Bor)
        table_ids: dict[str, int] = {}
        for tbl_name in ("Obeng", "Tangga", "Bor"):
            created_tbl = create_mock_custom_table(
                tbl_name,
                [
                    {"label": "Nama", "type": "Teks"},
                    {"label": "Harga", "type": "Rupiah"},
                    {"label": "Lokasi", "type": "Teks"},
                    {"label": "Keterangan", "type": "Teks"},
                ],
            )
            table_ids[tbl_name] = int(created_tbl["id"])

        for idx, ck in enumerate(["Obeng"] * 5 + ["Tangga"] * 4 + ["Bor"] * 3, start=1):
            create_mock_assets(
                {
                    "kategori": "Lainnya",
                    "status": "Digunakan",
                    "custom_table_id": table_ids[ck],
                    "custom_values": {
                        "nama": f"Alat {idx}",
                        "harga": idx * 5000,
                        "lokasi": "Blok 12" if idx <= 11 else "",
                        "keterangan": f"Ket {idx}" if idx <= 9 else "",
                    },
                }
            )

        # Verifikasi KPI pada halaman 1 (10 baris) & saat filter/search aktif
        state = AssetState()
        state.current_slug = "laptop"
        state.search_query = "TidakCocok"
        asyncio.run(state.fetch_assets())
        assert state.total == 0
        assert state.category_kpi_data["hero_val"] == "12"
        assert state.category_kpi_data["c2_val"] == "Blok 12, Blok 13 & Blok 14"

        mon_res = query_mock_assets(
            {"category": "monitor", "tab": "Digunakan"},
            page=1,
            page_size=10,
        )
        assert mon_res["category_kpi"]["hero_val"] == "12"
        assert mon_res["category_kpi"]["c3_val"] == "11"
        assert "HDMI" in mon_res["category_kpi"]["c3_sub"]

        ac_kpi = query_mock_assets({"category": "ac"}, page=1, page_size=10)["category_kpi"]
        assert ac_kpi["c1_val"] == "3"
        assert ac_kpi["c2_val"] == "2"
        assert ac_kpi["c2_val_tone"] == "danger"

        cctv_kpi = query_mock_assets({"category": "cctv"}, page=1, page_size=10)["category_kpi"]
        assert (cctv_kpi["c1_val"], cctv_kpi["c2_val"], cctv_kpi["c3_val"]) == ("7", "3", "2")
        assert cctv_kpi["c3_val_tone"] == "danger"

        knd_kpi = query_mock_assets({"category": "kendaraan"}, page=1, page_size=10)["category_kpi"]
        assert knd_kpi["count"] == 3
        assert knd_kpi["c1_val"] == "20 Hari Lagi"
        assert knd_kpi["c1_val_tone"] == "danger"
        assert "R 2012 XY" in knd_kpi["c1_sub"]
        assert knd_kpi["c3_label"] == "TERAKHIR SERVICE"
        assert knd_kpi["c3_val"] != "—"

        fur_kpi = query_mock_assets({"category": "furnitur"}, page=1, page_size=10)["category_kpi"]
        assert fur_kpi["c1_val"] == "6"
        assert "50%" in fur_kpi["c1_sub"]
        assert fur_kpi["c2_val"] == "6"

        net_kpi = query_mock_assets({"category": "jaringan"}, page=1, page_size=10)["category_kpi"]
        assert net_kpi["count"] == 3
        assert net_kpi["c1_val"] == "9"
        assert net_kpi["c2_val"] == "9 Gedung · 3 Ruko"
        assert net_kpi["c3_label"] == "TITIK PENEMPATAN UTAMA"
        assert net_kpi["c3_val"] == "5"

        oth_kpi = query_mock_assets({"category": "lainnya"}, page=1, page_size=10)["category_kpi"]
        assert oth_kpi["hero_val"] == "3"
        assert oth_kpi["c1_val"] == "12"
        assert oth_kpi["c2_label"] == "KATEGORI TERBARU"
        assert oth_kpi["c2_val"] == "Bor"
        assert oth_kpi["c3_label"] == "KELENGKAPAN DATA"
        assert oth_kpi["c3_val"] == "11"

        # Verifikasi Export CSV berisi seluruh baris (>10) dengan kolom khusus kategori
        csv_expectations = [
            ("laptop", "ID ASET LAPTOP", 12),
            ("monitor", "KONEKTIVITAS", 12),
            ("ac", "CLEANING BERIKUTNYA", 12),
            ("cctv", "MERK CCTV", 12),
            ("kendaraan", "TERAKHIR SERVICE", 12),
            ("furnitur", "JENIS FURNITUR", 12),
            ("jaringan", "RUANGAN / TITIK PENEMPATAN", 12),
            ("lainnya", "TABEL / KATEGORI KUSTOM", 12),
        ]
        for slug, expected_col, expected_rows in csv_expectations:
            raw_csv, fname = export_mock_assets_csv({"category": slug})
            assert slug.replace("-", "_") in fname
            hdr, data_rows = _parse_csv(raw_csv)
            assert expected_col in hdr, f"Kolom {expected_col} tidak ada di CSV {slug}: {hdr}"
            assert len(data_rows) == expected_rows, f"Baris CSV {slug} = {len(data_rows)}"
    finally:
        MOCK_ASSETS[:] = original_snapshot
        MOCK_CUSTOM_TABLES[:] = original_tables
        _PREFIX_COUNTERS.clear()
        _PREFIX_COUNTERS.update(original_counters)


def test_tahap5_mock_custom_tables_lifecycle_and_state() -> None:
    """Tahap 5 (Mock): Buat tabel Alat Kerja, isi 3 barang, tambah kolom, blok hapus, KPI."""
    import csv
    import io

    from itam_pro.services.mock.seed import _PREFIX_COUNTERS, export_mock_assets_csv

    original_snapshot = deepcopy(MOCK_ASSETS)
    original_tables = deepcopy(MOCK_CUSTOM_TABLES)
    original_counters = deepcopy(_PREFIX_COUNTERS)

    try:
        MOCK_ASSETS.clear()
        MOCK_CUSTOM_TABLES.clear()

        state = AssetState()
        state.current_slug = "lainnya"
        asyncio.run(state.fetch_assets())
        has_tables = state.has_custom_tables
        assert has_tables is False

        # 1. Buat tabel "Alat Kerja" (Nama: Teks, Harga: Rupiah, Lokasi: Teks, Keterangan: Teks)
        state.open_create_custom_table_modal()
        state.set_custom_table_name_input("Alat Kerja")
        state.custom_table_cols_draft = [
            {"label": "Nama", "type": "Teks"},
            {"label": "Harga", "type": "Rupiah"},
            {"label": "Lokasi", "type": "Teks"},
            {"label": "Keterangan", "type": "Teks"},
        ]
        asyncio.run(state.submit_create_custom_table())
        assert state.custom_table_error == ""
        assert state.custom_table_modal_open is False
        has_tables = state.has_custom_tables
        assert has_tables is True
        assert [t["label"] for t in state.custom_table_tabs] == ["Alat Kerja"]
        assert [c["label"] for c in state.active_custom_table_columns] == [
            "Nama",
            "Harga",
            "Lokasi",
            "Keterangan",
        ]

        # 2. Isi 3 barang melalui form dinamis yang mengikuti kolom tabel
        sample_items = [
            {
                "nama": "Obeng Set Tekiro",
                "harga": "Rp 75.000",
                "lokasi": "Blok 14",
                "keterangan": "Laci IT",
            },
            {
                "nama": "Tang Krimping RJ45",
                "harga": "125000",
                "lokasi": "Blok 12",
                "keterangan": "",
            },
            {
                "nama": "LAN Tester",
                "harga": "60000",
                "lokasi": "",
                "keterangan": "",
            },
        ]
        for row_vals in sample_items:
            state.open_add_modal()
            assert [c["key"] for c in state.form_custom_column_inputs] == [
                "nama",
                "harga",
                "lokasi",
                "keterangan",
            ]
            for k, v in row_vals.items():
                state.set_form_custom_value(k, v)
            asyncio.run(state.save_asset_form())
            assert state.form_error == ""
            assert state.form_modal_open is False

        assert state.total == 3
        assert state.active_custom_table_item_count == 3
        assert len(state.active_custom_table_rows) == 3
        assert any(
            r["cells"] == ["Obeng Set Tekiro", "Rp 75.000", "Blok 14", "Laci IT"]
            for r in state.active_custom_table_rows
        )

        # 3. Tambah kolom "Tanggal Beli" (Tanggal): data lama utuh, kolom baru kosong ("—")
        state.open_add_column_modal()
        state.set_add_column_label_input("Tanggal Beli")
        state.set_add_column_type_input("Tanggal")
        asyncio.run(state.submit_add_column())
        assert state.add_column_error == ""
        assert state.add_column_modal_open is False
        assert [c["label"] for c in state.active_custom_table_columns] == [
            "Nama",
            "Harga",
            "Lokasi",
            "Keterangan",
            "Tanggal Beli",
        ]
        assert any(
            r["cells"] == ["Obeng Set Tekiro", "Rp 75.000", "Blok 14", "Laci IT", "—"]
            for r in state.active_custom_table_rows
        )

        # Edit 1 barang untuk mengisi Tanggal Beli tanpa merusak nilai lama
        obeng_id = next(
            r["id_aset"]
            for r in state.active_custom_table_rows
            if r["cells"][0] == "Obeng Set Tekiro"
        )
        state.open_edit_modal(obeng_id)
        state.set_form_custom_value("tanggal_beli", "2026-12-20")
        asyncio.run(state.save_asset_form())
        assert state.form_error == ""
        assert any(
            r["cells"] == ["Obeng Set Tekiro", "Rp 75.000", "Blok 14", "Laci IT", "20 Des 2026"]
            for r in state.active_custom_table_rows
        )

        # 4. Tabel berisi data tidak bisa dihapus
        can_delete = state.active_custom_table_can_delete
        assert can_delete is False
        state.open_delete_custom_table_dialog()
        asyncio.run(state.execute_delete_custom_table())
        assert "tidak bisa dihapus" in state.delete_table_error.lower()
        assert len(state.custom_tables) == 1
        state.close_delete_custom_table_dialog()

        # 5. Tambah tabel baru (kosong) dan cek KPI Lainnya
        state.open_create_custom_table_modal()
        state.set_custom_table_name_input("Tangga")
        state.custom_table_cols_draft = [
            {"label": "Nama", "type": "Teks"},
            {"label": "Tinggi", "type": "Angka"},
        ]
        asyncio.run(state.submit_create_custom_table())
        assert state.custom_table_error == ""
        kpi = state.category_kpi_data
        assert kpi["hero_val"] == "2"
        assert kpi["c1_val"] == "3"
        assert kpi["c2_val"] == "Tangga"
        assert kpi["c3_val"] == "2"

        # 6. Hapus tabel kosong "Tangga" berhasil
        assert state.active_custom_table_name == "Tangga"
        can_delete = state.active_custom_table_can_delete
        assert can_delete is True
        state.open_delete_custom_table_dialog()
        asyncio.run(state.execute_delete_custom_table())
        assert state.delete_table_error == ""
        assert [t["label"] for t in state.custom_table_tabs] == ["Alat Kerja"]

        # 7. Export CSV tabel kustom aktif menampilkan seluruh kolom tabel tersebut
        raw_csv, _ = export_mock_assets_csv(
            {"category": "lainnya", "custom_table_id": state.active_custom_table_id}
        )
        csv_rows = list(csv.reader(io.StringIO(raw_csv.decode("utf-8-sig"))))
        assert csv_rows[0] == [
            "ID ASET",
            "NAMA",
            "HARGA",
            "LOKASI",
            "KETERANGAN",
            "TANGGAL BELI",
        ]
        assert len(csv_rows[1:]) == 3

        # 8. Hapus seluruh 3 item di "Alat Kerja", lalu hapus tabelnya
        for row_id in [r["id_aset"] for r in list(state.active_custom_table_rows)]:
            state.confirm_delete_asset(row_id)
            asyncio.run(state.execute_delete_asset())
        assert state.active_custom_table_item_count == 0
        can_delete = state.active_custom_table_can_delete
        assert can_delete is True
        state.open_delete_custom_table_dialog()
        asyncio.run(state.execute_delete_custom_table())
        has_tables = state.has_custom_tables
        assert has_tables is False
    finally:
        MOCK_ASSETS[:] = original_snapshot
        MOCK_CUSTOM_TABLES[:] = original_tables
        _PREFIX_COUNTERS.clear()
        _PREFIX_COUNTERS.update(original_counters)
