import logging
import sys
from concurrent import futures
from pathlib import Path

import grpc

ROOT = Path(__file__).resolve().parents[2]
GENERATED_DIR = ROOT / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

from generated import flight_pb2_grpc
from services.flight.cache import FlightCache
from services.flight.config import FlightSettings
from services.flight.db import build_engine, build_session_factory
from services.flight.grpc_service import FlightService
from services.flight.interceptors import ApiKeyServerInterceptor
from shared.logging_utils import configure_logging
from shared.migration_runner import run_migrations, wait_for_database


def main() -> None:
    settings = FlightSettings()
    configure_logging(settings.log_level)
    wait_for_database(settings.database_url)
    run_migrations(settings.database_url, Path(__file__).resolve().parent / "migrations")

    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    cache = FlightCache(
        sentinel_nodes=settings.sentinel_nodes,
        master_name=settings.redis_sentinel_master,
        password=settings.redis_password,
        ttl_seconds=settings.cache_ttl_seconds,
    )

    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=16),
        interceptors=[ApiKeyServerInterceptor(settings.flight_service_api_key)],
    )
    flight_pb2_grpc.add_FlightServiceServicer_to_server(
        FlightService(session_factory=session_factory, cache=cache),
        server,
    )
    server.add_insecure_port(settings.grpc_bind_address)
    server.start()
    logging.getLogger("flight.main").info("flight-service started on %s", settings.grpc_bind_address)
    server.wait_for_termination()


if __name__ == "__main__":
    main()
