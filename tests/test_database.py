"""Uji integrasi skema DB sungguhan: trigger, view, status flow (MariaDB/MySQL)."""
import re

import mysql.connector
import pytest

import config
import setup_db

TRG_DB = "putra_laundry_trg_test"


def _cfg():
    cfg = dict(config.DB_CONFIG)
    cfg.pop("use_pure", None)
    cfg.pop("database", None)
    return cfg


@pytest.fixture(scope="module")
def db():
    conn = mysql.connector.connect(**_cfg())
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{TRG_DB}`")
    cur.close()
    setup_db.jalankan_sql(conn, setup_db.cari_file_sql(), nama_db=TRG_DB)
    cur = conn.cursor()
    cur.execute(f"USE `{TRG_DB}`")
    cur.close()
    conn.autocommit = True
    yield conn
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{TRG_DB}`")
    cur.close()
    conn.close()


def _q(conn, sql, params=()):
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return rows


def test_trigger_nomor_transaksi_dan_total(db):
    conn = db
    _q(conn, "INSERT INTO pelanggan (nama, no_whatsapp) VALUES ('Trig', '081')")
    pid = _q(conn, "SELECT LAST_INSERT_ID() AS id")[0]["id"]
    # user_id=1 (owner dari data awal)
    _q(conn, "INSERT INTO transaksi (pelanggan_id, user_id) VALUES (%s, 1)", (pid,))
    tid = _q(conn, "SELECT LAST_INSERT_ID() AS id")[0]["id"]

    trx = _q(conn, "SELECT * FROM transaksi WHERE id=%s", (tid,))[0]
    # nomor transaksi otomatis PL-YYYYMMDD-NNNN
    no1 = trx["no_transaksi"]
    assert re.fullmatch(r"PL-\d{8}-\d{4}", no1), no1

    # nomor urut bertambah untuk transaksi berikutnya hari ini
    _q(conn, "INSERT INTO transaksi (pelanggan_id, user_id) VALUES (%s, 1)", (pid,))
    no2 = _q(conn, "SELECT no_transaksi FROM transaksi WHERE id=%s",
             (_q(conn, "SELECT LAST_INSERT_ID() AS id")[0]["id"],))[0]["no_transaksi"]
    assert int(no2.rsplit("-", 1)[1]) == int(no1.rsplit("-", 1)[1]) + 1
    # riwayat status awal 'Diterima' tercatat
    rs = _q(conn, "SELECT status FROM riwayat_status WHERE transaksi_id=%s", (tid,))
    assert rs == [{"status": "Diterima"}]

    _q(conn, "INSERT INTO detail_transaksi (transaksi_id, layanan_id, berat_kg) VALUES (%s, 1, 2.5)", (tid,))
    trx = _q(conn, "SELECT * FROM transaksi WHERE id=%s", (tid,))[0]
    # total berat & biaya dihitung ulang; layanan 1 = Cuci Kering 5000/kg
    assert float(trx["total_berat"]) == 2.5
    assert float(trx["total_biaya"]) == 12500.0
    # snapshot tarif diisi trigger
    d = _q(conn, "SELECT tarif_per_kg, subtotal FROM detail_transaksi WHERE transaksi_id=%s", (tid,))[0]
    assert float(d["tarif_per_kg"]) == 5000.0
    assert float(d["subtotal"]) == 12500.0
    # estimasi selesai terisi
    assert trx["estimasi_selesai"] is not None


