from pathlib import Path
from time import sleep

from sqlalchemy import create_engine, text


def wait_for_database(dsn: str, attempts: int = 30, delay_seconds: float = 2.0) -> None:
    last_error = None
    for _ in range(attempts):
        try:
            engine = create_engine(dsn, future=True)
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            engine.dispose()
            return
        except Exception as exc:
            last_error = exc
            sleep(delay_seconds)
    raise RuntimeError(f"database is unavailable: {last_error}") from last_error


def run_migrations(dsn: str, migrations_dir: Path) -> None:
    migrations = sorted(migrations_dir.glob("*.sql"))
    engine = create_engine(dsn, future=True)
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        applied = {
            row[0]
            for row in connection.execute(
                text("SELECT version FROM schema_migrations")
            ).fetchall()
        }
        for migration in migrations:
            if migration.name in applied:
                continue
            connection.exec_driver_sql(migration.read_text(encoding="utf-8"))
            connection.execute(
                text("INSERT INTO schema_migrations(version) VALUES (:version)"),
                {"version": migration.name},
            )
    engine.dispose()
