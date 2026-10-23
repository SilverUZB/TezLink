import argparse
import json

from .core import Facility, Location, plan_ambulance_dispatch


def main() -> int:
    parser = argparse.ArgumentParser(description="TezLink emergency dispatcher")
    parser.add_argument("--lat", type=float, default=41.311081, help="Caller latitude")
    parser.add_argument("--lon", type=float, default=69.240562, help="Caller longitude")
    parser.add_argument("--facility-lat", type=float, default=41.312500, help="Nearest facility latitude")
    parser.add_argument("--facility-lon", type=float, default=69.242000, help="Nearest facility longitude")
    parser.add_argument("--facility-name", default="Emergency Center", help="Nearest facility name")
    parser.add_argument("--speed", type=float, default=35.0, help="Average travel speed in km/h")
    args = parser.parse_args()

    origin = Location(args.lat, args.lon, label="Caller")
    facility = Facility(args.facility_name, Location(args.facility_lat, args.facility_lon), phone="103")
    result = plan_ambulance_dispatch(origin, [facility], average_speed_kmh=args.speed)
    print(json.dumps({k: (v.__dict__ if hasattr(v, "__dict__") else v) for k, v in result.items()}, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
