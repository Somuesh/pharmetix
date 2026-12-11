import os
from alembic import context
from sqlalchemy import create_engine
from app.models import Base

url = os.getenv("DATABASE_URL", "sqlite:///./pharmetix.db")
target = Base.metadata

def run():
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=target, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    eng = create_engine(url)
    with eng.connect() as conn:
        context.configure(connection=conn, target_metadata=target, render_as_batch=url.startswith("sqlite"))
        with context.begin_transaction():
            context.run_migrations()

run()
