from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class FlightDTO(BaseModel):
    id: str
    flight_number: str
    airline_code: str
    airline_name: str
    origin_airport_code: str
    destination_airport_code: str
    departure_time: datetime
    arrival_time: datetime
    departure_date: datetime
    total_seats: int
    available_seats: int
    price_amount: int
    price_currency: str
    status: str


class CreateBookingRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)
    flight_id: str
    passenger_name: str = Field(min_length=1, max_length=120)
    passenger_email: EmailStr
    seat_count: int = Field(gt=0, le=10)


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    flight_id: str
    passenger_name: str
    passenger_email: str
    seat_count: int
    total_price: int
    currency: str
    status: str
    created_at: datetime
    updated_at: datetime
