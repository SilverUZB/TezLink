import os
import sqlite3
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from tezlink import Location, calculate_distance_km, estimate_travel_time

app = Flask(__name__)
app.config["SECRET_KEY"] = "tezlink-demo-secret"
app.config["DATABASE"] = os.path.join(app.root_path, "data", "tezlink.db")


def get_db():
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('dispatcher','driver'))
        );

        CREATE TABLE IF NOT EXISTS facilities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            phone TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS rides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_name TEXT NOT NULL,
            pickup_lat REAL NOT NULL,
            pickup_lon REAL NOT NULL,
            dropoff_lat REAL NOT NULL,
            dropoff_lon REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'new',
            priority TEXT NOT NULL DEFAULT 'normal',
            assigned_driver_id INTEGER,
            created_by INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (assigned_driver_id) REFERENCES users(id),
            FOREIGN KEY (created_by) REFERENCES users(id)
        );
        """
    )

    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            [
                ("dispatcher", generate_password_hash("admin123"), "dispatcher"),
                ("driver1", generate_password_hash("driver123"), "driver"),
                ("driver2", generate_password_hash("driver456"), "driver"),
            ],
        )

    if conn.execute("SELECT COUNT(*) FROM facilities").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO facilities (name, address, latitude, longitude, phone) VALUES (?, ?, ?, ?, ?)",
            [
                ("Emergency Center 1", "Toshkent, Yunusobod", 41.3596, 69.2871, "103"),
                ("City Hospital", "Toshkent, Chilonzor", 41.2641, 69.1907, "104"),
                ("Rapid Response Unit", "Toshkent, Mirobod", 41.3329, 69.2730, "112"),
            ],
        )

    if conn.execute("SELECT COUNT(*) FROM rides").fetchone()[0] == 0:
        dispatcher_id = conn.execute("SELECT id FROM users WHERE username = 'dispatcher'").fetchone()[0]
        driver_id = conn.execute("SELECT id FROM users WHERE username = 'driver1'").fetchone()[0]
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO rides (
                patient_name, pickup_lat, pickup_lon, dropoff_lat, dropoff_lon,
                status, priority, assigned_driver_id, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Azizbek",
                41.3512,
                69.2768,
                41.3127,
                69.2480,
                "assigned",
                "urgent",
                driver_id,
                dispatcher_id,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO rides (
                patient_name, pickup_lat, pickup_lon, dropoff_lat, dropoff_lon,
                status, priority, assigned_driver_id, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Nodira",
                41.3150,
                69.2100,
                41.2920,
                69.2400,
                "pending",
                "normal",
                None,
                dispatcher_id,
                now,
            ),
        )
    conn.commit()
    conn.close()


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            user = get_user_by_id(session["user_id"])
            if role and user["role"] != role:
                flash("Bu sahifaga kirish uchun kerakli rolga ega bo'lishingiz shart.")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)

        return wrapped

    return decorator


def get_user_by_id(user_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_username(username):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_driver_options():
    conn = get_db()
    rows = conn.execute("SELECT id, username FROM users WHERE role = 'driver' ORDER BY username").fetchall()
    conn.close()
    return rows


def nearest_facility_for(lat, lon):
    conn = get_db()
    rows = conn.execute("SELECT * FROM facilities").fetchall()
    conn.close()
    origin = Location(float(lat), float(lon))
    nearest = None
    nearest_distance = None
    for row in rows:
        facility = Location(float(row["latitude"]), float(row["longitude"]))
        distance = calculate_distance_km(origin, facility)
        if nearest is None or distance < nearest_distance:
            nearest = row
            nearest_distance = distance
    return nearest, nearest_distance


@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_user_by_username(username)
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            flash("Kirish muvaffaqiyatli bo'ldi.")
            return redirect(url_for("dashboard"))
        flash("Login yoki parol noto'g'ri.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))
    user = get_user_by_id(session["user_id"])
    conn = get_db()
    if user["role"] == "dispatcher":
        rides = conn.execute(
            """
            SELECT r.*, u.username AS driver_name
            FROM rides r
            LEFT JOIN users u ON u.id = r.assigned_driver_id
            ORDER BY r.created_at DESC
            """
        ).fetchall()
        drivers = get_driver_options()
        facilities = conn.execute("SELECT * FROM facilities ORDER BY name").fetchall()
        conn.close()
        return render_template("dispatcher.html", rides=rides, drivers=drivers, facilities=facilities)

    rides = conn.execute(
        "SELECT * FROM rides WHERE assigned_driver_id = ? ORDER BY created_at DESC",
        (user["id"],),
    ).fetchall()
    conn.close()
    return render_template("driver.html", rides=rides)


@app.route("/dispatcher/create-ride", methods=["POST"])
@login_required(role="dispatcher")
def create_ride():
    patient_name = request.form.get("patient_name", "").strip()
    pickup_lat = float(request.form.get("pickup_lat", 0))
    pickup_lon = float(request.form.get("pickup_lon", 0))
    dropoff_lat = float(request.form.get("dropoff_lat", 0))
    dropoff_lon = float(request.form.get("dropoff_lon", 0))
    priority = request.form.get("priority", "normal")
    assigned_driver_id = request.form.get("assigned_driver_id") or None

    if not patient_name:
        flash("Bemor nomini kiriting.")
        return redirect(url_for("dashboard"))

    conn = get_db()
    conn.execute(
        """
        INSERT INTO rides (
            patient_name, pickup_lat, pickup_lon, dropoff_lat, dropoff_lon,
            status, priority, assigned_driver_id, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            patient_name,
            pickup_lat,
            pickup_lon,
            dropoff_lat,
            dropoff_lon,
            "assigned" if assigned_driver_id else "pending",
            priority,
            int(assigned_driver_id) if assigned_driver_id else None,
            session["user_id"],
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )
    conn.commit()
    conn.close()
    flash("Yangi yuboruv qo'shildi.")
    return redirect(url_for("dashboard"))


