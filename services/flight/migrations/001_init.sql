CREATE TYPE flight_status AS ENUM ('SCHEDULED', 'DEPARTED', 'CANCELLED', 'COMPLETED');
CREATE TYPE reservation_status AS ENUM ('ACTIVE', 'RELEASED', 'EXPIRED');

CREATE TABLE flights (
    id VARCHAR(36) PRIMARY KEY,
    flight_number VARCHAR(20) NOT NULL,
    airline_code VARCHAR(10) NOT NULL,
    airline_name VARCHAR(120) NOT NULL,
    origin_airport_code VARCHAR(3) NOT NULL,
    destination_airport_code VARCHAR(3) NOT NULL,
    departure_date DATE NOT NULL,
    departure_time TIMESTAMPTZ NOT NULL,
    arrival_time TIMESTAMPTZ NOT NULL,
    total_seats INTEGER NOT NULL CHECK (total_seats > 0),
    available_seats INTEGER NOT NULL CHECK (available_seats >= 0),
    price_amount BIGINT NOT NULL CHECK (price_amount > 0),
    price_currency VARCHAR(3) NOT NULL DEFAULT 'RUB',
    status flight_status NOT NULL DEFAULT 'SCHEDULED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_flights_number_date UNIQUE (flight_number, departure_date),
    CONSTRAINT chk_flights_available_seats CHECK (available_seats <= total_seats)
);

CREATE INDEX ix_flights_route_date ON flights (origin_airport_code, destination_airport_code, departure_date);
CREATE INDEX ix_flights_status ON flights (status);

CREATE TABLE seat_reservations (
    id VARCHAR(36) PRIMARY KEY,
    flight_id VARCHAR(36) NOT NULL REFERENCES flights(id) ON DELETE CASCADE,
    booking_id VARCHAR(36) NOT NULL UNIQUE,
    seat_count INTEGER NOT NULL CHECK (seat_count > 0),
    status reservation_status NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    released_at TIMESTAMPTZ NULL
);

CREATE INDEX ix_seat_reservations_flight_id ON seat_reservations (flight_id);
CREATE INDEX ix_seat_reservations_status ON seat_reservations (status);
