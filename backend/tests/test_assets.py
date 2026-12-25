from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import create_access_token, hash_password
from app.models.user import User, UserRole


def _auth_headers(session: Session, username: str, role: UserRole) -> dict[str, str]:
    user = User(
        username=username,
        full_name=f"Test {username}",
        password_hash=hash_password("password123"),
        role=role.value,
        is_active=True,
    )
    session.add(user)
    session.commit()
    token = create_access_token(user.username, user.role)
    return {"Authorization": f"Bearer {token}"}


def test_get_master_data(client: TestClient, session: Session) -> None:
    headers = _auth_headers(session, "viewer1", UserRole.VIEWER)
    res = client.get("/api/v1/master", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["locations"] == ["Blok 12", "Blok 13", "Blok 14", "Ruko Konter"]
    assert "PC" in data["categories"]
    assert "UPS" in data["categories"]
    assert "power_supply" not in data["category_fields"]["PC"]
    assert "casing" not in data["category_fields"]["PC"]


def test_auto_generate_asset_id_and_crud(client: TestClient, session: Session) -> None:
    admin_headers = _auth_headers(session, "admin1", UserRole.ADMINISTRATOR)

    # Buat PC pertama -> PC-001
    r1 = client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "nama_aset": "PC Kasir Utama",
            "kategori": "PC",
            "merek": "Rakitan",
            "serial_number": "SN-PC-1001",
            "lokasi": "Head Office (Office Blok 14)",
            "status": "Aktif",
            "processor": "Intel Core i5-12400",
            "ram": "16GB DDR4",
            "storage": "SSD NVMe 512GB",
            "watt": 250,
        },
    )
    assert r1.status_code == 201
    a1 = r1.json()
    assert a1["id_aset"] == "PC-001"
    assert a1["serial_number"] == "SN-PC-1001"
    assert "power_supply" not in a1
    assert "casing" not in a1

    # Buat PC kedua tanpa id_aset -> otomatis PC-002
    r2 = client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "nama_aset": "PC Admin Gudang",
            "kategori": "PC",
            "serial_number": "-",
            "lokasi": "Office 437 (Office Blok 12)",
            "status": "Cadangan",
            "tanggal_masuk": "2026-10-15",
        },
    )
    assert r2.status_code == 201
    assert r2.json()["id_aset"] == "PC-002"
    assert r2.json()["serial_number"] == "-"
    assert r2.json()["tanggal_masuk"] == "2026-10-15"

    # Buat UPS pertama -> otomatis UPS-001
    r3 = client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "nama_aset": "UPS Server Prolink",
            "kategori": "UPS",
            "merek": "Prolink",
            "model": "PRO1201SFCU",
            "serial_number": "-",
            "lokasi": "Head Office (Office Blok 14)",
            "kapasitas_va": 1200,
            "baterai": "YUASA 12V 7Ah",
            "jumlah_baterai": 2,
        },
    )
    assert r3.status_code == 201
    assert r3.json()["id_aset"] == "UPS-001"

    # Cek daftar berhalaman, tab_counts, dan summary
    list_res = client.get("/api/v1/assets", headers=admin_headers)
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["total"] == 3
    assert body["tab_counts"]["PC"] == 2
    assert body["tab_counts"]["UPS"] == 1
    assert body["summary"]["total"] == 3
    assert body["summary"]["aktif"] == 2
    assert body["summary"]["gudang"] == 1


def test_duplicate_serial_number_rejected_409(client: TestClient, session: Session) -> None:
    headers = _auth_headers(session, "member1", UserRole.MEMBER)

    res1 = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "Monitor Dell 24",
            "kategori": "Monitor",
            "serial_number": "DL-998877",
            "lokasi": "White House (Office Blok 13)",
        },
    )
    assert res1.status_code == 201

    # Duplikat SN dengan huruf kecil harus tetap ditolak 409
    res_dup = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "Monitor Kedua",
            "kategori": "Monitor",
            "serial_number": "dl-998877",
            "lokasi": "Mess (Mess Blok 12)",
        },
    )
    assert res_dup.status_code == 409
    assert "MON-001" in res_dup.json()["detail"]


