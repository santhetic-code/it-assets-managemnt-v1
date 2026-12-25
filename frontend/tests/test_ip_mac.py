"""Unit test Tahap 2: MAC Address di menu IP & Server (VM) untuk mode mock dan utilitas frontend."""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from typing import Any

import pytest

from itam_pro.pages.infrastructure.ip_vm import IP_TABLE_COLUMNS
from itam_pro.services.api_client import APIClient, _read_xlsx_rows
from itam_pro.services.mock import ip_mock
from itam_pro.services.validators import (
    mac_matches_search,
    normalize_mac_address,
    validate_mac_address,
)
from itam_pro.states.ip_state import IPState


def test_mac_address_validator_formats_and_rejections() -> None:
    assert normalize_mac_address("") == ""
    assert normalize_mac_address("   ") == ""
    assert normalize_mac_address(None) == ""
    assert normalize_mac_address("aa:bb:cc:dd:ee:ff") == "AA:BB:CC:DD:EE:FF"
    assert normalize_mac_address("aa-bb-cc-dd-ee-ff") == "AA:BB:CC:DD:EE:FF"
    assert normalize_mac_address("aabb.ccdd.eeff") == "AA:BB:CC:DD:EE:FF"
    assert normalize_mac_address("aabbccddeeff") == "AA:BB:CC:DD:EE:FF"

    norm, err = validate_mac_address("12345")
    assert norm == ""
    assert err is not None and "MAC Address" in err

    with pytest.raises(ValueError):
        normalize_mac_address("GG:BB:CC:DD:EE:FF")
    with pytest.raises(ValueError):
        normalize_mac_address("AA:BB:CC-DD:EE:FF")


def test_mac_search_with_or_without_separators() -> None:
    mac = "AA:BB:CC:DD:EE:FF"
    assert mac_matches_search(mac, "aa:bb:cc:dd:ee:ff") is True
    assert mac_matches_search(mac, "AA-BB-CC-DD-EE-FF") is True
    assert mac_matches_search(mac, "aabb.ccdd.eeff") is True
    assert mac_matches_search(mac, "aabbccddeeff") is True
    assert mac_matches_search(mac, "ccddeeff") is True
    assert mac_matches_search(mac, "192.168.1.10") is False


def test_mock_crud_mac_duplicate_warning_search_and_clear() -> None:
    original_entries = deepcopy(ip_mock.MOCK_IP_ENTRIES)
    original_counter = ip_mock._IP_COUNTER
    try:
        # 1. Simpan tanpa MAC berhasil
        e1 = ip_mock.create_mock_ip_entry(
            {"ip_address": "192.168.1.141", "pengguna": "PC Tanpa MAC", "jenis": "Fisik"}
        )
        assert e1["mac_address"] == ""
        assert e1["mac_display"] == "—"
        assert e1["mac_warning"] == ""

        # 2. Simpan dengan format dash -> tersimpan uppercase titik dua
        e2 = ip_mock.create_mock_ip_entry(
            {
                "ip_address": "192.168.1.142",
                "pengguna": "PC MAC Pertama",
                "jenis": "Fisik",
                "mac_address": "aa-bb-cc-dd-ee-01",
            }
        )
        assert e2["mac_address"] == "AA:BB:CC:DD:EE:01"
        assert e2["mac_display"] == "AA:BB:CC:DD:EE:01"
        assert e2["mac_warning"] == ""

        # 3. MAC duplikat di entri lain -> beri peringatan, tetap tersimpan
        e3 = ip_mock.create_mock_ip_entry(
            {
                "ip_address": "192.168.1.143",
                "pengguna": "PC MAC Duplikat",
                "jenis": "Fisik",
                "mac_address": "aabbccddee01",
            }
        )
        assert e3["mac_address"] == "AA:BB:CC:DD:EE:01"
        assert "AA:BB:CC:DD:EE:01" in e3["mac_warning"]
        assert e3["duplicate_mac"] is True

        # 4. Pencarian cocok dengan atau tanpa pemisah
        res_no_sep = ip_mock.query_mock_ip_entries(
            "Semua", {"search": "aabbccddee01"}, page=1, page_size=50
        )
        found_ips = {it["ip_address"] for it in res_no_sep["items"]}
        assert {"192.168.1.142", "192.168.1.143"}.issubset(found_ips)

        # 5. Mengosongkan MAC saat edit menghapus MAC
        cleared = ip_mock.update_mock_ip_entry(e2["id"], {"mac_address": ""})
        assert cleared is not None
        assert cleared["mac_address"] == ""
        assert cleared["mac_display"] == "—"
    finally:
        ip_mock.MOCK_IP_ENTRIES[:] = original_entries
        ip_mock._IP_COUNTER = original_counter


