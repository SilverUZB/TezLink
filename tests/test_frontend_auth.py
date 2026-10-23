import re
import sqlite3

from fastapi.testclient import TestClient

import main


def test_driver_pin_gate_and_role_separation(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DISPATCHER_PIN", "1234")
    monkeypatch.setattr(main, "DRIVER_PIN", "5678")
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "tezlink-test.db")

    with TestClient(main.app) as client:
        for path in ("/", "/d", "/b", "/p/demo-token", "/static/style.css", "/static/favicon.svg"):
            assert client.get(path).status_code == 200

        assert client.post(
            "/api/brigades/auth",
            headers={"X-Role-Pin": "0000"},
        ).status_code == 401

        response = client.post(
            "/api/brigades/auth",
            headers={"X-Role-Pin": "5678"},
        )
        assert response.status_code == 200
        assert response.json() == {"authenticated": True}

        assert client.get(
            "/api/calls",
            headers={"X-Role-Pin": "5678"},
        ).status_code == 401
        assert client.get(
            "/api/calls",
            headers={"X-Role-Pin": "1234"},
        ).status_code == 200

    with sqlite3.connect(main.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM brigades").fetchone()[0] == 0


def test_driver_pin_prompt_precedes_brigade_login():
    html = (main.STATIC_DIR / "brigade.html").read_text(encoding="utf-8")

    assert 'id="pin-form"' in html
    assert 'id="login-form" class="hidden"' in html
    assert "apiRequest('/api/brigades/auth'" in html
    assert "PIN kod (ixtiyoriy)" not in html
    assert "if (brigadeId) initMain()" not in html


def test_dispatcher_and_home_show_correct_entry_points():
    dispatcher = (main.STATIC_DIR / "dispatcher.html").read_text(encoding="utf-8")
    home = (main.STATIC_DIR / "index.html").read_text(encoding="utf-8")

    assert 'id="auth-form"' in dispatcher
    assert "document.body.classList.add('is-authenticated')" in dispatcher
    assert 'id="token-form"' in home
    assert 'id="token-input"' in home
    assert 'class="brand-badge" aria-hidden="true">103</span>' in home


def test_startup_waits_for_connected_quick_tunnel():
    launcher = (main.BASE_DIR / "start.bat").read_text(encoding="utf-8")
    log = (
        "INF |  Your quick Tunnel has been created! Visit it at:  |\n"
        "INF |  https://demo-link.trycloudflare.com  |\n"
        "INF Registered tunnel connection connIndex=0 protocol=quic\n"
    )

    url = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", log)
    assert url
    assert "Registered tunnel connection" in log
    assert 'start "TezLink server" cmd /k' in launcher
    assert 'start "TezLink tunnel" cmd /k' in launcher
    assert "Invoke-WebRequest -Uri ($match.Value + '/d')" in launcher
    assert 'start "" "%URL%/d"' in launcher
