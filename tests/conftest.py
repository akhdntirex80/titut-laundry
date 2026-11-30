"""Fixture pytest: DB test terpisah + klien Flask."""
import os

import mysql.connector
import pytest

# Harus diset sebelum app.py dibaca
TEST_DB = "putra_laundry_test"
os.environ["DB_NAME"] = TEST_DB
os.environ["SECRET_KEY"] = "test-secret"
os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "3306")
os.environ.setdefault("DB_USER", "root")
os.environ.setdefault("DB_PASSWORD", "")

import config  # noqa: E402
import setup_db  # noqa: E402

PASSWORD = "rahasia123"


def _cfg():
    cfg = dict(config.DB_CONFIG)
    cfg.pop("use_pure", None)
    cfg.pop("database", None)
    return cfg


@pytest.fixture(scope="session", autouse=True)
def buat_db_test():
    """Buat database test + skema + password login, dari nol."""
    conn = mysql.connector.connect(**_cfg())
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
    cur.close()

    # nama database test harus ikut terpakai (bukan hardcode putra_laundry)
    setup_db.jalankan_sql(conn, setup_db.cari_file_sql(), nama_db=TEST_DB)

    cur = conn.cursor()
    from werkzeug.security import generate_password_hash
    for username in ("owner", "pegawai1"):
        cur.execute(
            "UPDATE users SET password_hash=%s WHERE username=%s",
            (generate_password_hash(PASSWORD), username))
    conn.commit()
    cur.close()
    conn.close()
    yield TEST_DB


@pytest.fixture()
def app(buat_db_test):
    from app import app as flask_app
    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, username="owner", password=PASSWORD):
    return client.post("/login", data={"username": username, "password": password},
                       follow_redirects=False)
