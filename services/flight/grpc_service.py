import logging
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path
from uuid import uuid4

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
GENERATED_DIR = ROOT / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

from generated import flight_pb2, flight_pb2_grpc
from services.flight.cache import FlightCache
from services.flight.models import Flight, FlightStatus, ReservationStatus, SeatReservation


logger = logging.getLogger("flight.grpc")


STATUS_TO_PROTO = {
    FlightStatus.SCHEDULED: flight_pb2.FLIGHT_STATUS_SCHEDULED,
    FlightStatus.DEPARTED: flight_pb2.FLIGHT_STATUS_DEPARTED,
    FlightStatus.CANCELLED: flight_pb2.FLIGHT_STATUS_CANCELLED,
    FlightStatus.COMPLETED: flight_pb2.FLIGHT_STATUS_COMPLETED,
}

RESERVATION_STATUS_TO_PROTO = {
    ReservationStatus.ACTIVE: flight_pb2.RESERVATION_STATUS_ACTIVE,
    ReservationStatus.RELEASED: flight_pb2.RESERVATION_STATUS_RELEASED,
    ReservationStatus.EXPIRED: flight_pb2.RESERVATION_STATUS_EXPIRED,
}


def to_timestamp(value: datetime | date) -> Timestamp:
    timestamp = Timestamp()
    if isinstance(value, date) and not isinstance(value, datetime):
        value = datetime.combine(value, time.min, tzinfo=timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    timestamp.FromDatetime(value.astimezone(timezone.utc))
    return timestamp


def to_proto_flight(flight: Flight | dict) -> flight_pb2.Flight:
    if isinstance(flight, dict):
        status_value = STATUS_TO_PROTO[FlightStatus(flight["status"])]
        return flight_pb2.Flight(
            id=flight["id"],
            flight_number=flight["flight_number"],
            airline_code=flight["airline_code"],
            airline_name=flight["airline_name"],
            origin_airport_code=flight["origin_airport_code"],
            destination_airport_code=flight["destination_airport_code"],
            departure_time=to_timestamp(flight["departure_time"]),
            arrival_time=to_timestamp(flight["arrival_time"]),
            departure_date=to_timestamp(flight["departure_date"]),
            total_seats=flight["total_seats"],
            available_seats=flight["available_seats"],
            price_amount=flight["price_amount"],
            price_currency=flight["price_currency"],
            status=status_value,
        )
    return flight_pb2.Flight(
        id=flight.id,
        flight_number=flight.flight_number,
        airline_code=flight.airline_code,
        airline_name=flight.airline_name,
        origin_airport_code=flight.origin_airport_code,
        destination_airport_code=flight.destination_airport_code,
        departure_time=to_timestamp(flight.departure_time),
        arrival_time=to_timestamp(flight.arrival_time),
        departure_date=to_timestamp(flight.departure_date),
        total_seats=flight.total_seats,
        available_seats=flight.available_seats,
        price_amount=flight.price_amount,
        price_currency=flight.price_currency,
        status=STATUS_TO_PROTO[flight.status],
    )


class FlightService(flight_pb2_grpc.FlightServiceServicer):
    def __init__(self, session_factory: sessionmaker, cache: FlightCache):
        self.session_factory = session_factory
        self.cache = cache

    def SearchFlights(self, request, context):
        departure_date = None
        if request.HasField("departure_date"):
            departure_date = request.departure_date.ToDatetime(tzinfo=timezone.utc).date()
        cached = self.cache.get_search_results(
            request.origin_airport_code,
            request.destination_airport_code,
            departure_date.isoformat() if departure_date else None,
        )
        if cached is not None:
            return flight_pb2.SearchFlightsResponse(
                flights=[to_proto_flight(item) for item in cached]
            )
        with self.session_factory() as session:
            query = select(Flight).where(
                Flight.origin_airport_code == request.origin_airport_code,
                Flight.destination_airport_code == request.destination_airport_code,
                Flight.status == FlightStatus.SCHEDULED,
            )
            if departure_date:
                query = query.where(Flight.departure_date == departure_date)
            flights = list(session.scalars(query.order_by(Flight.departure_time)).all())
            self.cache.set_search_results(
                request.origin_airport_code,
                request.destination_airport_code,
                departure_date.isoformat() if departure_date else None,
                flights,
            )
            return flight_pb2.SearchFlightsResponse(
                flights=[to_proto_flight(flight) for flight in flights]
            )

    def GetFlight(self, request, context):
        cached = self.cache.get_flight(request.flight_id)
        if cached is not None:
            return flight_pb2.GetFlightResponse(flight=to_proto_flight(cached))
        with self.session_factory() as session:
            flight = session.get(Flight, request.flight_id)
            if flight is None:
                context.abort(grpc.StatusCode.NOT_FOUND, "flight not found")
            self.cache.set_flight(flight)
            return flight_pb2.GetFlightResponse(flight=to_proto_flight(flight))

    def ReserveSeats(self, request, context):
        if request.seat_count <= 0:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "seat_count must be positive")
        with self.session_factory() as session:
            with session.begin():
                existing = session.scalar(
                    select(SeatReservation).where(SeatReservation.booking_id == request.booking_id)
                )
                if existing is not None:
                    if (
                        existing.flight_id == request.flight_id
                        and existing.seat_count == request.seat_count
                        and existing.status == ReservationStatus.ACTIVE
                    ):
                        flight = session.get(Flight, existing.flight_id)
                        return flight_pb2.ReserveSeatsResponse(
                            reservation_id=existing.id,
                            booking_id=existing.booking_id,
                            status=RESERVATION_STATUS_TO_PROTO[existing.status],
                            reserved_seats=existing.seat_count,
                            remaining_seats=flight.available_seats,
                        )
                    context.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        "booking_id already used with different reservation",
                    )
                flight = session.scalar(
                    select(Flight)
                    .where(Flight.id == request.flight_id)
                    .with_for_update()
                )
                if flight is None:
                    context.abort(grpc.StatusCode.NOT_FOUND, "flight not found")
                if flight.status != FlightStatus.SCHEDULED:
                    context.abort(grpc.StatusCode.FAILED_PRECONDITION, "flight is not available")
                if flight.available_seats < request.seat_count:
                    context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "not enough seats")
                flight.available_seats -= request.seat_count
                reservation = SeatReservation(
                    id=str(uuid4()),
                    flight_id=flight.id,
                    booking_id=request.booking_id,
                    seat_count=request.seat_count,
                    status=ReservationStatus.ACTIVE,
                )
                session.add(reservation)
            self.cache.invalidate(request.flight_id)
            return flight_pb2.ReserveSeatsResponse(
                reservation_id=reservation.id,
                booking_id=reservation.booking_id,
                status=RESERVATION_STATUS_TO_PROTO[reservation.status],
                reserved_seats=reservation.seat_count,
                remaining_seats=flight.available_seats,
            )

    def ReleaseReservation(self, request, context):
        with self.session_factory() as session:
            with session.begin():
                reservation = session.scalar(
                    select(SeatReservation)
                    .where(SeatReservation.booking_id == request.booking_id)
                    .with_for_update()
                )
                if reservation is None:
                    context.abort(grpc.StatusCode.NOT_FOUND, "reservation not found")
                flight = session.scalar(
                    select(Flight)
                    .where(Flight.id == reservation.flight_id)
                    .with_for_update()
                )
                if flight is None:
                    context.abort(grpc.StatusCode.NOT_FOUND, "flight not found")
                if reservation.status == ReservationStatus.ACTIVE:
                    flight.available_seats += reservation.seat_count
                    reservation.status = ReservationStatus.RELEASED
                    reservation.released_at = datetime.now(timezone.utc)
                remaining_seats = flight.available_seats
            self.cache.invalidate(flight.id)
            return flight_pb2.ReleaseReservationResponse(
                reservation_id=reservation.id,
                booking_id=reservation.booking_id,
                status=RESERVATION_STATUS_TO_PROTO[reservation.status],
                released_seats=reservation.seat_count,
                remaining_seats=remaining_seats,
            )
