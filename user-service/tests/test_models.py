from sqlalchemy import inspect

from src.config.database import Base
from src.models import User


def test_user_model_table_and_columns():
    """Verify User ORM model is registered on Base.metadata with expected columns."""
    assert "users" in Base.metadata.tables

    mapper = inspect(User)
    columns = {col.key: col for col in mapper.columns}

    assert set(["id", "first_name", "last_name", "email", "password_hash", "email_verified", "created_at", "updated_at"]).issubset(
        columns.keys()
    )
    assert columns["id"].primary_key is True
    assert columns["first_name"].nullable is False
    assert columns["last_name"].nullable is False
    assert columns["email"].nullable is False
    assert columns["email"].unique is True
    assert columns["password_hash"].nullable is True
    assert columns["email_verified"].nullable is False


def test_user_model_instantiation_defaults():
    """Verify User instance can be constructed with optional password_hash."""
    user = User(
        first_name="Piyush",
        last_name="Singh",
        email="piyush@example.com",
    )
    assert user.first_name == "Piyush"
    assert user.last_name == "Singh"
    assert user.email == "piyush@example.com"
    assert user.password_hash is None
    assert "piyush@example.com" in repr(user)
