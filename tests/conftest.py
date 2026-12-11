import pytest_asyncio

from app.database.session import engine


@pytest_asyncio.fixture(autouse=True)
async def _dispose_engine_after_test():
    """Pooled asyncpg connections are bound to the loop that created them; drop them between tests."""
    yield
    await engine.dispose()