def test_validation_rejects_invalid_category_and_location(
    client: TestClient,
    session: Session,
) -> None:
    headers = _auth_headers(session, "member2", UserRole.MEMBER)

    bad_cat = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "Aset Aneh",
            "kategori": "KategoriTidakValid",
            "lokasi": "Head Office (Office Blok 14)",
        },
    )
    assert bad_cat.status_code == 422

    bad_loc = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "PC Cabang Palsu",
            "kategori": "PC",
            "lokasi": "Cabang Bandung",
        },
    )
    assert bad_loc.status_code == 422


def test_rbac_permissions_on_assets(client: TestClient, session: Session) -> None:
    admin_h = _auth_headers(session, "adm", UserRole.ADMINISTRATOR)
    member_h = _auth_headers(session, "mem", UserRole.MEMBER)
    viewer_h = _auth_headers(session, "vw", UserRole.VIEWER)

    payload = {
        "nama_aset": "Server Otomax",
        "kategori": "Server",
        "lokasi": "Head Office (Office Blok 14)",
    }

    # Viewer tidak boleh POST (403)
    assert client.post("/api/v1/assets", headers=viewer_h, json=payload).status_code == 403

    # Member boleh POST (201) dan PUT (200), tapi tidak boleh DELETE (403)
    created = client.post("/api/v1/assets", headers=member_h, json=payload)
    assert created.status_code == 201
    code = created.json()["id_aset"]

    updated = client.put(
        f"/api/v1/assets/{code}",
        headers=member_h,
        json={"nama_aset": "Server Otomax Utama"},
    )
    assert updated.status_code == 200
    assert updated.json()["nama_aset"] == "Server Otomax Utama"

    assert client.delete(f"/api/v1/assets/{code}", headers=member_h).status_code == 403

    # Administrator boleh DELETE (200)
    assert client.delete(f"/api/v1/assets/{code}", headers=admin_h).status_code == 200
    assert client.get(f"/api/v1/assets/{code}", headers=viewer_h).status_code == 404


def test_put_and_patch_attributes_update_and_clear_columns(
    client: TestClient,
    session: Session,
) -> None:
    headers = _auth_headers(session, "editor_attr", UserRole.MEMBER)

    created = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "PC Operasional 1",
            "kategori": "Komputer",
            "lokasi": "Blok 14",
            "digunakan_oleh": "Budi",
            "attributes": {
                "jenis": "Operasional",
                "cpu": "Intel Core i5-12400",
                "mainboard": "ASUS Prime H610M",
                "ram": "16GB DDR4",
                "hdd_ssd": "NVMe 512GB",
                "vga": "GTX 1650",
                "os": "Windows 10 Pro",
                "merk": "Rakitan",
                "tipe_model": "Tower",
                "ukuran_layar": "24",
                "konektivitas": ["HDMI", "VGA"],
            },
        },
    )
    assert created.status_code == 201
    code = created.json()["id_aset"]
    assert code == "PC-001"

    put_res = client.put(
        f"/api/v1/assets/{code}",
        headers=headers,
        json={
            "attributes": {
                "cpu": "Intel Core i7-13700",
                "mainboard": "MSI PRO B760M",
                "ram": "32GB DDR5",
                "hdd_ssd": "NVMe 1TB",
                "vga": "RTX 3060",
                "os": "Windows 11 Pro",
                "merk": "Custom Pro",
                "tipe_model": "Workstation",
                "ukuran_layar": "27",
                "konektivitas": ["HDMI", "DVI"],
            }
        },
    )
    assert put_res.status_code == 200

    got = client.get(f"/api/v1/assets/{code}", headers=headers)
    assert got.status_code == 200
    data = got.json()
    assert data["ram"] == "32GB DDR5"
    assert data["os"] == "Windows 11 Pro"
    assert data["processor"] == "Intel Core i7-13700"
    assert data["motherboard"] == "MSI PRO B760M"
    assert data["storage"] == "NVMe 1TB"
    assert data["gpu"] == "RTX 3060"
    assert data["merek"] == "Custom Pro"
    assert data["model"] == "Workstation"
    assert data["ukuran_layar"] == "27"
    assert data["konektivitas"] == ["HDMI", "DVI"]
    assert data["attributes"]["ram"] == "32GB DDR5"
    assert data["attributes"]["os"] == "Windows 11 Pro"

    # PATCH mengosongkan kolom lewat attributes harus benar-benar mengosongkan nilai
    patch_res = client.patch(
        f"/api/v1/assets/{code}",
        headers=headers,
        json={
            "attributes": {
                "ram": "",
                "os": "",
                "vga": "",
                "konektivitas": [],
            }
        },
    )
    assert patch_res.status_code == 200
    got_cleared = client.get(f"/api/v1/assets/{code}", headers=headers).json()
    assert got_cleared["ram"] == "—"
    assert got_cleared["os"] == "—"
    assert got_cleared["gpu"] == ""
    assert got_cleared["konektivitas"] == []
    assert got_cleared["attributes"]["ram"] == ""
    assert got_cleared["attributes"]["os"] == ""