@app.route("/driver/update-status/<int:ride_id>", methods=["POST"])
@login_required(role="driver")
def update_status(ride_id):
    status = request.form.get("status", "assigned")
    conn = get_db()
    conn.execute(
        "UPDATE rides SET status = ? WHERE id = ? AND assigned_driver_id = ?",
        (status, ride_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Status yangilandi.")
    return redirect(url_for("dashboard"))


@app.route("/dispatcher/assign-nearest/<int:ride_id>")
@login_required(role="dispatcher")
def assign_nearest(ride_id):
    conn = get_db()
    ride = conn.execute("SELECT * FROM rides WHERE id = ?", (ride_id,)).fetchone()
    if not ride:
        conn.close()
        flash("Yuboruv topilmadi.")
        return redirect(url_for("dashboard"))

    facilities = conn.execute("SELECT * FROM facilities").fetchall()
    origin = Location(float(ride["pickup_lat"]), float(ride["pickup_lon"]))
    nearest = min(facilities, key=lambda row: calculate_distance_km(origin, Location(float(row["latitude"]), float(row["longitude"]))))
    driver_candidates = conn.execute("SELECT id, username FROM users WHERE role = 'driver'").fetchall()
    if not driver_candidates:
        conn.close()
        flash("Mavjud haydovchi yo'q.")
        return redirect(url_for("dashboard"))
    assigned_driver_id = driver_candidates[0]["id"]
    conn.execute(
        "UPDATE rides SET assigned_driver_id = ?, status = 'assigned' WHERE id = ?",
        (assigned_driver_id, ride_id),
    )
    conn.commit()
    conn.close()
    flash(f"Yuboruv {nearest['name']} muassasasi va {driver_candidates[0]['username']} haydovchisiga tayinlandi.")
    return redirect(url_for("dashboard"))


@app.route("/dispatcher/eta/<int:ride_id>")
@login_required(role="dispatcher")
def ride_eta(ride_id):
    conn = get_db()
    ride = conn.execute("SELECT * FROM rides WHERE id = ?", (ride_id,)).fetchone()
    conn.close()
    if not ride:
        flash("Yuboruv topilmadi.")
        return redirect(url_for("dashboard"))
    facility, distance = nearest_facility_for(ride["pickup_lat"], ride["pickup_lon"])
    eta = estimate_travel_time(Location(float(ride["pickup_lat"]), float(ride["pickup_lon"])), Location(float(facility["latitude"]), float(facility["longitude"])), 35)
    flash(f"Eng yaqin muassa: {facility['name']} | masofa: {distance:.1f} km | taxminiy vaqt: {eta:.1f} daqiqa")
    return redirect(url_for("dashboard"))


init_db()


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
