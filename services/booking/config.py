from pydantic_settings import BaseSettings, SettingsConfigDict


class BookingSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    booking_db_host: str = "localhost"
    booking_db_port: int = 5433
    booking_db_name: str = "booking"
    booking_db_user: str = "booking"
    booking_db_password: str = "booking"
    booking_http_host: str = "0.0.0.0"
    booking_http_port: int = 8000
    flight_grpc_target: str = "localhost:50051"
    flight_service_api_key: str = "internal-flight-key"
    flight_rpc_timeout_seconds: float = 2.0
    flight_rpc_max_attempts: int = 3
    flight_rpc_backoff_base_ms: int = 100
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_reset_timeout_seconds: int = 15
    circuit_breaker_window_seconds: int = 60
    log_level: str = "INFO"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.booking_db_user}:{self.booking_db_password}"
            f"@{self.booking_db_host}:{self.booking_db_port}/{self.booking_db_name}"
        )