def test_post_and_put_ups_kapasitas_watt(client: TestClient, session: Session) -> None:
    headers = _auth_headers(session, "editor_ups", UserRole.MEMBER)

    created = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "UPS APC 650W",
            "kategori": "UPS",
            "lokasi": "Blok 14",
            "status": "Digunakan",
            "attributes": {
                "merk": "APC",
                "jenis_aki": "Satu Aki",
                "kapasitas_watt": "650",
                "id_pc_terhubung": "PC-001",
            },
        },
    )
    assert created.status_code == 201
    code = created.json()["id_aset"]
    assert created.json()["kapasitas_watt"] == 650

    got = client.get(f"/api/v1/assets/{code}", headers=headers)
    assert got.status_code == 200
    assert got.json()["kapasitas_watt"] == 650
    assert got.json()["attributes"]["kapasitas_watt"] == 650

    updated = client.put(
        f"/api/v1/assets/{code}",
        headers=headers,
        json={"attributes": {"kapasitas_watt": "900"}},
    )
    assert updated.status_code == 200
    assert client.get(f"/api/v1/assets/{code}", headers=headers).json()["kapasitas_watt"] == 900

    cleared = client.patch(
        f"/api/v1/assets/{code}",
        headers=headers,
        json={"attributes": {"kapasitas_watt": ""}},
    )
    assert cleared.status_code == 200
    assert client.get(f"/api/v1/assets/{code}", headers=headers).json()["kapasitas_watt"] == 0


def test_asset_id_prefixes_and_three_digits(client: TestClient, session: Session) -> None:
    headers = _auth_headers(session, "editor_prefix", UserRole.MEMBER)

    cases = [
        ("Komputer", {"jenis": "Operasional"}, "PC-001"),
        ("Komputer", {"jenis": "Backup"}, "PC-002"),
        ("Komputer", {"jenis": "Server"}, "SRV-001"),
        ("Laptop", {}, "LTP-001"),
        ("Monitor", {}, "MON-001"),
        ("Keyboard & Mouse", {}, "KBM-001"),
        ("SSD & HDD", {}, "SSD-001"),
        ("RAM", {}, "RAM-001"),
        ("UPS", {}, "UPS-001"),
        ("AC", {}, "AC-001"),
        ("CCTV", {}, "CCTV-001"),
        ("Kendaraan", {}, "KND-001"),
        ("Furnitur", {}, "FUR-001"),
        ("Jaringan", {}, "NET-001"),
        ("Lainnya", {}, "AST-001"),
    ]
    for kategori, attrs, expected_id in cases:
        res = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f"Uji {kategori} {expected_id}",
                "kategori": kategori,
                "lokasi": "Blok 14",
                "attributes": attrs,
            },
        )
        assert res.status_code == 201, f"Gagal membuat {kategori}: {res.text}"
        assert res.json()["id_aset"] == expected_id


