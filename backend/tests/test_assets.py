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


def test_tahap4_kpi_and_csv_more_than_10_items_per_category(
    client: TestClient,
    session: Session,
) -> None:
    """Tahap 4 (API): >10 data per kategori -> KPI independen halaman/filter & CSV penuh."""
    import csv
    import io
    from datetime import date, timedelta

    headers = _auth_headers(session, "admin_t4", UserRole.ADMINISTRATOR)
    today = date.today()

    def _parse_csv_response(resp) -> tuple[list[str], list[list[str]]]:
        assert resp.status_code == 200
        text = resp.content.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(text)))
        return rows[0], rows[1:]

    # 1. Laptop (12 unit tersebar di Blok 12, Blok 13, Blok 14)
    for i in range(1, 13):
        lok = ["Blok 12", "Blok 13", "Blok 14"][(i - 1) % 3]
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f"Laptop Unit {i}",
                "kategori": "Laptop",
                "lokasi": lok,
                "digunakan_oleh": f"User Laptop {i}",
                "attributes": {"os": "Windows 11 Pro", "merk": "ThinkPad"},
            },
        )
        assert r.status_code == 201

    res_ltp = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "laptop", "page": 1, "page_size": 10},
    )
    assert res_ltp.status_code == 200
    body_ltp = res_ltp.json()
    assert len(body_ltp["items"]) == 10
    assert body_ltp["total"] == 12
    kpi_ltp = body_ltp["category_kpi"]
    assert kpi_ltp["hero_val"] == "12"
    assert kpi_ltp["c1_val"] == "12"
    assert kpi_ltp["c2_val"] == "Blok 12, Blok 13 & Blok 14"

    # KPI tidak berubah saat pencarian atau filter lokasi aktif
    res_ltp_filtered = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "laptop", "lokasi": "Blok 12", "search": "TidakAda"},
    )
    assert res_ltp_filtered.json()["total"] == 0
    assert res_ltp_filtered.json()["category_kpi"]["hero_val"] == "12"
    assert res_ltp_filtered.json()["category_kpi"]["c2_val"] == "Blok 12, Blok 13 & Blok 14"

    hdr_ltp, rows_ltp = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "laptop"})
    )
    assert "ID ASET LAPTOP" in hdr_ltp and "MERK LAPTOP" in hdr_ltp
    assert len(rows_ltp) == 12

    _, rows_ltp_b12 = _parse_csv_response(
        client.get(
            "/api/v1/assets/export/csv",
            headers=headers,
            params={"category": "laptop", "lokasi": "Blok 12"},
        )
    )
    assert len(rows_ltp_b12) == 4

    # 2. Monitor (12 unit: 8 Digunakan, 4 Tidak Digunakan; HDMI=11 dominan, VGA=6)
    for i in range(1, 13):
        is_used = i <= 8
        ports = ["HDMI", "VGA"] if i <= 5 else (["HDMI"] if i <= 11 else ["VGA"])
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f'Monitor {i} 24"',
                "kategori": "Monitor",
                "lokasi": "Blok 14",
                "status": "Digunakan" if is_used else "Tidak Digunakan",
                "digunakan_oleh": f"PC-{i:03d}" if is_used else "",
                "attributes": {"merk": "LG", "ukuran_layar": "24", "konektivitas": ports},
            },
        )
        assert r.status_code == 201

    res_mon = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "monitor", "tab": "Digunakan", "page": 1, "page_size": 10},
    )
    kpi_mon = res_mon.json()["category_kpi"]
    assert kpi_mon["hero_val"] == "12"
    assert kpi_mon["c1_val"] == "8"
    assert kpi_mon["c2_val"] == "4"
    assert kpi_mon["c3_label"] == "KONEKTIVITAS UTAMA"
    assert kpi_mon["c3_val"] == "11"
    assert "HDMI" in kpi_mon["c3_sub"]

    hdr_mon, rows_mon = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "monitor"})
    )
    assert "ID ASET MONITOR" in hdr_mon and "KONEKTIVITAS" in hdr_mon
    assert len(rows_mon) == 12

    # 3. AC (12 unit: 2 terlambat < today, 3 segera 0..14 hari, 7 aman > 14 hari)
    ac_offsets = [-5, -1, 0, 7, 14, 15, 20, 30, 40, 50, 60, 90]
    for idx, offset in enumerate(ac_offsets, start=1):
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f"AC Daikin {idx}",
                "kategori": "AC",
                "lokasi": "Blok 14",
                "attributes": {
                    "merk": "Daikin",
                    "ruangan": f"Ruang {idx}",
                    "terakhir_cleaning": (today - timedelta(days=90)).isoformat(),
                    "cleaning_berikutnya": (today + timedelta(days=offset)).isoformat(),
                },
            },
        )
        assert r.status_code == 201

    kpi_ac = client.get(
        "/api/v1/assets", headers=headers, params={"category": "ac", "page": 1, "page_size": 10}
    ).json()["category_kpi"]
    assert kpi_ac["hero_val"] == "12"
    assert kpi_ac["c1_val"] == "3"
    assert kpi_ac["c2_val"] == "2"
    assert kpi_ac["c2_val_tone"] == "danger"

    hdr_ac, rows_ac = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "ac"})
    )
    assert "MERK AC" in hdr_ac and "CLEANING BERIKUTNYA" in hdr_ac
    assert len(rows_ac) == 12

    # 4. CCTV (12 unit: 7 Aktif, 3 Perbaikan, 2 Rusak)
    cctv_statuses = ["Aktif"] * 7 + ["Perbaikan"] * 3 + ["Rusak"] * 2
    for idx, st in enumerate(cctv_statuses, start=1):
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f"CCTV {idx}",
                "kategori": "CCTV",
                "lokasi": "Ruko Konter",
                "status": st,
                "attributes": {"merk": "Hikvision", "ruangan": f"Titik {idx}"},
            },
        )
        assert r.status_code == 201

    kpi_cctv = client.get(
        "/api/v1/assets", headers=headers, params={"category": "cctv", "page": 1, "page_size": 10}
    ).json()["category_kpi"]
    assert kpi_cctv["hero_val"] == "12"
    assert kpi_cctv["c1_val"] == "7"
    assert kpi_cctv["c2_val"] == "3"
    assert kpi_cctv["c3_val"] == "2"
    assert kpi_cctv["c3_val_tone"] == "danger"

    hdr_cctv, rows_cctv = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "cctv"})
    )
    assert "MERK CCTV" in hdr_cctv and "STATUS" in hdr_cctv
    assert len(rows_cctv) == 12

    # 5. Kendaraan (12 unit: pajak terdekat di item ke-12 via pajak_5tahunan = 15 hari lagi)
    for i in range(1, 13):
        p1 = (today + timedelta(days=120 + i)).isoformat()
        p5 = (
            (today + timedelta(days=15)).isoformat()
            if i == 12
            else (today + timedelta(days=300)).isoformat()
        )
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f"Kendaraan {i}",
                "kategori": "Kendaraan",
                "lokasi": "Blok 12",
                "attributes": {
                    "jenis_kendaraan": "Motor",
                    "merk_tipe": f"Honda Beat {i}",
                    "plat_nomor": f"R {1000 + i} AB",
                    "pajak_tahunan": p1,
                    "pajak_5tahunan": p5,
                    "terakhir_service": (today - timedelta(days=20 - (i % 5))).isoformat(),
                    "service_berikutnya": (today + timedelta(days=40 + i)).isoformat(),
                },
            },
        )
        assert r.status_code == 201

    kpi_knd = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "kendaraan", "page": 1, "page_size": 10},
    ).json()["category_kpi"]
    assert kpi_knd["hero_val"] == "12"
    assert kpi_knd["count"] == 3
    assert kpi_knd["c1_val"] == "15 Hari Lagi"
    assert kpi_knd["c1_val_tone"] == "danger"
    assert "R 1012 AB" in kpi_knd["c1_sub"]
    assert kpi_knd["c2_label"] == "JADWAL SERVICE BERIKUTNYA"
    assert kpi_knd["c2_val"] != "—"
    assert kpi_knd["c3_label"] == "TERAKHIR SERVICE"
    assert kpi_knd["c3_val"] != "—"

    hdr_knd, rows_knd = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "kendaraan"})
    )
    assert "PLAT NOMOR" in hdr_knd and "TERAKHIR SERVICE" in hdr_knd
    assert len(rows_knd) == 12

    # 6. Furnitur (12 unit: 6 Baik, 4 Rusak Ringan, 2 Rusak Berat)
    fur_conds = ["Baik"] * 6 + ["Rusak Ringan"] * 4 + ["Rusak Berat"] * 2
    for idx, cond in enumerate(fur_conds, start=1):
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f"Kursi {idx}",
                "kategori": "Furnitur",
                "lokasi": "Blok 13",
                "status": "Digunakan" if idx <= 9 else "Tidak Digunakan",
                "kondisi": cond,
                "attributes": {"jenis_furnitur": "Kursi"},
            },
        )
        assert r.status_code == 201

    kpi_fur = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "furnitur", "page": 1, "page_size": 10},
    ).json()["category_kpi"]
    assert kpi_fur["hero_val"] == "12"
    assert kpi_fur["c1_val"] == "6"
    assert "50%" in kpi_fur["c1_sub"]
    assert kpi_fur["c2_label"] == "PERLU PERBAIKAN / GANTI"
    assert kpi_fur["c2_val"] == "6"
    assert kpi_fur["c2_val_tone"] == "danger"

    hdr_fur, rows_fur = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "furnitur"})
    )
    assert "JENIS FURNITUR" in hdr_fur and "KONDISI" in hdr_fur
    assert len(rows_fur) == 12

    # 7. Jaringan (12 unit: 9 ber-IP, 3 tiap lokasi Blok 12/13/14/Ruko, 5 di Rak Server)
    for i in range(1, 13):
        lok = ["Blok 12", "Blok 13", "Blok 14", "Ruko Konter"][(i - 1) % 4]
        ruang = "Rak Server Utama" if i <= 5 else f"Plafon Area {i}"
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "nama_aset": f"Switch {i}",
                "kategori": "Jaringan",
                "lokasi": lok,
                "attributes": {
                    "jenis_perangkat": "Switch",
                    "merk_tipe": f"TP-Link SG-{i}",
                    "ip_ssid": f"192.168.1.{100 + i}" if i <= 9 else "",
                    "ruangan": ruang,
                },
            },
        )
        assert r.status_code == 201

    kpi_net = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "jaringan", "page": 1, "page_size": 10},
    ).json()["category_kpi"]
    assert kpi_net["hero_val"] == "12"
    assert kpi_net["count"] == 3
    assert kpi_net["c1_val"] == "9"
    assert kpi_net["c2_label"] == "SEBARAN AREA GEDUNG"
    assert kpi_net["c2_val"] == "9 Gedung · 3 Ruko"
    assert kpi_net["c3_label"] == "TITIK PENEMPATAN UTAMA"
    assert kpi_net["c3_val"] == "5"

    hdr_net, rows_net = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "jaringan"})
    )
    assert "JENIS PERANGKAT" in hdr_net and "RUANGAN / TITIK PENEMPATAN" in hdr_net
    assert len(rows_net) == 12

    # 8. Lainnya (12 unit across 3 tabel kustom: Obeng, Tangga, Bor -> terbaru Bor)
    table_ids: dict[str, int] = {}
    for tbl_name in ("Obeng", "Tangga", "Bor"):
        r_tbl = client.post(
            "/api/v1/assets/custom-tables",
            headers=headers,
            json={
                "nama": tbl_name,
                "columns": [
                    {"label": "Nama", "type": "Teks"},
                    {"label": "Harga", "type": "Rupiah"},
                    {"label": "Lokasi", "type": "Teks"},
                    {"label": "Keterangan", "type": "Teks"},
                ],
            },
        )
        assert r_tbl.status_code == 201
        table_ids[tbl_name] = r_tbl.json()["id"]

    custom_cats = ["Obeng"] * 5 + ["Tangga"] * 4 + ["Bor"] * 3
    for idx, ck in enumerate(custom_cats, start=1):
        r = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "kategori": "Lainnya",
                "custom_table_id": table_ids[ck],
                "custom_values": {
                    "nama": f"Barang Kustom {idx}",
                    "harga": idx * 10000,
                    "lokasi": "Blok 12",
                    "keterangan": f"Catatan {idx}" if idx <= 10 else "",
                },
            },
        )
        assert r.status_code == 201

    kpi_oth = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "lainnya", "page": 1, "page_size": 10},
    ).json()["category_kpi"]
    assert kpi_oth["hero_label"] == "TOTAL KATEGORI KUSTOM"
    assert kpi_oth["hero_val"] == "3"
    assert kpi_oth["count"] == 3
    assert kpi_oth["c1_label"] == "TOTAL KESELURUHAN ITEM"
    assert kpi_oth["c1_val"] == "12"
    assert kpi_oth["c2_label"] == "KATEGORI TERBARU"
    assert kpi_oth["c2_val"] == "Bor"
    assert kpi_oth["c3_label"] == "KELENGKAPAN DATA"
    assert kpi_oth["c3_val"] == "12"

    hdr_oth, rows_oth = _parse_csv_response(
        client.get("/api/v1/assets/export/csv", headers=headers, params={"category": "lainnya"})
    )
    assert "TABEL / KATEGORI KUSTOM" in hdr_oth and "DATA KOLOM KUSTOM" in hdr_oth
    assert len(rows_oth) == 12


