from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import settings



def sqlalchemy_url(url: str) -> str:
    """Render/Supabase give postgres:// or postgresql://; use the psycopg 3 driver."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


db_url = sqlalchemy_url(settings.database_url)

# hide_parameters: SQL errors and logs never include bound values (student text).
engine = create_engine(db_url, pool_pre_ping=True, hide_parameters=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
