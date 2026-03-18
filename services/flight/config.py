from pydantic_settings import BaseSettings, SettingsConfigDict


class FlightSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    flight_db_host: str = "localhost"
    flight_db_port: int = 5434
    flight_db_name: str = "flight"
    flight_db_user: str = "flight"
    flight_db_password: str = "flight"
    flight_grpc_host: str = "0.0.0.0"
    flight_grpc_port: int = 50051
    flight_service_api_key: str = "internal-flight-key"
    redis_sentinel_hosts: str = "localhost:26379"
    redis_sentinel_master: str = "flightmaster"
    redis_password: str = "redispass"
    cache_ttl_seconds: int = 300
    log_level: str = "INFO"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.flight_db_user}:{self.flight_db_password}"
            f"@{self.flight_db_host}:{self.flight_db_port}/{self.flight_db_name}"
        )

    @property
    def grpc_bind_address(self) -> str:
        return f"{self.flight_grpc_host}:{self.flight_grpc_port}"

    @property
    def sentinel_nodes(self) -> list[tuple[str, int]]:
        nodes = []
        for value in self.redis_sentinel_hosts.split(","):
            host, port = value.strip().split(":")
            nodes.append((host, int(port)))
        return nodes
