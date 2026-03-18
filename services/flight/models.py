import enum

from sqlalchemy import BigInteger, Date, DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.flight.db import Base


class FlightStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"
    DEPARTED = "DEPARTED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class ReservationStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    RELEASED = "RELEASED"
    EXPIRED = "EXPIRED"


class Flight(Base):
    __tablename__ = "flights"
    __table_args__ = (
        UniqueConstraint("flight_number", "departure_date", name="uq_flights_number_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    flight_number: Mapped[str] = mapped_column(String(20), nullable=False)
    airline_code: Mapped[str] = mapped_column(String(10), nullable=False)
    airline_name: Mapped[str] = mapped_column(String(120), nullable=False)
    origin_airport_code: Mapped[str] = mapped_column(String(3), nullable=False, index=True)
    destination_airport_code: Mapped[str] = mapped_column(String(3), nullable=False, index=True)
    departure_date: Mapped[object] = mapped_column(Date, nullable=False, index=True)
    departure_time: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    arrival_time: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    total_seats: Mapped[int] = mapped_column(Integer, nullable=False)
    available_seats: Mapped[int] = mapped_column(Integer, nullable=False)
    price_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    price_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="RUB")
    status: Mapped[FlightStatus] = mapped_column(
        Enum(FlightStatus, name="flight_status"),
        nullable=False,
        default=FlightStatus.SCHEDULED,
    )
    created_at: Mapped[object] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[object] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    reservations: Mapped[list["SeatReservation"]] = relationship(back_populates="flight")


class SeatReservation(Base):
    __tablename__ = "seat_reservations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    flight_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("flights.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    booking_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    seat_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[ReservationStatus] = mapped_column(
        Enum(ReservationStatus, name="reservation_status"),
        nullable=False,
        default=ReservationStatus.ACTIVE,
    )
    created_at: Mapped[object] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[object] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    released_at: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)

    flight: Mapped[Flight] = relationship(back_populates="reservations")