def test_tahap3_crud_all_13_menus_and_preserve_cctv_furnitur(
    client: TestClient,
    session: Session,
) -> None:
    """Tahap 3: Tambah, edit, hapus 13 menu di mode API; CCTV & Furnitur tidak dikonversi."""
    headers = _auth_headers(session, "admin_t3", UserRole.ADMINISTRATOR)

    # 1-13 payload tambah untuk seluruh 13 menu aset
    payloads = [
        (
            "komputer",
            {
                "nama_aset": "PC HRD",
                "kategori": "Komputer",
                "lokasi": "Blok 14",
                "status": "Digunakan",
                "digunakan_oleh": "Andi",
                "attributes": {
                    "jenis": "Operasional",
                    "os": "Windows 11 Pro",
                    "ram": "16GB DDR4",
                    "cpu": "Intel Core i5-12400",
                    "mainboard": "ASUS Prime H610M",
                    "hdd_ssd": "NVMe 512GB",
                },
            },
        ),
        (
            "komputer",
            {
                "nama_aset": "SERVER OTOMAX TEST",
                "kategori": "Komputer",
                "lokasi": "Blok 14",
                "status": "Digunakan",
                "digunakan_oleh": "",
                "attributes": {
                    "jenis": "Server",
                    "os": "Windows Server 2022",
                    "ram": "64GB DDR4",
                    "cpu": "Intel Core i7-13700",
                    "mainboard": "ASUS WS X299",
                    "hdd_ssd": "2x SSD SATA",
                },
            },
        ),
        (
            "laptop",
            {
                "nama_aset": "Laptop ThinkPad",
                "kategori": "Laptop",
                "lokasi": "Blok 13",
                "status": "Digunakan",
                "digunakan_oleh": "Sari",
                "attributes": {"os": "Windows 11 Pro", "merk": "Lenovo ThinkPad"},
            },
        ),
        (
            "monitor",
            {
                "nama_aset": 'Monitor LG 24"',
                "kategori": "Monitor",
                "lokasi": "Blok 14",
                "status": "Tidak Digunakan",
                "attributes": {
                    "merk": "LG",
                    "ukuran_layar": "24",
                    "konektivitas": ["HDMI", "VGA"],
                },
            },
        ),
        (
            "keyboard-mouse",
            {
                "nama_aset": "KBM Logitech",
                "kategori": "Keyboard & Mouse",
                "lokasi": "Blok 12",
                "status": "Digunakan",
                "digunakan_oleh": "Budi",
                "attributes": {"merk": "Logitech MK120"},
            },
        ),
        (
            "ssd-hdd",
            {
                "nama_aset": "Samsung PM893 480GB",
                "kategori": "SSD & HDD",
                "lokasi": "Blok 14",
                "status": "Digunakan",
                "sn_pid": "SN-PM893-01",
                "digunakan_oleh": "PC-001",
                "attributes": {
                    "merk_ukuran": "Samsung PM893 480GB",
                    "tipe_memori": "SATA",
                },
            },
        ),
        (
            "ram",
            {
                "nama_aset": "Corsair 8GB",
                "kategori": "RAM",
                "lokasi": "Blok 14",
                "status": "Digunakan",
                "digunakan_oleh": "SRV-001",
                "attributes": {"merk_ukuran": "Corsair 8GB", "tipe_memori": "DDR4"},
            },
        ),
        (
            "ups",
            {
                "nama_aset": "UPS APC 650W",
                "kategori": "UPS",
                "lokasi": "Blok 14",
                "status": "Digunakan",
                "digunakan_oleh": "PC-001, SRV-001",
                "attributes": {
                    "merk": "APC",
                    "jenis_aki": "Satu Aki",
                    "kapasitas_watt": "650",
                    "id_pc_terhubung": "PC-001, SRV-001",
                },
            },
        ),
        (
            "ac",
            {
                "nama_aset": "AC Daikin - Ruang IT",
                "kategori": "AC",
                "lokasi": "Blok 14",
                "status": "Digunakan",
                "attributes": {"merk": "Daikin 1 PK", "ruangan": "Ruang IT"},
            },
        ),
        (
            "cctv",
            {
                "nama_aset": "CCTV Hikvision - Lobby",
                "kategori": "CCTV",
                "lokasi": "Ruko Konter",
                "status": "Aktif",
                "attributes": {"merk": "Hikvision", "ruangan": "Lobby"},
            },
        ),
        (
            "kendaraan",
            {
                "nama_aset": "Honda Vario 160 (R 1234 AB)",
                "kategori": "Kendaraan",
                "lokasi": "Blok 12",
                "status": "Digunakan",
                "attributes": {
                    "jenis_kendaraan": "Motor",
                    "merk_tipe": "Honda Vario 160",
                    "plat_nomor": "R 1234 AB",
                    "pajak_tahunan": "2027-05-10",
                    "pajak_5tahunan": "2030-05-10",
                },
            },
        ),
        (
            "furnitur",
            {
                "nama_aset": "Meja - Blok 13",
                "kategori": "Furnitur",
                "lokasi": "Blok 13",
                "status": "Digunakan",
                "kondisi": "Rusak Ringan",
                "digunakan_oleh": "Admin",
                "attributes": {"jenis_furnitur": "Meja"},
            },
        ),
        (
            "jaringan",
            {
                "nama_aset": "Router MikroTik RB4011",
                "kategori": "Jaringan",
                "lokasi": "Blok 14",
                "status": "Digunakan",
                "attributes": {
                    "jenis_perangkat": "Router",
                    "merk_tipe": "MikroTik RB4011",
                    "ip_ssid": "192.168.1.1",
                    "ruangan": "Rak Server Utama",
                },
            },
        ),
        (
            "lainnya",
            {
                "nama_aset": "Obeng Set Tekiro",
                "kategori": "Lainnya",
                "lokasi": "Blok 12",
                "status": "Digunakan",
                "attributes": {
                    "kategori_kustom": "Obeng",
                    "ringkasan_kolom_kustom": "Harga: Rp 75.000",
                },
            },
        ),
    ]

    created_ids: list[tuple[str, str]] = []
    for slug, body in payloads:
        res = client.post("/api/v1/assets", headers=headers, json=body)
        assert res.status_code == 201, f"Gagal POST {slug}: {res.text}"
        created_ids.append((slug, res.json()["id_aset"]))

    # Endpoint computer-options mengembalikan PC-001 dan SRV-001
    comp_opts = client.get("/api/v1/assets/computer-options", headers=headers)
    assert comp_opts.status_code == 200
    assert "PC-001" in comp_opts.json()["items"]
    assert "SRV-001" in comp_opts.json()["items"]

    # Keputusan 8: CCTV Aktif tetap Aktif, edit ke Perbaikan & Rusak tidak dikonversi
    cctv_id = next(cid for sl, cid in created_ids if sl == "cctv")
    assert client.get(f"/api/v1/assets/{cctv_id}", headers=headers).json()["status"] == "Aktif"
    put_cctv = client.put(
        f"/api/v1/assets/{cctv_id}",
        headers=headers,
        json={"status": "Perbaikan"},
    )
    assert put_cctv.status_code == 200
    assert put_cctv.json()["status"] == "Perbaikan"
    assert client.get(f"/api/v1/assets/{cctv_id}", headers=headers).json()["status"] == "Perbaikan"

    # Keputusan 8: Furnitur Rusak Ringan & Rusak Berat tidak dikonversi
    fur_id = next(cid for sl, cid in created_ids if sl == "furnitur")
    fur_resp = client.get(f"/api/v1/assets/{fur_id}", headers=headers)
    assert fur_resp.json()["kondisi"] == "Rusak Ringan"
    put_fur = client.put(
        f"/api/v1/assets/{fur_id}",
        headers=headers,
        json={"kondisi": "Rusak Berat"},
    )
    assert put_fur.status_code == 200
    assert put_fur.json()["kondisi"] == "Rusak Berat"

    # Keputusan 4 & 5: SSD tipe_memori + SN, UPS multi-PC
    ssd_id = next(cid for sl, cid in created_ids if sl == "ssd-hdd")
    ssd_data = client.get(f"/api/v1/assets/{ssd_id}", headers=headers).json()
    assert ssd_data["tipe_memori"] == "SATA"
    assert ssd_data["sn_pid"] == "SN-PM893-01"

    ups_id = next(cid for sl, cid in created_ids if sl == "ups")
    ups_data = client.get(f"/api/v1/assets/{ups_id}", headers=headers).json()
    assert ups_data["id_pc_terhubung"] == "PC-001, SRV-001"

    # Edit & Hapus semua 13 menu
    for slug, cid in created_ids:
        upd = client.put(
            f"/api/v1/assets/{cid}",
            headers=headers,
            json={"catatan": f"Edit {slug}"},
        )
        assert upd.status_code == 200, f"Gagal PUT {slug}: {upd.text}"
        assert upd.json()["catatan"] == f"Edit {slug}"

        deleted = client.delete(f"/api/v1/assets/{cid}", headers=headers)
        assert deleted.status_code == 200, f"Gagal DELETE {slug}: {deleted.text}"


