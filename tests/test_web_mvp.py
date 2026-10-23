import os

from app import app, init_db


def setup_test_db():
    app.config["TESTING"] = True
    app.config["DATABASE"] = os.path.join(app.root_path, "data", "test_tezlink.db")
    if os.path.exists(app.config["DATABASE"]):
        os.remove(app.config["DATABASE"])
    init_db()


def test_dispatcher_login_and_dashboard():
    setup_test_db()
    client = app.test_client()
    response = client.post(
        "/login",
        data={"username": "dispatcher", "password": "admin123"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Dispatcher paneli" in response.data


def test_driver_login_and_dashboard():
    setup_test_db()
    client = app.test_client()
    response = client.post(
        "/login",
        data={"username": "driver1", "password": "driver123"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Haydovchi paneli" in response.data


def test_dispatcher_can_create_ride():
    setup_test_db()
    client = app.test_client()
    client.post("/login", data={"username": "dispatcher", "password": "admin123"})
    response = client.post(
        "/dispatcher/create-ride",
        data={
            "patient_name": "Dilshod",
            "pickup_lat": "41.33",
            "pickup_lon": "69.28",
            "dropoff_lat": "41.29",
            "dropoff_lon": "69.22",
            "priority": "urgent",
            "assigned_driver_id": "",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    import sqlite3
    conn = sqlite3.connect(app.config["DATABASE"])
    row = conn.execute("SELECT patient_name FROM rides WHERE patient_name = ?", ("Dilshod",)).fetchone()
    conn.close()
    assert row is not None
