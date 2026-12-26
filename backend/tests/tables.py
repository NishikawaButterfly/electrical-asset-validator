"""Compare the tables of a database with the ones the models describe.

The tests call the functions, and CI runs the file inside the image, where it
updates the PostgreSQL database that the settings name and then compares it.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from electrical_asset_validator import migrations
from electrical_asset_validator.config import get_settings
from electrical_asset_validator.database import build_engine
from electrical_asset_validator.models import ValidationRun


def differences(engine: Engine) -> list[Any]:
    """Return what a migration would have to change for the two to be equal."""
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_server_default": True})
        return list(compare_metadata(context, ValidationRun.metadata))


def newest_revision() -> str | None:
    return ScriptDirectory(str(Path(migrations.__file__).parent)).get_current_head()


if __name__ == "__main__":
    database = build_engine(get_settings().database_url)
    migrations.bring_up_to_date(database)
    if found := differences(database):
        sys.exit(f"The tables differ from the models: {found}")
    print(f"The tables of {database.url.database} are the ones the models describe")