def test_tahap3_location_alias_and_status_filters(
    client: TestClient,
    session: Session,
) -> None:
    """Keputusan 2 & Tugas 3: Normalisasi Blok 14, jaga Head Office/Gudang, & filter status."""
    headers = _auth_headers(session, "admin_loc", UserRole.ADMINISTRATOR)

    r_b14 = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "PC Legacy Blok 14",
            "kategori": "Komputer",
            "lokasi": "Head Office (Office Blok 14)",
            "status": "Digunakan",
        },
    )
    assert r_b14.status_code == 201
    assert r_b14.json()["lokasi"] == "Blok 14"

    r_ho = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "PC Legacy Head Office",
            "kategori": "Komputer",
            "lokasi": "Head Office",
            "status": "Digunakan",
        },
    )
    assert r_ho.status_code == 201
    assert r_ho.json()["lokasi"] == "Head Office"

    r_gud = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "Monitor Stok Gudang",
            "kategori": "Monitor",
            "lokasi": "Gudang",
            "status": "Tidak Digunakan",
        },
    )
    assert r_gud.status_code == 201
    assert r_gud.json()["lokasi"] == "Gudang"
    assert r_gud.json()["status"] == "Tidak Digunakan"

    r_cctv = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "nama_aset": "CCTV Gerbang",
            "kategori": "CCTV",
            "lokasi": "Ruko Konter",
            "status": "Aktif",
        },
    )
    assert r_cctv.status_code == 201
    assert r_cctv.json()["status"] == "Aktif"

    # Filter lokasi=Blok 14 hanya menangkap Blok 14 (termasuk aliasnya), bukan Head Office
    res_b14 = client.get("/api/v1/assets", headers=headers, params={"lokasi": "Blok 14"})
    ids_b14 = [it["id_aset"] for it in res_b14.json()["items"]]
    assert r_b14.json()["id_aset"] in ids_b14
    assert r_ho.json()["id_aset"] not in ids_b14

    # Filter status=Aktif menangkap CCTV Aktif tanpa mencampurkan Digunakan
    res_aktif = client.get("/api/v1/assets", headers=headers, params={"status": "Aktif"})
    ids_aktif = [it["id_aset"] for it in res_aktif.json()["items"]]
    assert ids_aktif == [r_cctv.json()["id_aset"]]

    # Filter status=Tidak Digunakan menangkap Monitor Tidak Digunakan
    res_unused = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "monitor", "tab": "Tidak Digunakan"},
    )
    assert res_unused.json()["total"] == 1
    assert res_unused.json()["items"][0]["id_aset"] == r_gud.json()["id_aset"]
