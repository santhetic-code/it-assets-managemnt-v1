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
    assert "Head Office (Office Blok 14)" in data["locations"]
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
