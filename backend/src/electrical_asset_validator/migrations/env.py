"""What Alembic runs to apply the revisions: on the connection of the start, in its transaction."""

from alembic import context

context.configure(connection=context.config.attributes["connection"])
with context.begin_transaction():
    context.run_migrations()
