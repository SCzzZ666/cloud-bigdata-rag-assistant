from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for extra_path in (str(PROJECT_ROOT), str(PROJECT_ROOT / "backend")):
    if extra_path not in sys.path:
        sys.path.insert(0, extra_path)

from app.core.settings import settings  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.database.session import NAMING_CONVENTION  # noqa: E402
from app import models  # noqa: E402,F401  (registers all ORM models)

# The new Agent tables live on BaseModel.metadata; Alembic must compare against
# the merged metadata so autogenerate sees every table.
from app.models.base import BaseModel  # noqa: E402
from sqlalchemy import MetaData  # noqa: E402

target_metadata = MetaData()
for _metadata in (Base.metadata, BaseModel.metadata):
    for _table in _metadata.tables.values():
        _table.to_metadata(target_metadata)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Allow overriding the target URL via ``-x database_url=...`` or the
# EDURAG_MIGRATION_DATABASE_URL environment variable (used by tests).
override_url = context.get_x_argument(as_dictionary=True).get("database_url")
if override_url:
    config.set_main_option("sqlalchemy.url", override_url)
else:
    override_url = os.environ.get("EDURAG_MIGRATION_DATABASE_URL")
    if override_url:
        config.set_main_option("sqlalchemy.url", override_url)
    else:
        config.set_main_option("sqlalchemy.url", settings.database_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()