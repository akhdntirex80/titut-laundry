"""Test integrasi app Flask dengan database MariaDB sungguhan (DB test terpisah)."""
import re

from conftest import PASSWORD, login


# ------------------------------------------------------------------ util
def test_rupiah_format(app):
    f = app.jinja_env.filters["rupiah"]
    assert f(35000) == "Rp 35.000"
    assert f("45000.00") == "Rp 45.000"
    assert f(0) == "Rp 0"
    assert f(None) == "Rp 0"
    assert f("bukan-angka") == "Rp 0"
    assert f(-2000) == "Rp -2.000"


# ------------------------------------------------------------------ auth (US-01)
def test_login_page_200(client):
    r = client.get("/login")
    assert r.status_code == 200


def test_dashboard_butuh_login(client):
    r = client.get("/")
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


def test_login_password_salah(client):
    r = login(client, "owner", "salah-semua")
    assert r.status_code == 200
    assert b"Username atau password salah" in r.data
    with client.session_transaction() as s:
        assert "user_id" not in s


def test_login_username_tak_ada(client):
    r = login(client, "hantu", "apapun")
    assert r.status_code == 200
    with client.session_transaction() as s:
        assert "user_id" not in s


def test_login_placeholder_hash_ditolak(client):
    """User dengan hash placeholder GANTI_DENGAN_HASH tidak boleh bisa login."""
    import mysql.connector
    import config
    cfg = dict(config.DB_CONFIG); cfg.pop("use_pure", None)
    conn = mysql.connector.connect(**cfg)
    cur = conn.cursor()
    cur.execute("INSERT INTO users (nama, username, password_hash, role) "
                "VALUES ('Placeholder', 'placeholder', 'GANTI_DENGAN_HASH', 'pegawai') "
                "ON DUPLICATE KEY UPDATE password_hash='GANTI_DENGAN_HASH'")
    conn.commit(); cur.close(); conn.close()

    r = login(client, "placeholder", "apapun")
    assert r.status_code == 200
    with client.session_transaction() as s:
        assert "user_id" not in s


def test_login_owner_sukses(client):
    r = login(client, "owner", PASSWORD)
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/") or r.headers["Location"].endswith("dashboard")
    with client.session_transaction() as s:
        assert s["user_id"] == 1
        assert s["role"] == "owner"
        assert s["nama"] == "Yuni"


def test_login_pegawai_sukses(client):
    r = login(client, "pegawai1", PASSWORD)
    assert r.status_code == 302
    with client.session_transaction() as s:
        assert s["role"] == "pegawai"


def test_logout(client):
    login(client, "owner", PASSWORD)
    r = client.get("/logout")
    assert r.status_code == 302
    with client.session_transaction() as s:
        assert "user_id" not in s


def test_user_nonaktif_tidak_bisa_login(client):
    import mysql.connector
    import config
    cfg = dict(config.DB_CONFIG); cfg.pop("use_pure", None)
    conn = mysql.connector.connect(**cfg)
    cur = conn.cursor()
    cur.execute("INSERT INTO users (nama, username, password_hash, role, aktif) "
                "SELECT 'Nonaktif','nonaktif',password_hash,'pegawai',0 FROM users WHERE username='owner' "
                "ON DUPLICATE KEY UPDATE aktif=0")
    conn.commit(); cur.close(); conn.close()
    r = login(client, "nonaktif", PASSWORD)
    assert r.status_code == 200
    with client.session_transaction() as s:
        assert "user_id" not in s


# ------------------------------------------------------------------ dashboard (US-13, US-10, US-08)
def test_dashboard_owner_200(client):
    login(client, "owner", PASSWORD)
    r = client.get("/")
    assert r.status_code == 200
    assert b"Dashboard" in r.data


def test_dashboard_pegawai_200(client):
    login(client, "pegawai1", PASSWORD)
    r = client.get("/")
    assert r.status_code == 200


def test_dashboard_pegawai_tidak_lihat_menu_layanan(client):
    login(client, "pegawai1", PASSWORD)
    r = client.get("/")
    assert b"Layanan & Tarif" not in r.data or b"Khusus owner" in r.data


# ------------------------------------------------------------------ pelanggan (US-02)
def test_pelanggan_list_200(client):
    login(client, "pegawai1", PASSWORD)
    r = client.get("/pelanggan")
    assert r.status_code == 200
    assert b"Budi Santoso" in r.data  # data seed


def test_pelanggan_pencarian(client):
    login(client, "owner", PASSWORD)
    r = client.get("/pelanggan?q=Siti")
    assert r.status_code == 200
    assert b"Siti Aminah" in r.data
    assert b"Budi Santoso" not in r.data


def test_pelanggan_tambah_validasi(client):
    login(client, "owner", PASSWORD)
    r = client.post("/pelanggan/tambah", data={"nama": "", "no_whatsapp": ""},
                    follow_redirects=True)
    assert r.status_code == 200
    assert b"wajib diisi" in r.data


