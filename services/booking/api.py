from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from services.booking.grpc_client import CircuitOpenError, FlightGateway, ServiceClientError
from services.booking.models import Booking, BookingStatus
from services.booking.schemas import BookingResponse, CreateBookingRequest


def build_router(session_factory: sessionmaker, flight_gateway: FlightGateway) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    def health():
        return {"status": "ok"}

    @router.get("/flights")
    def search_flights(
        origin: str = Query(min_length=3, max_length=3),
        destination: str = Query(min_length=3, max_length=3),
        date: str | None = None,
    ):
        try:
            parsed_date = datetime.fromisoformat(f"{date}T00:00:00+00:00") if date else None
            return [
                flight.model_dump(mode="json")
                for flight in flight_gateway.search_flights(origin, destination, parsed_date)
            ]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="date must be YYYY-MM-DD") from exc
        except CircuitOpenError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except ServiceClientError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @router.get("/flights/{flight_id}")
    def get_flight(flight_id: str):
        try:
            return flight_gateway.get_flight(flight_id).model_dump(mode="json")
        except CircuitOpenError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except ServiceClientError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @router.post("/bookings", response_model=BookingResponse, status_code=201)
    def create_booking(payload: CreateBookingRequest):
        booking_id = str(uuid4())
        try:
            flight = flight_gateway.get_flight(payload.flight_id)
            flight_gateway.reserve_seats(payload.flight_id, booking_id, payload.seat_count)
        except CircuitOpenError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except ServiceClientError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        total_price = payload.seat_count * flight.price_amount
        booking = Booking(
            id=booking_id,
            user_id=payload.user_id,
            flight_id=payload.flight_id,
            passenger_name=payload.passenger_name,
            passenger_email=str(payload.passenger_email),
            seat_count=payload.seat_count,
            total_price=total_price,
            currency=flight.price_currency,
            status=BookingStatus.CONFIRMED,
        )
        with session_factory() as session:
            try:
                with session.begin():
                    session.add(booking)
            except Exception as exc:
                try:
                    flight_gateway.release_reservation(booking_id)
                except Exception:
                    pass
                raise HTTPException(status_code=500, detail=f"failed to create booking: {exc}") from exc
        return BookingResponse.model_validate(booking)

    @router.get("/bookings/{booking_id}", response_model=BookingResponse)
    def get_booking(booking_id: str):
        with session_factory() as session:
            booking = session.get(Booking, booking_id)
            if booking is None:
                raise HTTPException(status_code=404, detail="booking not found")
            return BookingResponse.model_validate(booking)

    @router.post("/bookings/{booking_id}/cancel", response_model=BookingResponse)
    def cancel_booking(booking_id: str):
        with session_factory() as session:
            with session.begin():
                booking = session.get(Booking, booking_id)
                if booking is None:
                    raise HTTPException(status_code=404, detail="booking not found")
                if booking.status != BookingStatus.CONFIRMED:
                    raise HTTPException(status_code=409, detail="booking already cancelled")
                try:
                    flight_gateway.release_reservation(booking.id)
                except CircuitOpenError as exc:
                    raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
                except ServiceClientError as exc:
                    raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
                booking.status = BookingStatus.CANCELLED
            session.refresh(booking)
            return BookingResponse.model_validate(booking)

    @router.get("/bookings", response_model=list[BookingResponse])
    def list_bookings(user_id: str = Query(min_length=1, max_length=64)):
        with session_factory() as session:
            bookings = list(
                session.scalars(
                    select(Booking).where(Booking.user_id == user_id).order_by(Booking.created_at.desc())
                ).all()
            )
            return [BookingResponse.model_validate(booking) for booking in bookings]

    return router
