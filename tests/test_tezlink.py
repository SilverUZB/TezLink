from tezlink import Facility, Location, calculate_distance_km, estimate_travel_time, find_nearest_facility, plan_ambulance_dispatch


def test_distance_and_eta():
    a = Location(41.311081, 69.240562)
    b = Location(41.314216, 69.249812)

    distance = calculate_distance_km(a, b)
    eta = estimate_travel_time(a, b, average_speed_kmh=30)

    assert distance > 0
    assert eta > 0


def test_find_nearest_facility():
    origin = Location(41.311081, 69.240562)
    facilities = [
        Facility("Clinic East", Location(41.318000, 69.260000), phone="104"),
        Facility("Emergency Center", Location(41.312500, 69.242000), phone="103"),
    ]

    nearest = find_nearest_facility(origin, facilities)
    assert nearest.name == "Emergency Center"


def test_plan_dispatch():
    origin = Location(41.311081, 69.240562)
    facilities = [
        Facility("Emergency Center", Location(41.312500, 69.242000), phone="103"),
        Facility("Regional Hospital", Location(41.350000, 69.300000), phone="104"),
    ]

    result = plan_ambulance_dispatch(origin, facilities, average_speed_kmh=40)
    assert result["facility"].name == "Emergency Center"
    assert result["phone"] == "103"
    assert result["distance_km"] >= 0
    assert result["eta_minutes"] >= 0
