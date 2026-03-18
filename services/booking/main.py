from pathlib import Path
import sys

import grpc
import uvicorn
from fastapi import FastAPI

ROOT = Path(__file__).resolve().parents[2]
GENERATED_DIR = ROOT / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

from generated import flight_pb2_grpc
from services.booking.api import build_router
from services.booking.config import BookingSettings
from services.booking.db import build_engine, build_session_factory
from services.booking.grpc_client import ApiKeyClientInterceptor, CircuitBreakerClientInterceptor, FlightGateway, RetryClientInterceptor
from shared.logging_utils import configure_logging
from shared.migration_runner import run_migrations, wait_for_database


def create_app() -> FastAPI:
    settings = BookingSettings()
    configure_logging(settings.log_level)
    wait_for_database(settings.database_url)
    run_migrations(settings.database_url, Path(__file__).resolve().parent / "migrations")

    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)

    channel = grpc.insecure_channel(settings.flight_grpc_target)
    channel = grpc.intercept_channel(
        channel,
        CircuitBreakerClientInterceptor(
            failure_threshold=settings.circuit_breaker_failure_threshold,
            reset_timeout_seconds=settings.circuit_breaker_reset_timeout_seconds,
            window_seconds=settings.circuit_breaker_window_seconds,
        ),
        RetryClientInterceptor(
            max_attempts=settings.flight_rpc_max_attempts,
            backoff_base_ms=settings.flight_rpc_backoff_base_ms,
        ),
        ApiKeyClientInterceptor(settings.flight_service_api_key),
    )
    stub = flight_pb2_grpc.FlightServiceStub(channel)
    gateway = FlightGateway(stub=stub, timeout_seconds=settings.flight_rpc_timeout_seconds)

    app = FastAPI(title="booking-service")
    app.include_router(build_router(session_factory, gateway))
    return app


app = create_app()


if __name__ == "__main__":
    settings = BookingSettings()
    uvicorn.run(app, host=settings.booking_http_host, port=settings.booking_http_port)
