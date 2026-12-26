from collections.abc import Generator
import sqlite3

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from backend.config import settings


database_url = settings.database_url
if database_url.startswith("postgresql://"):
    database_url = database_url.replace(
        "postgresql://",
        "postgresql+psycopg://",
        1,
    )

connect_args = (
    {"check_same_thread": False}
    if database_url.startswith("sqlite")
    else {}
)

engine = create_engine(database_url, connect_args=connect_args)
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)
Base = declarative_base()


def _enable_sqlite_pragmas(
    dbapi_connection: sqlite3.Connection,
    _connection_record: object,
) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


if engine.dialect.name == "sqlite":
    event.listen(engine, "connect", _enable_sqlite_pragmas)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from backend import models
    from backend.brand_config import load_brand_config_overrides, seed_brand_configs

    models.Base.metadata.create_all(bind=engine)
    additions = {
        "conversations": {
            "pending_action": "JSON",
            "context": "JSON",
            "reminder_count": "INTEGER NOT NULL DEFAULT 0",
        },
        "messages": {
            "prompt_tokens": "INTEGER NOT NULL DEFAULT 0",
            "completion_tokens": "INTEGER NOT NULL DEFAULT 0",
        },
    }
    with engine.begin() as connection:
        for table_name, columns in additions.items():
            present = {
                column["name"]
                for column in inspect(connection).get_columns(table_name)
            }
            for column_name, column_type in columns.items():
                if column_name not in present:
                    connection.execute(
                        text(
                            f"ALTER TABLE {table_name} ADD COLUMN "
                            f"{column_name} {column_type}"
                        )
                    )
        connection.execute(
            text(
                "UPDATE conversations SET status = 'INITIATED' "
                "WHERE status = 'open' OR status = ''"
            )
        )
    seed_brand_configs()
    with SessionLocal() as session:
        load_brand_config_overrides(session)