def test_pelanggan_tambah_dan_ubah(client):
    login(client, "owner", PASSWORD)
    nama = "Test Pelanggan XYZ"
    r = client.post("/pelanggan/tambah",
                    data={"nama": nama, "no_whatsapp": "081299988877",
                          "alamat": "Gresik", "is_member": "on"},
                    follow_redirects=True)
    assert r.status_code == 200
    assert nama.encode() in r.data

    # cari id-nya lewat database
    import mysql.connector
    import config
    cfg = dict(config.DB_CONFIG); cfg.pop("use_pure", None)
    conn = mysql.connector.connect(**cfg)
    cur = conn.cursor()
    cur.execute("SELECT id, is_member FROM pelanggan WHERE nama=%s", (nama,))
    pid, is_member = cur.fetchone()
    cur.close(); conn.close()
    assert is_member == 1

    r = client.post(f"/pelanggan/{pid}/ubah",
                    data={"nama": nama + " Edit", "no_whatsapp": "081200000000",
                          "alamat": "", "is_member": ""},
                    follow_redirects=True)
    assert r.status_code == 200

    conn = mysql.connector.connect(**cfg)
    cur = conn.cursor()
    cur.execute("SELECT nama, no_whatsapp, alamat, is_member FROM pelanggan WHERE id=%s", (pid,))
    row = cur.fetchone(); cur.close(); conn.close()
    assert row[0] == nama + " Edit"
    assert row[1] == "081200000000"
    assert row[2] is None
    assert row[3] == 0


def test_pelanggan_ubah_404(client):
    login(client, "owner", PASSWORD)
    assert client.get("/pelanggan/999999/ubah").status_code == 404
    assert client.post("/pelanggan/999999/ubah",
                       data={"nama": "x", "no_whatsapp": "1"}).status_code == 404


def test_pelanggan_form_halaman(client):
    login(client, "owner", PASSWORD)
    assert client.get("/pelanggan/tambah").status_code == 200


# ------------------------------------------------------------------ layanan & tarif (US-03, khusus owner)
def test_layanan_khusus_owner(client):
    # tanpa login
    assert client.get("/layanan").status_code == 302
    # pegawai dilarang
    login(client, "pegawai1", PASSWORD)
    assert client.get("/layanan").status_code == 403
    assert client.post("/layanan/tambah",
                       data={"nama_layanan": "X", "tarif_per_kg": "1000", "estimasi_jam": "24"}
                       ).status_code == 403
    assert client.get("/layanan/1/ubah").status_code == 403


def test_layanan_list_owner(client):
    login(client, "owner", PASSWORD)
    r = client.get("/layanan")
    assert r.status_code == 200
    assert b"Cuci Kering" in r.data  # seed


def test_layanan_tambah_validasi(client):
    login(client, "owner", PASSWORD)
    r = client.post("/layanan/tambah",
                    data={"nama_layanan": "", "tarif_per_kg": "abc", "estimasi_jam": "-1"},
                    follow_redirects=True)
    assert r.status_code == 200
    assert b"dengan benar" in r.data
    # tarif negatif ditolak
    r = client.post("/layanan/tambah",
                    data={"nama_layanan": "Neg", "tarif_per_kg": "-5", "estimasi_jam": "24"},
                    follow_redirects=True)
    assert b"dengan benar" in r.data
    # tarif non-finite (nan/inf) ditolak, bukan error 500
    for bad in ("nan", "inf", "-inf", "1e999"):
        r = client.post("/layanan/tambah",
                        data={"nama_layanan": "Bad", "tarif_per_kg": bad, "estimasi_jam": "24"},
                        follow_redirects=True)
        assert r.status_code == 200
        assert b"dengan benar" in r.data, bad


def test_layanan_tambah_dan_ubah_owner(client):
    login(client, "owner", PASSWORD)
    nama = "Layanan Test ZZ"
    r = client.post("/layanan/tambah",
                    data={"nama_layanan": nama, "tarif_per_kg": "8000", "estimasi_jam": "12"},
                    follow_redirects=True)
    assert r.status_code == 200
    assert nama.encode() in r.data

    import mysql.connector
    import config
    cfg = dict(config.DB_CONFIG); cfg.pop("use_pure", None)
    conn = mysql.connector.connect(**cfg)
    cur = conn.cursor()
    cur.execute("SELECT id FROM layanan WHERE nama_layanan=%s", (nama,))
    lid = cur.fetchone()[0]; cur.close(); conn.close()

    r = client.post(f"/layanan/{lid}/ubah",
                    data={"nama_layanan": nama, "tarif_per_kg": "9500",
                          "estimasi_jam": "24", "aktif": "on"},
                    follow_redirects=True)
    assert r.status_code == 200

    conn = mysql.connector.connect(**cfg)
    cur = conn.cursor()
    cur.execute("SELECT tarif_per_kg, estimasi_jam, aktif FROM layanan WHERE id=%s", (lid,))
    row = cur.fetchone(); cur.close(); conn.close()
    assert float(row[0]) == 9500.0
    assert row[1] == 24
    assert row[2] == 1


def test_layanan_ubah_404(client):
    login(client, "owner", PASSWORD)
    assert client.get("/layanan/999999/ubah").status_code == 404


# ------------------------------------------------------------------ halaman error
def test_404_handler(client):
    login(client, "owner", PASSWORD)
    r = client.get("/halaman-tidak-ada")
    assert r.status_code == 404
    assert b"404" in r.data


def test_403_handler(client):
    login(client, "pegawai1", PASSWORD)
    r = client.get("/layanan")
    assert r.status_code == 403
    assert b"403" in r.data


# ------------------------------------------------------------------ tampilan rupiah
def test_rupiah_dipakai_di_template(client):
    login(client, "owner", PASSWORD)
    r = client.get("/")
    assert r.status_code == 200
    # tidak boleh ada angka desimal mentah khas DB seperti 45000.00 untuk uang
    assert not re.search(rb"Rp\s+\d+\.\d{2}\b", r.data)
    # pemasukan (uang) harus terformat rupiah; data seed pemasukan hari ini = 45.000
    assert b"Rp 45.000" in r.data