def test_import_template_header_mapping_old_and_new_and_exports() -> None:
    client = APIClient()

    # 1. Template 10 kolom seragam
    tpl_bytes = asyncio.run(client.get_ip_import_template_bytes())
    tpl_rows = _read_xlsx_rows(tpl_bytes)
    assert tpl_rows[0][:10] == [
        "IP Address",
        "MAC Address",
        "Pengguna",
        "Jenis",
        "Host",
        "Kategori",
        "Fungsi",
        "OS",
        "Status",
        "Keterangan",
    ]

    # 2. Impor file baru urutan kolom diacak + 1 baris MAC invalid
    csv_new = (
        b"Status,MAC Address,Pengguna,IP Address,Jenis\n"
        b"Aktif,aa-bb-cc-dd-ee-ff,PC Baru,192.168.1.151,Fisik\n"
        b"Aktif,12345,PC Invalid MAC,192.168.1.152,Fisik\n"
    )
    prev_new = asyncio.run(client.preview_ip_import_bytes(csv_new, "baru.csv", ["SRV-0001"]))
    assert len(prev_new["valid_rows"]) == 1
    assert len(prev_new["errors"]) == 1
    assert prev_new["valid_rows"][0]["mac_address"] == "AA:BB:CC:DD:EE:FF"

    # 3. Impor file template lama 8 kolom (tanpa MAC)
    csv_old8 = (
        b"IP Address,Nama Server/VM,Jenis,Host Server,Status,Fungsi,OS,Keterangan\n"
        b"192.168.1.153,PC Lama 8,Fisik,,Aktif,Kasir,Windows 10,\n"
    )
    prev_old8 = asyncio.run(client.preview_ip_import_bytes(csv_old8, "old8.csv", ["SRV-0001"]))
    assert len(prev_old8["valid_rows"]) == 1
    assert len(prev_old8["errors"]) == 0
    assert prev_old8["valid_rows"][0]["mac_address"] == ""
    assert prev_old8["valid_rows"][0]["has_mac_column"] is False

    # 4. Impor file template lama 9 kolom (tanpa MAC)
    csv_old9 = (
        b"IP Address,Pengguna,Jenis,Host,Kategori,Fungsi,OS,Status,Keterangan\n"
        b"192.168.1.154,PC Lama 9,Fisik,,IP Operasional,Admin,Windows 11,Aktif,\n"
    )
    prev_old9 = asyncio.run(client.preview_ip_import_bytes(csv_old9, "old9.csv", ["SRV-0001"]))
    assert len(prev_old9["valid_rows"]) == 1
    assert len(prev_old9["errors"]) == 0
    assert prev_old9["valid_rows"][0]["mac_address"] == ""

    # 5. Ekspor Excel & PDF memuat kolom MAC Address
    sample_rows = [
        {
            "ip_address": "192.168.1.151",
            "mac_address": "AA:BB:CC:DD:EE:FF",
            "pengguna": "PC Baru",
            "jenis": "Fisik",
            "host_display": "—",
            "kategori": "IP Operasional",
            "fungsi": "Operasional",
            "os": "Windows 11",
            "status": "Aktif",
            "keterangan": "",
        },
        {
            "ip_address": "192.168.1.153",
            "mac_address": "",
            "pengguna": "PC Lama 8",
            "jenis": "Fisik",
            "host_display": "—",
            "kategori": "IP Operasional",
            "fungsi": "Kasir",
            "os": "Windows 10",
            "status": "Aktif",
            "keterangan": "",
        },
    ]
    xlsx_bytes = asyncio.run(client.generate_ip_excel_bytes(sample_rows))
    xlsx_rows = _read_xlsx_rows(xlsx_bytes)
    assert xlsx_rows[0][1] == "IP Address"
    assert xlsx_rows[0][2] == "MAC Address"
    assert xlsx_rows[1][2] == "AA:BB:CC:DD:EE:FF"
    assert xlsx_rows[2][2] == "—"

    pdf_bytes = asyncio.run(
        client.generate_ip_pdf_bytes(
            sample_rows,
            "24 Desember 2026",
            "Administrator IT",
            selected_columns=["ip_address", "mac_address", "pengguna"],
        )
    )
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"MAC Address" in pdf_bytes
    assert b"AA:BB:CC:DD:EE:FF" in pdf_bytes


