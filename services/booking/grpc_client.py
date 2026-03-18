import logging
import sys
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

import grpc

ROOT = Path(__file__).resolve().parents[2]
GENERATED_DIR = ROOT / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

from generated import flight_pb2, flight_pb2_grpc
from services.booking.schemas import FlightDTO


logger = logging.getLogger("booking.grpc")


class ServiceClientError(Exception):
    def __init__(self, message: str, status_code: int, grpc_code: grpc.StatusCode | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.grpc_code = grpc_code


class CircuitOpenError(ServiceClientError):
    pass


class _ClientCallDetails(grpc.ClientCallDetails):
    def __init__(self, method, timeout, metadata, credentials, wait_for_ready, compression):
        self.method = method
        self.timeout = timeout
        self.metadata = metadata
        self.credentials = credentials
        self.wait_for_ready = wait_for_ready
        self.compression = compression


class ApiKeyClientInterceptor(grpc.UnaryUnaryClientInterceptor):
    def __init__(self, api_key: str):
        self.api_key = api_key

    def intercept_unary_unary(self, continuation, client_call_details, request):
        metadata = list(client_call_details.metadata or [])
        metadata.append(("x-api-key", self.api_key))
        details = _ClientCallDetails(
            client_call_details.method,
            client_call_details.timeout,
            metadata,
            client_call_details.credentials,
            client_call_details.wait_for_ready,
            client_call_details.compression,
        )
        return continuation(details, request)


class RetryClientInterceptor(grpc.UnaryUnaryClientInterceptor):
    def __init__(self, max_attempts: int, backoff_base_ms: int):
        self.max_attempts = max_attempts
        self.backoff_base_ms = backoff_base_ms
        self.retryable_codes = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED}

    def intercept_unary_unary(self, continuation, client_call_details, request):
        last_error = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                return continuation(client_call_details, request)
            except grpc.RpcError as exc:
                last_error = exc
                if exc.code() not in self.retryable_codes or attempt >= self.max_attempts:
                    raise
                backoff = (self.backoff_base_ms / 1000) * (2 ** (attempt - 1))
                logger.warning(
                    "retrying grpc call method=%s code=%s attempt=%s backoff=%.3fs",
                    client_call_details.method,
                    exc.code(),
                    attempt,
                    backoff,
                )
                time.sleep(backoff)
        raise last_error


class CircuitBreakerClientInterceptor(grpc.UnaryUnaryClientInterceptor):
    def __init__(self, failure_threshold: int, reset_timeout_seconds: int, window_seconds: int):
        self.failure_threshold = failure_threshold
        self.reset_timeout_seconds = reset_timeout_seconds
        self.window_seconds = window_seconds
        self.state = "CLOSED"
        self.failures = deque()
        self.lock = Lock()
        self.opened_at = 0.0
        self.half_open_in_flight = False
        self.failure_codes = {
            grpc.StatusCode.UNAVAILABLE,
            grpc.StatusCode.DEADLINE_EXCEEDED,
            grpc.StatusCode.INTERNAL,
            grpc.StatusCode.UNKNOWN,
        }

    def intercept_unary_unary(self, continuation, client_call_details, request):
        with self.lock:
            now = time.monotonic()
            if self.state == "OPEN":
                if now - self.opened_at >= self.reset_timeout_seconds:
                    self.state = "HALF_OPEN"
                    self.half_open_in_flight = False
                    logger.warning("circuit transition OPEN -> HALF_OPEN")
                else:
                    raise CircuitOpenError("flight service temporarily unavailable", 503)
            if self.state == "HALF_OPEN":
                if self.half_open_in_flight:
                    raise CircuitOpenError("flight service temporarily unavailable", 503)
                self.half_open_in_flight = True
        try:
            response = continuation(client_call_details, request)
        except grpc.RpcError as exc:
            self._on_failure(exc.code())
            raise
        except Exception:
            self._on_failure(grpc.StatusCode.UNKNOWN)
            raise
        self._on_success()
        return response

    def _on_failure(self, code: grpc.StatusCode):
        with self.lock:
            now = time.monotonic()
            if self.state == "HALF_OPEN":
                self.state = "OPEN"
                self.opened_at = now
                self.half_open_in_flight = False
                logger.warning("circuit transition HALF_OPEN -> OPEN")
                return
            if code not in self.failure_codes:
                return
            self.failures.append(now)
            while self.failures and now - self.failures[0] > self.window_seconds:
                self.failures.popleft()
            if len(self.failures) >= self.failure_threshold and self.state == "CLOSED":
                self.state = "OPEN"
                self.opened_at = now
                logger.warning("circuit transition CLOSED -> OPEN")

    def _on_success(self):
        with self.lock:
            if self.state == "HALF_OPEN":
                self.state = "CLOSED"
                self.failures.clear()
                self.half_open_in_flight = False
                logger.warning("circuit transition HALF_OPEN -> CLOSED")
                return
            self.failures.clear()


