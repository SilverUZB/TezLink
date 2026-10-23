from __future__ import annotations

import json
import math
import os
import re
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Optional
from urllib.parse import urlsplit

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from routing import get_route

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "tezlink.db"

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
DISPATCHER_PIN = os.getenv("DISPATCHER_PIN", "").strip()
DRIVER_PIN = os.getenv("DRIVER_PIN", "").strip()


class CallCreateRequest(BaseModel):
    phone: Optional[str] = None
    address_text: Optional[str] = None


class LocationUpdateRequest(BaseModel):
    lat: float
    lng: float
    accuracy: Optional[float] = None


class BrigadeLoginRequest(BaseModel):
    name: str


class BrigadePingRequest(BaseModel):
    lat: float
    lng: float


class BrigadeDispatchRequest(BaseModel):
    brigade_id: int


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if bool(DISPATCHER_PIN) != bool(DRIVER_PIN):
        raise RuntimeError(
            "DISPATCHER_PIN va DRIVER_PIN ikkalasi ham o'rnatilishi yoki ikkalasi ham bo'sh bo'lishi kerak."
        )
    if not DISPATCHER_PIN and not DRIVER_PIN:
        print("DEMO: PIN o'chiq")
    init_db()
    yield


app = FastAPI(title="TezLink API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def ensure_db_dir() -> None:
    DATA_DIR.mkdir(exist_ok=True)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def fmt_dt(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except ValueError:
        return None


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    ensure_db_dir()
    conn = get_db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS brigades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            last_seen TEXT,
            lat REAL,
            lng REAL
        );

        CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            display_no INTEGER NOT NULL,
            token TEXT NOT NULL UNIQUE,
            phone TEXT,
            address_text TEXT,
            address_label TEXT,
            status TEXT NOT NULL DEFAULT 'waiting',
            brigade_id INTEGER,
            lat REAL,
            lng REAL,
            accuracy REAL,
            created_at TEXT NOT NULL,
            located_at TEXT,
            expires_at TEXT NOT NULL,
            driver_lat REAL,
            driver_lng REAL,
            driver_updated_at TEXT,
            route_distance_m INTEGER,
            route_geometry TEXT,
            FOREIGN KEY (brigade_id) REFERENCES brigades(id)
        );

        CREATE TABLE IF NOT EXISTS route_state (
            call_id INTEGER PRIMARY KEY,
            calculated_at TEXT NOT NULL,
            driver_lat REAL NOT NULL,
            driver_lng REAL NOT NULL,
            FOREIGN KEY (call_id) REFERENCES calls(id)
        );
        """
    )
    conn.commit()
    conn.close()


def role_pin_required(role: str, x_role_pin: Optional[str]) -> None:
    expected = DISPATCHER_PIN if role == "dispatcher" else DRIVER_PIN
    if expected and (not x_role_pin or x_role_pin != expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"{role.title()} PIN is required.")


def any_role_pin_required(x_role_pin: Optional[str]) -> None:
    if DISPATCHER_PIN and x_role_pin == DISPATCHER_PIN:
        return
    if DRIVER_PIN and x_role_pin == DRIVER_PIN:
        return
    if not DISPATCHER_PIN and not DRIVER_PIN:
        return
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Valid role PIN is required.")


def validate_phone(phone: Optional[str]) -> None:
    if phone is None or phone.strip() == "":
        return
    value = phone.strip()
    if not re.fullmatch(r"\+?998\d{9}", value):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Phone number must be empty or in +998... format.")


def validate_lat_lng(lat: float, lng: float) -> None:
    if not (-90 <= lat <= 90):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Latitude must be between -90 and 90.")
    if not (-180 <= lng <= 180):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Longitude must be between -180 and 180.")


def next_display_no(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(MAX(display_no), 0) AS max_no FROM calls").fetchone()
    return int(row["max_no"]) + 1


def get_call_by_id(conn: sqlite3.Connection, call_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found.")
    return row


def get_call_by_token(conn: sqlite3.Connection, token: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM calls WHERE token = ?", (token,)).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found.")
    return row


def reverse_geocode(lat: float, lng: float) -> str:
    url = "https://nominatim.openstreetmap.org/reverse"
    params = {"lat": str(lat), "lon": str(lng), "format": "jsonv2"}
    contact = os.getenv("NOMINATIM_CONTACT", "").strip()
    user_agent = f"TezLink/1.0 ({contact})" if contact else "TezLink/1.0"
    try:
        response = httpx.get(url, params=params, timeout=3.0, headers={"User-Agent": user_agent})
        response.raise_for_status()
        payload = response.json()
        return payload.get("display_name") or ""
    except Exception:
        return ""


def save_reverse_geocode(call_id: int, lat: float, lng: float) -> None:
    address_label = reverse_geocode(lat, lng) or None
    conn = get_db()
    try:
        conn.execute(
            "UPDATE calls SET address_label = ? WHERE id = ? AND status != 'closed'",
            (address_label, call_id),
        )
        conn.commit()
    finally:
        conn.close()


def haversine_distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    for name, value in (("lat1", lat1), ("lng1", lng1), ("lat2", lat2), ("lng2", lng2)):
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a real number")
        try:
            float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be a real number") from exc

    validate_lat_lng(float(lat1), float(lng1))
    validate_lat_lng(float(lat2), float(lng2))

    earth_radius_m = 6_371_000
    phi1, phi2 = math.radians(float(lat1)), math.radians(float(lat2))
    delta_phi = math.radians(float(lat2) - float(lat1))
    delta_lambda = math.radians(float(lng2) - float(lng1))
    value = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    value = min(1.0, max(0.0, value))
    return int(round(earth_radius_m * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))))


@app.get("/", response_class=HTMLResponse)
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/d", response_class=HTMLResponse)
def dispatcher_view() -> FileResponse:
    return FileResponse(STATIC_DIR / "dispatcher.html")


@app.get("/b", response_class=HTMLResponse)
def brigade_view() -> FileResponse:
    return FileResponse(STATIC_DIR / "brigade.html")


@app.get("/p/{token}", response_class=HTMLResponse)
def public_token_view(token: str) -> FileResponse:
    return FileResponse(STATIC_DIR / "public.html")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.post("/api/calls")
def create_call(
    payload: CallCreateRequest,
    request: Request,
    x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin"),
) -> Dict[str, Any]:
    role_pin_required("dispatcher", x_role_pin)
    validate_phone(payload.phone)
    phone = payload.phone.strip() if payload.phone else None
    address_text = payload.address_text.strip() if payload.address_text else None

    conn = get_db()
    try:
        display_no = next_display_no(conn)
        token = secrets.token_urlsafe(24)
        now = utc_now()
        expires_at = now + timedelta(hours=1)
        cursor = conn.execute(
            """
            INSERT INTO calls (
                display_no, token, phone, address_text, address_label, status,
                brigade_id, lat, lng, accuracy, created_at, located_at, expires_at,
                driver_lat, driver_lng, driver_updated_at, route_distance_m, route_geometry
            ) VALUES (?, ?, ?, ?, NULL, 'waiting', NULL, NULL, NULL, NULL, ?, NULL, ?, NULL, NULL, NULL, NULL, NULL)
            """,
            (display_no, token, phone, address_text, fmt_dt(now), fmt_dt(expires_at)),
        )
        conn.commit()
        call_id = int(cursor.lastrowid)
    finally:
        conn.close()

    origin = request.headers.get("origin", "").rstrip("/")
    if origin:
        parsed_origin = urlsplit(origin)
        if parsed_origin.scheme not in ("http", "https") or not parsed_origin.netloc or parsed_origin.path:
            origin = ""
    if not origin:
        origin = BASE_URL.rstrip("/")
    return {"id": call_id, "display_no": display_no, "token": token, "link": f"{origin}/p/{token}"}


@app.get("/api/calls")
def list_calls(
    brigade_id: Optional[int] = Query(None),
    x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin"),
) -> list[Dict[str, Any]]:
    if brigade_id is not None:
        role_pin_required("driver", x_role_pin)
    else:
        role_pin_required("dispatcher", x_role_pin)
    conn = get_db()
    try:
        if brigade_id is not None:
            rows = conn.execute("SELECT * FROM calls WHERE brigade_id = ? ORDER BY created_at DESC", (brigade_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM calls ORDER BY created_at DESC").fetchall()
    finally:
        conn.close()
    calls = []
    for row in rows:
        call = dict(row)
        call["route_geometry"] = json.loads(call["route_geometry"]) if call["route_geometry"] else None
        calls.append(call)
    return calls


@app.post("/api/p/{token}/location")
def update_public_location(
    token: str,
    payload: LocationUpdateRequest,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    conn = get_db()
    try:
        call = get_call_by_token(conn, token)
        if call["status"] != "waiting":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This call is no longer waiting for location.")
        expires_at = parse_dt(call["expires_at"])
        if expires_at and expires_at < utc_now():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This call has expired.")
        validate_lat_lng(payload.lat, payload.lng)
        background_tasks.add_task(
            save_reverse_geocode,
            int(call["id"]),
            float(payload.lat),
            float(payload.lng),
        )
        conn.execute(
            "UPDATE calls SET lat = ?, lng = ?, accuracy = ?, address_label = NULL, status = 'located', located_at = ? WHERE id = ?",
            (payload.lat, payload.lng, payload.accuracy, fmt_dt(utc_now()), call["id"]),
        )
        conn.commit()
        row = get_call_by_id(conn, call["id"])
    finally:
        conn.close()
    return {"id": row["id"], "status": row["status"], "lat": row["lat"], "lng": row["lng"], "address_label": row["address_label"]}


@app.get("/api/p/{token}/status")
def public_status(token: str) -> Dict[str, Any]:
    conn = get_db()
    try:
        call = get_call_by_token(conn, token)
        created_at = parse_dt(call["created_at"])
        if created_at and call["status"] in ("located", "sent", "accepted", "arrived") and (utc_now() - created_at) > timedelta(hours=24):
            conn.execute("UPDATE calls SET status = 'closed' WHERE id = ?", (call["id"],))
            conn.commit()
            call = get_call_by_id(conn, call["id"])
    finally:
        conn.close()
    near = bool(call["route_distance_m"] is not None and call["route_distance_m"] < 50)
    return {
        "status": call["status"],
        "lat": call["lat"],
        "lng": call["lng"],
        "address_label": call["address_label"],
        "driver_lat": call["driver_lat"],
        "driver_lng": call["driver_lng"],
        "driver_updated_at": call["driver_updated_at"],
        "route_distance_m": call["route_distance_m"],
        "route_geometry": json.loads(call["route_geometry"]) if call["route_geometry"] else None,
        "near": near,
    }


@app.post("/api/brigades/login")
def brigade_login(payload: BrigadeLoginRequest, x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, Any]:
    role_pin_required("driver", x_role_pin)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Name is required.")
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM brigades WHERE name = ?", (name,)).fetchone()
        if row is None:
            cursor = conn.execute("INSERT INTO brigades (name, last_seen, lat, lng) VALUES (?, ?, NULL, NULL)", (name, fmt_dt(utc_now())))
            conn.commit()
            brigade_id = int(cursor.lastrowid)
        else:
            brigade_id = int(row["id"])
            conn.execute("UPDATE brigades SET last_seen = ? WHERE id = ?", (fmt_dt(utc_now()), brigade_id))
            conn.commit()
    finally:
        conn.close()
    return {"brigade_id": brigade_id}


@app.post("/api/brigades/auth")
def brigade_auth(x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, bool]:
    role_pin_required("driver", x_role_pin)
    return {"authenticated": True}


@app.post("/api/brigades/{brigade_id}/ping")
def brigade_ping(brigade_id: int, payload: BrigadePingRequest, x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, Any]:
    role_pin_required("driver", x_role_pin)
    validate_lat_lng(payload.lat, payload.lng)
    conn = get_db()
    try:
        row = conn.execute("SELECT id FROM brigades WHERE id = ?", (brigade_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brigade not found.")
        conn.execute(
            "UPDATE brigades SET last_seen = ?, lat = ?, lng = ? WHERE id = ?",
            (fmt_dt(utc_now()), payload.lat, payload.lng, brigade_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"brigade_id": brigade_id, "lat": payload.lat, "lng": payload.lng}


@app.get("/api/brigades")
def list_brigades(x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> list[Dict[str, Any]]:
    role_pin_required("dispatcher", x_role_pin)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM brigades WHERE last_seen IS NOT NULL AND datetime(last_seen) >= datetime('now', '-30 seconds') ORDER BY last_seen DESC"
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


@app.post("/api/calls/{call_id}/dispatch")
def dispatch_call(call_id: int, payload: BrigadeDispatchRequest, x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, Any]:
    role_pin_required("dispatcher", x_role_pin)
    conn = get_db()
    try:
        call = get_call_by_id(conn, call_id)
        if call["status"] != "located":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only located calls can be dispatched.")
        brigade_row = conn.execute("SELECT id FROM brigades WHERE id = ?", (payload.brigade_id,)).fetchone()
        if brigade_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brigade not found.")
        conn.execute("UPDATE calls SET brigade_id = ?, status = 'sent' WHERE id = ?", (payload.brigade_id, call_id))
        conn.commit()
        row = get_call_by_id(conn, call_id)
    finally:
        conn.close()
    return {"id": row["id"], "status": row["status"], "brigade_id": row["brigade_id"]}


@app.post("/api/calls/{call_id}/accept")
def accept_call(call_id: int, x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, Any]:
    role_pin_required("driver", x_role_pin)
    conn = get_db()
    try:
        call = get_call_by_id(conn, call_id)
        if call["status"] != "sent":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only sent calls can be accepted.")
        conn.execute("UPDATE calls SET status = 'accepted' WHERE id = ?", (call_id,))
        conn.commit()
        row = get_call_by_id(conn, call_id)
    finally:
        conn.close()
    return {"id": row["id"], "status": row["status"]}


@app.post("/api/calls/{call_id}/driver-location")
def update_driver_location(call_id: int, payload: BrigadePingRequest, x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, Any]:
    role_pin_required("driver", x_role_pin)
    validate_lat_lng(payload.lat, payload.lng)
    conn = get_db()
    try:
        call = get_call_by_id(conn, call_id)
        if call["status"] not in ("accepted", "arrived"):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Driver location can only be updated for accepted or arrived calls.")
        route_summary = {"distance_m": None, "geometry": None}
        route_state = conn.execute(
            "SELECT calculated_at, driver_lat, driver_lng FROM route_state WHERE call_id = ?",
            (call_id,),
        ).fetchone()
        should_recalculate = route_state is None
        if route_state is not None:
            calculated_at = parse_dt(route_state["calculated_at"])
            elapsed = utc_now() - calculated_at if calculated_at else timedelta.max
            moved_m = haversine_distance_m(
                float(route_state["driver_lat"]),
                float(route_state["driver_lng"]),
                payload.lat,
                payload.lng,
            )
            should_recalculate = elapsed.total_seconds() >= 10 or moved_m > 30
        if should_recalculate and call["lat"] is not None and call["lng"] is not None:
            route_summary = get_route((payload.lat, payload.lng), (float(call["lat"]), float(call["lng"])))
            conn.execute(
                """
                INSERT INTO route_state (call_id, calculated_at, driver_lat, driver_lng)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(call_id) DO UPDATE SET
                    calculated_at = excluded.calculated_at,
                    driver_lat = excluded.driver_lat,
                    driver_lng = excluded.driver_lng
                """,
                (call_id, fmt_dt(utc_now()), payload.lat, payload.lng),
            )
        distance_m = route_summary.get("distance_m")
        if should_recalculate and call["lat"] is not None and call["lng"] is not None and distance_m is None:
            distance_m = haversine_distance_m(
                payload.lat,
                payload.lng,
                float(call["lat"]),
                float(call["lng"]),
            )
        conn.execute(
            "UPDATE calls SET driver_lat = ?, driver_lng = ?, driver_updated_at = ?, route_distance_m = COALESCE(?, route_distance_m), route_geometry = COALESCE(?, route_geometry) WHERE id = ?",
            (
                payload.lat,
                payload.lng,
                fmt_dt(utc_now()),
                distance_m,
                json.dumps(route_summary.get("geometry")) if route_summary.get("geometry") is not None else None,
                call_id,
            ),
        )
        conn.commit()
        row = get_call_by_id(conn, call_id)
    finally:
        conn.close()
    return {
        "id": row["id"],
        "driver_lat": row["driver_lat"],
        "driver_lng": row["driver_lng"],
        "driver_updated_at": row["driver_updated_at"],
        "route_distance_m": row["route_distance_m"],
        "route_geometry": json.loads(row["route_geometry"]) if row["route_geometry"] else None,
    }


@app.post("/api/calls/{call_id}/arrive")
def arrive_call(call_id: int, x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, Any]:
    role_pin_required("driver", x_role_pin)
    conn = get_db()
    try:
        call = get_call_by_id(conn, call_id)
        if call["status"] != "accepted":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only accepted calls can be marked as arrived.")
        conn.execute("UPDATE calls SET status = 'arrived' WHERE id = ?", (call_id,))
        conn.commit()
        row = get_call_by_id(conn, call_id)
    finally:
        conn.close()
    return {"id": row["id"], "status": row["status"]}


@app.post("/api/calls/{call_id}/close")
def close_call(call_id: int, x_role_pin: Optional[str] = Header(None, alias="X-Role-Pin")) -> Dict[str, Any]:
    any_role_pin_required(x_role_pin)
    conn = get_db()
    try:
        call = get_call_by_id(conn, call_id)
        if call["status"] == "closed":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Call is already closed.")
        conn.execute(
            """
            UPDATE calls SET status = 'closed', lat = NULL, lng = NULL, accuracy = NULL,
                phone = NULL, address_label = NULL, address_text = NULL,
                driver_lat = NULL, driver_lng = NULL, driver_updated_at = NULL,
                route_distance_m = NULL, route_geometry = NULL
            WHERE id = ?
            """,
            (call_id,),
        )
        conn.execute("DELETE FROM route_state WHERE call_id = ?", (call_id,))
        conn.commit()
        row = get_call_by_id(conn, call_id)
    finally:
        conn.close()
    return {"id": row["id"], "status": row["status"]}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