def test_alur_status_berurutan(db):
    conn = db
    _q(conn, "INSERT INTO pelanggan (nama, no_whatsapp) VALUES ('Status', '082')")
    pid = _q(conn, "SELECT LAST_INSERT_ID() AS id")[0]["id"]
    _q(conn, "INSERT INTO transaksi (pelanggan_id, user_id) VALUES (%s, 1)", (pid,))
    tid = _q(conn, "SELECT LAST_INSERT_ID() AS id")[0]["id"]

    # lompat status harus ditolak
    with pytest.raises(mysql.connector.Error):
        _q(conn, "UPDATE transaksi SET status_pengerjaan='Selesai' WHERE id=%s", (tid,))

    for status in ("Dicuci", "Dikeringkan", "Disetrika", "Selesai"):
        _q(conn, "UPDATE transaksi SET status_pengerjaan=%s WHERE id=%s", (status, tid))

    trx = _q(conn, "SELECT * FROM transaksi WHERE id=%s", (tid,))[0]
    assert trx["status_pengerjaan"] == "Selesai"
    assert trx["tanggal_selesai"] is not None
    # notifikasi WhatsApp 'selesai' diantrekan
    wa = _q(conn, "SELECT jenis, status_kirim FROM notifikasi_whatsapp WHERE transaksi_id=%s", (tid,))
    assert {"jenis": "selesai", "status_kirim": "Menunggu"} in wa
    # muncul di view reminder
    rem = _q(conn, "SELECT * FROM v_reminder_selesai WHERE id=%s", (tid,))
    assert len(rem) == 1

    _q(conn, "UPDATE transaksi SET status_pengerjaan='Diambil' WHERE id=%s", (tid,))
    trx = _q(conn, "SELECT * FROM transaksi WHERE id=%s", (tid,))[0]
    assert trx["tanggal_diambil"] is not None
    # riwayat status lengkap
    rs = [r["status"] for r in _q(conn, "SELECT status FROM riwayat_status WHERE transaksi_id=%s ORDER BY id", (tid,))]
    assert rs == ["Diterima", "Dicuci", "Dikeringkan", "Disetrika", "Selesai", "Diambil"]


def test_pembayaran_otomatis_status_lunas(db):
    conn = db
    _q(conn, "INSERT INTO pelanggan (nama, no_whatsapp) VALUES ('Bayar', '083')")
    pid = _q(conn, "SELECT LAST_INSERT_ID() AS id")[0]["id"]
    _q(conn, "INSERT INTO transaksi (pelanggan_id, user_id) VALUES (%s, 1)", (pid,))
    tid = _q(conn, "SELECT LAST_INSERT_ID() AS id")[0]["id"]
    _q(conn, "INSERT INTO detail_transaksi (transaksi_id, layanan_id, berat_kg) VALUES (%s, 1, 1.0)", (tid,))

    trx = _q(conn, "SELECT total_biaya, status_pembayaran FROM transaksi WHERE id=%s", (tid,))[0]
    total = float(trx["total_biaya"])
    assert total == 5000.0
    assert trx["status_pembayaran"] == "Belum Lunas"

    # pembayaran sebagian -> tetap Belum Lunas
    _q(conn, "INSERT INTO pembayaran (transaksi_id, user_id, jumlah) VALUES (%s, 1, %s)", (tid, total / 2))
    assert _q(conn, "SELECT status_pembayaran FROM transaksi WHERE id=%s", (tid,))[0]["status_pembayaran"] == "Belum Lunas"

    # pelunasan -> Lunas + notifikasi 'pembayaran'
    _q(conn, "INSERT INTO pembayaran (transaksi_id, user_id, jumlah) VALUES (%s, 1, %s)", (tid, total / 2))
    assert _q(conn, "SELECT status_pembayaran FROM transaksi WHERE id=%s", (tid,))[0]["status_pembayaran"] == "Lunas"
    wa = _q(conn, "SELECT jenis FROM notifikasi_whatsapp WHERE transaksi_id=%s AND jenis='pembayaran'", (tid,))
    assert len(wa) == 1

    # hapus pembayaran -> kembali Belum Lunas
    _q(conn, "DELETE FROM pembayaran WHERE transaksi_id=%s", (tid,))
    assert _q(conn, "SELECT status_pembayaran FROM transaksi WHERE id=%s", (tid,))[0]["status_pembayaran"] == "Belum Lunas"
    # sisa tagihan di view konsisten
    v = _q(conn, "SELECT sisa_tagihan, total_dibayar FROM v_daftar_pesanan WHERE id=%s", (tid,))[0]
    assert float(v["sisa_tagihan"]) == total
    assert float(v["total_dibayar"]) == 0.0


def test_view_antrian_urutan_dan_terlambat(db):
    rows = _q(conn := db, "SELECT * FROM v_antrian_pekerjaan ORDER BY urutan")
    assert rows, "antrian kosong"
    urutan = [r["urutan"] for r in rows]
    assert urutan == list(range(1, len(rows) + 1))
    assert all("terlambat" in r for r in rows)