@dataclass
class FlightGateway:
    stub: flight_pb2_grpc.FlightServiceStub
    timeout_seconds: float

    def search_flights(self, origin: str, destination: str, travel_date: datetime | None):
        request = flight_pb2.SearchFlightsRequest(
            origin_airport_code=origin,
            destination_airport_code=destination,
        )
        if travel_date is not None:
            request.departure_date.FromDatetime(travel_date.astimezone(timezone.utc))
        response = self._call(self.stub.SearchFlights, request)
        return [self._to_dto(flight) for flight in response.flights]

    def get_flight(self, flight_id: str) -> FlightDTO:
        response = self._call(self.stub.GetFlight, flight_pb2.GetFlightRequest(flight_id=flight_id))
        return self._to_dto(response.flight)

    def reserve_seats(self, flight_id: str, booking_id: str, seat_count: int):
        request = flight_pb2.ReserveSeatsRequest(
            flight_id=flight_id,
            booking_id=booking_id,
            seat_count=seat_count,
        )
        return self._call(self.stub.ReserveSeats, request)

    def release_reservation(self, booking_id: str):
        request = flight_pb2.ReleaseReservationRequest(booking_id=booking_id)
        return self._call(self.stub.ReleaseReservation, request)

    def _call(self, method, request):
        try:
            return method(request, timeout=self.timeout_seconds)
        except CircuitOpenError:
            raise
        except grpc.RpcError as exc:
            raise self._map_rpc_error(exc) from exc

    def _to_dto(self, payload) -> FlightDTO:
        return FlightDTO(
            id=payload.id,
            flight_number=payload.flight_number,
            airline_code=payload.airline_code,
            airline_name=payload.airline_name,
            origin_airport_code=payload.origin_airport_code,
            destination_airport_code=payload.destination_airport_code,
            departure_time=payload.departure_time.ToDatetime(tzinfo=timezone.utc),
            arrival_time=payload.arrival_time.ToDatetime(tzinfo=timezone.utc),
            departure_date=payload.departure_date.ToDatetime(tzinfo=timezone.utc),
            total_seats=payload.total_seats,
            available_seats=payload.available_seats,
            price_amount=payload.price_amount,
            price_currency=payload.price_currency,
            status=flight_pb2.FlightStatus.Name(payload.status).replace("FLIGHT_STATUS_", ""),
        )

    def _map_rpc_error(self, exc: grpc.RpcError) -> ServiceClientError:
        mapping = {
            grpc.StatusCode.NOT_FOUND: (404, "resource not found"),
            grpc.StatusCode.RESOURCE_EXHAUSTED: (409, "not enough seats"),
            grpc.StatusCode.INVALID_ARGUMENT: (400, exc.details() or "invalid request"),
            grpc.StatusCode.FAILED_PRECONDITION: (409, exc.details() or "request cannot be applied"),
            grpc.StatusCode.UNAUTHENTICATED: (503, "flight service authentication failed"),
            grpc.StatusCode.UNAVAILABLE: (503, "flight service unavailable"),
            grpc.StatusCode.DEADLINE_EXCEEDED: (504, "flight service timeout"),
        }
        status_code, message = mapping.get(
            exc.code(),
            (502, exc.details() or "flight service error"),
        )
        return ServiceClientError(message=message, status_code=status_code, grpc_code=exc.code())