def test_table_columns_order_and_duplicate_does_not_copy_mac() -> None:
    keys = [c["key"] for c in IP_TABLE_COLUMNS]
    assert keys[0] == "ip_address"
    assert keys[1] == "mac_display"

    enriched_empty = IPState._enrich_row_for_view(
        {"id": "IP-1", "ip_address": "192.168.1.10", "pengguna": "PC A", "mac_address": ""}
    )
    assert enriched_empty["mac_display"] == "—"

    dummy: Any = SimpleNamespace(_check_mac_duplicate_warning=lambda *args, **kwargs: "")
    sample_item = {
        "id": "IP-99",
        "ip_address": "192.168.1.99",
        "mac_address": "AA:BB:CC:DD:EE:FF",
        "pengguna": "PC Sumber",
        "jenis": "Fisik",
        "kategori": "IP Operasional",
        "status": "Aktif",
    }
    IPState._populate_form(dummy, sample_item, mode="edit")
    assert dummy.form_mac_address == "AA:BB:CC:DD:EE:FF"

    IPState._populate_form(dummy, sample_item, mode="add")
    assert dummy.form_mac_address == ""


def test_delete_ip_entry_handles_integer_backend_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aksi Hapus pada menu IP tetap membuka dialog & menghapus entri saat backend kirim id int."""
    import itam_pro.services.api_client as api_client_module

    state = IPState()
    raw_backend_row = {
        "id": 1,
        "ip_address": "192.168.1.111",
        "pengguna": "IT Support",
        "nama": "IT Support",
        "jenis": "Fisik",
        "kategori": "IP Operasional",
        "fungsi": "PC IT Support",
        "os": "Windows 10 Pro",
        "status": "Aktif",
    }
    enriched = IPState._enrich_row_for_view(raw_backend_row)
    assert enriched["id"] == "1"
    state.items = [enriched]

    monkeypatch.setattr(api_client_module, "USE_MOCK", False)

    # Uji pemanggilan dengan int (dari backend/JS lama) maupun str
    state.confirm_delete_entry(1)
    assert state.delete_dialog_open
    assert state.entry_to_delete == "1"
    assert "192.168.1.111" in state.entry_to_delete_label

    deleted_ids: list[str] = []

    async def _fake_delete(entry_id: str, token: str | None = None) -> bool:
        deleted_ids.append(entry_id)
        return True

    async def _fake_get_entries(*_args, **_kwargs) -> dict[str, object]:
        return {"items": [], "total": 0, "kpi": {}}

    monkeypatch.setattr(api_client_module.api_client, "delete_ip_entry", _fake_delete)
    monkeypatch.setattr(api_client_module.api_client, "get_ip_entries", _fake_get_entries)

    asyncio.run(state.execute_delete_entry())
    assert deleted_ids == ["1"]
    assert not state.delete_dialog_open
    assert state.items == []
