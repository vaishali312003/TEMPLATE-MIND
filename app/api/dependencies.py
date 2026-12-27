"""FastAPI dependencies shared by routers."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session


def get_db(request: Request) -> Iterator[Session]:
    """Yield a short-lived database session for one HTTP request."""
    factory = request.app.state.session_factory
    with request.app.state.session_context(factory) as session:
        yield session
