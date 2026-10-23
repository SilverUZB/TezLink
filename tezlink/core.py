from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, radians, sin, sqrt
from typing import Iterable, List, Sequence


@dataclass(frozen=True)
class Location:
    latitude: float
    longitude: float
    label: str = ""

    def __post_init__(self) -> None:
        for name, value in (("latitude", self.latitude), ("longitude", self.longitude)):
            if isinstance(value, bool):
                raise ValueError(f"{name} must be a real number")
            try:
                converted = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{name} must be a real number") from exc
            if name == "latitude":
                object.__setattr__(self, "latitude", converted)
            else:
                object.__setattr__(self, "longitude", converted)

        if not -90 <= self.latitude <= 90:
            raise ValueError("latitude must be between -90 and 90 degrees")
        if not -180 <= self.longitude <= 180:
            raise ValueError("longitude must be between -180 and 180 degrees")

    @classmethod
    def from_tuple(cls, value: Sequence[float], label: str = "") -> "Location":
        if len(value) != 2:
            raise ValueError("Location tuple must contain exactly 2 values: latitude, longitude")
        return cls(latitude=float(value[0]), longitude=float(value[1]), label=label)


@dataclass(frozen=True)
class Facility:
    name: str
    location: Location
    phone: str = "103"
    capacity: int = 1


def calculate_distance_km(start: Location, end: Location) -> float:
    """Return the great-circle distance in kilometers between two points."""
    lat1, lon1 = map(radians, (start.latitude, start.longitude))
    lat2, lon2 = map(radians, (end.latitude, end.longitude))

    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))
    return 6371.0 * c


def estimate_travel_time(origin: Location, destination: Location, average_speed_kmh: float = 35.0) -> float:
    """Estimate travel time in minutes for a route between two points."""
    if average_speed_kmh <= 0:
        raise ValueError("average_speed_kmh must be positive")
    distance_km = calculate_distance_km(origin, destination)
    return (distance_km / average_speed_kmh) * 60.0


def find_nearest_facility(origin: Location, facilities: Iterable[Facility]) -> Facility:
    """Return the closest facility to a location."""
    facilities = list(facilities)
    if not facilities:
        raise ValueError("facilities must not be empty")
    return min(facilities, key=lambda facility: calculate_distance_km(origin, facility.location))


class EmergencyDispatchPlanner:
    """Simple planner for locating the nearest emergency-response facility."""

    def __init__(self, facilities: Iterable[Facility] | None = None, average_speed_kmh: float = 35.0):
        if average_speed_kmh <= 0:
            raise ValueError("average_speed_kmh must be positive")
        self.average_speed_kmh = float(average_speed_kmh)
        self.facilities: List[Facility] = list(facilities or [])

    def add_facility(self, facility: Facility) -> None:
        if not isinstance(facility, Facility):
            raise TypeError("facility must be a Facility instance")
        self.facilities.append(facility)

    def nearest_for(self, origin: Location) -> Facility:
        return find_nearest_facility(origin, self.facilities)

    def locate(self, origin: Location) -> dict:
        return self.plan_dispatch(origin)

    def plan_dispatch(self, origin: Location) -> dict:
        if not self.facilities:
            raise ValueError("No facilities registered")
        nearest = self.nearest_for(origin)
        distance_km = calculate_distance_km(origin, nearest.location)
        eta_minutes = estimate_travel_time(origin, nearest.location, self.average_speed_kmh)
        return {
            "origin": origin,
            "facility": nearest,
            "distance_km": round(distance_km, 2),
            "eta_minutes": round(eta_minutes, 2),
            "phone": nearest.phone,
        }


class SmsLocator(EmergencyDispatchPlanner):
    """Backward-compatible alias for SMS-based location dispatch."""


class TezLink(EmergencyDispatchPlanner):
    """Public project name for the emergency routing service."""


def plan_ambulance_dispatch(
    origin: Location,
    facilities: Iterable[Facility],
    average_speed_kmh: float = 35.0,
) -> dict:
    """Convenience wrapper around the dispatch planner."""
    planner = EmergencyDispatchPlanner(facilities=facilities, average_speed_kmh=average_speed_kmh)
    return planner.plan_dispatch(origin)


def sms_locator(origin: Location, facilities: Iterable[Facility], average_speed_kmh: float = 35.0) -> dict:
    """Represents a simple SMS-driven locator for emergency services."""
    return plan_ambulance_dispatch(origin, facilities, average_speed_kmh=average_speed_kmh)
