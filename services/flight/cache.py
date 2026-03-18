import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone

from redis.sentinel import MasterNotFoundError, Sentinel

from services.flight.models import Flight


logger = logging.getLogger("flight.cache")


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def serialize_flight(flight: Flight) -> dict:
    return {
        "id": flight.id,
        "flight_number": flight.flight_number,
        "airline_code": flight.airline_code,
        "airline_name": flight.airline_name,
        "origin_airport_code": flight.origin_airport_code,
        "destination_airport_code": flight.destination_airport_code,
        "departure_time": _ensure_utc(flight.departure_time).isoformat(),
        "arrival_time": _ensure_utc(flight.arrival_time).isoformat(),
        "departure_date": flight.departure_date.isoformat(),
        "total_seats": flight.total_seats,
        "available_seats": flight.available_seats,
        "price_amount": flight.price_amount,
        "price_currency": flight.price_currency,
        "status": flight.status.value,
    }


def deserialize_flight(payload: dict) -> dict:
    payload = dict(payload)
    payload["departure_time"] = datetime.fromisoformat(payload["departure_time"])
    payload["arrival_time"] = datetime.fromisoformat(payload["arrival_time"])
    payload["departure_date"] = date.fromisoformat(payload["departure_date"])
    return payload


@dataclass
class FlightCache:
    sentinel_nodes: list[tuple[str, int]]
    master_name: str
    password: str
    ttl_seconds: int

    def _client(self):
        sentinel = Sentinel(self.sentinel_nodes, socket_timeout=1, password=self.password)
        return sentinel.master_for(
            self.master_name,
            password=self.password,
            decode_responses=True,
        )

    def get_flight(self, flight_id: str) -> dict | None:
        key = f"flight:{flight_id}"
        try:
            payload = self._client().get(key)
            if payload is None:
                logger.info("cache miss key=%s", key)
                return None
            logger.info("cache hit key=%s", key)
            return deserialize_flight(json.loads(payload))
        except (MasterNotFoundError, OSError, TimeoutError) as exc:
            logger.warning("cache unavailable on get_flight: %s", exc)
            return None

    def set_flight(self, flight: Flight) -> None:
        key = f"flight:{flight.id}"
        payload = json.dumps(serialize_flight(flight))
        try:
            self._client().setex(key, self.ttl_seconds, payload)
        except (MasterNotFoundError, OSError, TimeoutError) as exc:
            logger.warning("cache unavailable on set_flight: %s", exc)

    def get_search_results(self, origin: str, destination: str, departure_date: str | None) -> list[dict] | None:
        date_part = departure_date or "any"
        key = f"search:{origin}:{destination}:{date_part}"
        try:
            payload = self._client().get(key)
            if payload is None:
                logger.info("cache miss key=%s", key)
                return None
            logger.info("cache hit key=%s", key)
            return [deserialize_flight(item) for item in json.loads(payload)]
        except (MasterNotFoundError, OSError, TimeoutError) as exc:
            logger.warning("cache unavailable on get_search_results: %s", exc)
            return None

    def set_search_results(self, origin: str, destination: str, departure_date: str | None, flights: list[Flight]) -> None:
        date_part = departure_date or "any"
        key = f"search:{origin}:{destination}:{date_part}"
        payload = json.dumps([serialize_flight(flight) for flight in flights])
        try:
            self._client().setex(key, self.ttl_seconds, payload)
        except (MasterNotFoundError, OSError, TimeoutError) as exc:
            logger.warning("cache unavailable on set_search_results: %s", exc)

    def invalidate(self, flight_id: str) -> None:
        try:
            client = self._client()
            client.delete(f"flight:{flight_id}")
            keys = list(client.scan_iter("search:*"))
            if keys:
                client.delete(*keys)
        except (MasterNotFoundError, OSError, TimeoutError) as exc:
            logger.warning("cache unavailable on invalidate: %s", exc)
