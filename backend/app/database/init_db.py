from app.database.session import Base, engine
from app.models.base import BaseModel
from app import models  # noqa: F401


def init_db() -> None:
    """Create all tables on both metadata registries.

    Legacy Stage-1/Stage-2 tables live on the classic ``Base`` metadata while
    the new Agent tables use ``BaseModel.metadata``. `create_all` is idempotent
    and keeps local/dev startup simple; Alembic remains the canonical migration
    path for PostgreSQL.
    """
    Base.metadata.create_all(bind=engine)
    BaseModel.metadata.create_all(bind=engine)
