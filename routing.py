from __future__ import annotations

import json
from typing import Any, Dict, Tuple

import httpx


OSRM_BASE = "https://router.project-osrm.org/route/v1/driving"


def _validate_coordinates(lat: float, lng: float) -> None:
    if not (-90 <= float(lat) <= 90):
        raise ValueError("Latitude must be between -90 and 90.")
    if not (-180 <= float(lng) <= 180):
        raise ValueError("Longitude must be between -180 and 180.")


def get_route(from_point: Tuple[float, float], to_point: Tuple[float, float]) -> Dict[str, Any]:
    """Return OSRM route summary; if unavailable, return empty values."""
    lat1, lng1 = from_point
    lat2, lng2 = to_point
    _validate_coordinates(lat1, lng1)
    _validate_coordinates(lat2, lng2)

    url = (
        f"{OSRM_BASE}/{lng1},{lat1};{lng2},{lat2}?overview=full&geometries=geojson"
    )
    try:
        response = httpx.get(url, timeout=5.0, headers={"User-Agent": "TezLink/1.0"})
        response.raise_for_status()
        payload = response.json()
        routes = payload.get("routes") or []
        if not routes:
            return {"distance_m": None, "geometry": None}
        route = routes[0]
        geometry = route.get("geometry")
        distance_m = route.get("distance")
        return {"distance_m": int(distance_m) if distance_m is not None else None, "geometry": geometry}
    except Exception:
        return {"distance_m": None, "geometry": None}