def test_tahap5_custom_tables_full_lifecycle(
    client: TestClient,
    session: Session,
) -> None:
    """Tahap 5 (API): Buat tabel kustom, isi 3 barang, tambah kolom, blok hapus, KPI & CSV."""
    import csv
    import io

    headers = _auth_headers(session, "admin_t5", UserRole.ADMINISTRATOR)

    # 1. Buat tabel "Alat Kerja" (Nama: Teks, Harga: Rupiah, Lokasi: Teks, Keterangan: Teks)
    r_tbl = client.post(
        "/api/v1/assets/custom-tables",
        headers=headers,
        json={
            "nama": "Alat Kerja",
            "columns": [
                {"label": "Nama", "type": "Teks"},
                {"label": "Harga", "type": "Rupiah"},
                {"label": "Lokasi", "type": "Teks"},
                {"label": "Keterangan", "type": "Teks"},
            ],
        },
    )
    assert r_tbl.status_code == 201
    tbl_data = r_tbl.json()
    tbl_id = tbl_data["id"]
    assert tbl_data["nama"] == "Alat Kerja"
    assert [c["key"] for c in tbl_data["columns"]] == ["nama", "harga", "lokasi", "keterangan"]

    # Duplikat nama tabel ditolak 409 & tipe kolom tidak valid ditolak 422
    assert (
        client.post(
            "/api/v1/assets/custom-tables",
            headers=headers,
            json={"nama": "Alat Kerja", "columns": [{"label": "Nama", "type": "Teks"}]},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/assets/custom-tables",
            headers=headers,
            json={"nama": "Tabel Salah", "columns": [{"label": "A", "type": "Boolean"}]},
        ).status_code
        == 422
    )

    # 2. Isi 3 barang (2 memiliki Lokasi/Keterangan, 1 kosong Lokasi & Keterangan)
    items_payload = [
        {
            "nama": "Obeng Set Tekiro",
            "harga": "Rp 75.000",
            "lokasi": "Blok 14",
            "keterangan": "Laci IT",
        },
        {
            "nama": "Tang Krimping RJ45",
            "harga": 125000,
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
    created_ids: list[str] = []
    for cv in items_payload:
        res_item = client.post(
            "/api/v1/assets",
            headers=headers,
            json={
                "kategori": "Lainnya",
                "custom_table_id": tbl_id,
                "custom_values": cv,
            },
        )
        assert res_item.status_code == 201, res_item.text
        created_ids.append(res_item.json()["id_aset"])

    # Verifikasi nilai Rupiah tersimpan sebagai int dan tampil pada query tabel kustom
    list_res = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "lainnya", "custom_table_id": tbl_id},
    )
    assert list_res.status_code == 200
    list_body = list_res.json()
    assert list_body["total"] == 3
    assert len(list_body["custom_tables"]) == 1
    assert list_body["custom_tables"][0]["item_count"] == 3
    by_id = {it["id_aset"]: it for it in list_body["items"]}
    assert by_id[created_ids[0]]["custom_values"]["harga"] == 75000
    assert by_id[created_ids[0]]["nama_aset"] == "Obeng Set Tekiro"
    assert by_id[created_ids[2]]["lokasi"] == ""

    # 3. Tambah kolom "Tanggal Beli" (Tanggal): data lama utuh, kolom baru kosong
    r_add_col = client.post(
        f"/api/v1/assets/custom-tables/{tbl_id}/columns",
        headers=headers,
        json={"label": "Tanggal Beli", "type": "Tanggal"},
    )
    assert r_add_col.status_code == 200
    assert [c["key"] for c in r_add_col.json()["columns"]] == [
        "nama",
        "harga",
        "lokasi",
        "keterangan",
        "tanggal_beli",
    ]

    after_col = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "lainnya", "custom_table_id": tbl_id},
    ).json()
    assert after_col["total"] == 3
    first_after = next(it for it in after_col["items"] if it["id_aset"] == created_ids[0])
    assert first_after["custom_values"]["nama"] == "Obeng Set Tekiro"
    assert first_after["custom_values"]["harga"] == 75000
    assert first_after["custom_values"].get("tanggal_beli", "") == ""

    # Validasi tanggal tidak valid ditolak 422, tanggal valid tersimpan
    assert (
        client.put(
            f"/api/v1/assets/{created_ids[0]}",
            headers=headers,
            json={"custom_values": {"tanggal_beli": "bukan-tanggal"}},
        ).status_code
        == 422
    )
    upd_ok = client.put(
        f"/api/v1/assets/{created_ids[0]}",
        headers=headers,
        json={"custom_values": {"tanggal_beli": "2026-12-20"}},
    )
    assert upd_ok.status_code == 200
    assert upd_ok.json()["custom_values"]["tanggal_beli"] == "2026-12-20"
    assert upd_ok.json()["custom_values"]["harga"] == 75000

    # 4. Tabel berisi data tidak bisa dihapus (409)
    del_nonempty = client.delete(
        f"/api/v1/assets/custom-tables/{tbl_id}",
        headers=headers,
    )
    assert del_nonempty.status_code == 409

    # 5. Buat tabel kedua (kosong) dan cek KPI Lainnya sesuai spesifikasi
    r_tbl2 = client.post(
        "/api/v1/assets/custom-tables",
        headers=headers,
        json={
            "nama": "Alat Kebersihan",
            "columns": [
                {"label": "Nama", "type": "Teks"},
                {"label": "Jumlah", "type": "Angka"},
            ],
        },
    )
    assert r_tbl2.status_code == 201
    tbl2_id = r_tbl2.json()["id"]

    kpi = client.get(
        "/api/v1/assets",
        headers=headers,
        params={"category": "lainnya"},
    ).json()["category_kpi"]
    assert kpi["hero_val"] == "2"
    assert kpi["c1_val"] == "3"
    assert kpi["c2_val"] == "Alat Kebersihan"
    assert kpi["c3_val"] == "2"

    # 6. Export CSV khusus tabel "Alat Kerja" membawa kolom tabel tersebut
    csv_resp = client.get(
        "/api/v1/assets/export/csv",
        headers=headers,
        params={"category": "lainnya", "custom_table_id": tbl_id},
    )
    assert csv_resp.status_code == 200
    csv_rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8-sig"))))
    assert csv_rows[0] == ["ID ASET", "NAMA", "HARGA", "LOKASI", "KETERANGAN", "TANGGAL BELI"]
    assert len(csv_rows[1:]) == 3
    assert any("Rp 75.000" in r and "20 Des 2026" in r for r in csv_rows[1:])

    # 7. Hapus tabel kosong berhasil, hapus semua item lalu hapus tabel pertama berhasil
    assert (
        client.delete(
            f"/api/v1/assets/custom-tables/{tbl2_id}", headers=headers
        ).status_code
        == 200
    )
    for cid in created_ids:
        assert client.delete(f"/api/v1/assets/{cid}", headers=headers).status_code == 200
    assert (
        client.delete(
            f"/api/v1/assets/custom-tables/{tbl_id}", headers=headers
        ).status_code
        == 200
    )
