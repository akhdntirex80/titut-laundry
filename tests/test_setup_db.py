"""Reproduksi bug: nama database hardcode 'putra_laundry' di setup_db.py."""
import mysql.connector

import config
import setup_db

SCRATCH_DB = "putra_laundry_scratch_test"


def _cfg_tanpa_db():
    cfg = dict(config.DB_CONFIG)
    cfg.pop("use_pure", None)
    cfg.pop("database", None)
    return cfg


def test_setup_memakai_nama_db_dari_konfigurasi():
    conn = mysql.connector.connect(**_cfg_tanpa_db())
    try:
        cur = conn.cursor()
        cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
        cur.close()

        setup_db.jalankan_sql(conn, setup_db.cari_file_sql(), nama_db=SCRATCH_DB)

        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=%s",
            (SCRATCH_DB,))
        jumlah_tabel = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema=%s",
                    (SCRATCH_DB,))
        jumlah_trigger = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{SCRATCH_DB}`.users")
        jumlah_user = cur.fetchone()[0]
        cur.close()

        assert jumlah_tabel >= 10, f"tabel di {SCRATCH_DB}: {jumlah_tabel}"
        assert jumlah_trigger == 12, f"trigger di {SCRATCH_DB}: {jumlah_trigger}"
        assert jumlah_user == 2, f"user awal di {SCRATCH_DB}: {jumlah_user}"

        # password diisi ke database yang benar
        setup_db.isi_password(conn, "owner", "rahasia", nama_db=SCRATCH_DB)
        cur = conn.cursor()
        cur.execute(f"SELECT password_hash FROM `{SCRATCH_DB}`.users WHERE username='owner'")
        assert cur.fetchone()[0] != "GANTI_DENGAN_HASH"
        cur.close()

        # cleanup
        cur = conn.cursor()
        cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
        cur.close()
        conn.commit()
    finally:
        conn.close()
