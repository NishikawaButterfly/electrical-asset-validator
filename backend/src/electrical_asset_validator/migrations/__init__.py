"""The revisions of the tables, and the update that a start makes with them.

Alembic applies the files in ``versions`` in order and records the last one
in the table ``alembic_version``. They have no way down: the way back from an
update is a backup.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, func, inspect, select

# Any number that no other program locks in the same PostgreSQL database.
LOCK = 7_309_452_166


@contextmanager
def _one_at_a_time(engine: Engine) -> Iterator[Connection]:
    """Open one transaction for the whole update and keep other starts out of it."""
    with engine.connect() as connection, connection.begin():
        if connection.dialect.name == "sqlite":
            # Python's driver opens a transaction before a change to rows but
            # not before one to tables, so each of those would be final at
            # once. This one holds everything, and takes the write lock at its
            # beginning.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            connection.execute(select(func.pg_advisory_xact_lock(LOCK)))
        yield connection


def _revision_without_a_record(connection: Connection) -> str | None:
    """Tell which revision a database that records none is at.

    0.1.0 and 0.2.0 recorded none, and session_token is what 0.2.0 added.
    """
    tables = inspect(connection)
    if not tables.has_table("validation_runs"):
        return None
    columns = {column["name"] for column in tables.get_columns("validation_runs")}
    return "0002" if "session_token" in columns else "0001"


def bring_up_to_date(engine: Engine) -> None:
    """Create the tables, or bring those of an earlier version to the newest revision.

    A database at a revision that this version does not have is refused.
    """
    config = Config()
    config.set_main_option("script_location", "electrical_asset_validator:migrations")
    scripts = ScriptDirectory.from_config(config)
    known = {script.revision for script in scripts.walk_revisions()}
    with _one_at_a_time(engine) as connection:
        config.attributes["connection"] = connection
        recorded = MigrationContext.configure(connection).get_current_heads()
        unknown = ", ".join(sorted(set(recorded) - known))
        if unknown:
            raise RuntimeError(
                "A later version of Electrical Asset Validator has changed this database: its "
                f"tables are at revision {unknown}, and the newest one that this version knows is "
                f"{scripts.get_current_head()}. The database was left as it is. Start the later "
                "version again, or restore the backup made before the update."
            )
        if not recorded and (revision := _revision_without_a_record(connection)):
            command.stamp(config, revision)
        command.upgrade(config, "head")
