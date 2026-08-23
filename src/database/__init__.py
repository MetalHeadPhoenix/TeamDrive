from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, declarative_base
from src.config import settings

engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_session():
    """Get a database session"""
    return SessionLocal()


def init_db():
    """Initialize database - create all tables"""
    Base.metadata.create_all(bind=engine)
    _add_missing_user_columns()
    _ensure_default_admin()
    print("✓ Database tables created/verified")


def _add_missing_user_columns():
    """Apply the small additive migration needed by earlier user tables."""
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("users")}
    with engine.begin() as connection:
        if "full_name" not in columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN full_name VARCHAR(200)"))
        if "allowed_directories" not in columns:
            connection.execute(
                text("ALTER TABLE users ADD COLUMN allowed_directories JSON DEFAULT '[]'")
            )


def _ensure_default_admin():
    """Create the initial administrator account once for a new installation."""
    # Local import prevents a database/model import cycle during application load.
    from src.database.models import User

    if User.get_by_username("admin") is None:
        User.create_user(
            username="admin",
            password="admin",
            email="admin@localhost",
            role="admin",
            is_admin=True,
            is_active=True,
        )
        print("✓ Default admin account created")


def close_db():
    """Close database connections"""
    engine.dispose()
    print("✓ Database connections closed")
