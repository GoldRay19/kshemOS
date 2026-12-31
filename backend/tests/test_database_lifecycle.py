import asyncio
from types import SimpleNamespace

import pytest

from app.services.database_lifecycle import (
    DatabaseResourceOwner,
    database_resource_lifespan,
    register_database_resource,
)


class FakeEngine:
    def __init__(self):
        self.dispose_count = 0

    def dispose(self):
        self.dispose_count += 1


class FakeRouter:
    def __init__(self, *, startup=None, shutdown=None):
        self._startup = startup
        self._shutdown = shutdown

    async def startup(self):
        if self._startup is not None:
            await self._startup()

    async def shutdown(self):
        if self._shutdown is not None:
            await self._shutdown()


def _app():
    return SimpleNamespace(state=SimpleNamespace(), router=FakeRouter())


def test_lifespan_disposes_registered_engines_on_shutdown():
    app = _app()
    engine = FakeEngine()

    class TestService(DatabaseResourceOwner):
        pass

    service = TestService()
    service._engine = engine

    async def exercise_lifespan():
        async with database_resource_lifespan(app):
            service._register_database_engine()
            assert service.close() is False
            assert engine.dispose_count == 0

    asyncio.run(exercise_lifespan())

    assert engine.dispose_count == 1
    assert app.state.database_resource_registry is None


def test_lifespan_disposes_registered_engines_after_startup_failure():
    app = _app()
    engine = FakeEngine()

    async def fail_during_startup():
        register_database_resource(engine)
        raise RuntimeError("startup failed")

    app.router = FakeRouter(startup=fail_during_startup)

    async def enter_lifespan():
        async with database_resource_lifespan(app):
            pytest.fail("startup unexpectedly succeeded")

    with pytest.raises(RuntimeError, match="startup failed"):
        asyncio.run(enter_lifespan())

    assert engine.dispose_count == 1
    assert app.state.database_resource_registry is None


def test_shared_engine_is_disposed_only_after_its_last_app_shuts_down():
    first_app = _app()
    second_app = _app()
    engine = FakeEngine()

    async def exercise_lifespans():
        async with database_resource_lifespan(first_app):
            register_database_resource(engine)
            async with database_resource_lifespan(second_app):
                register_database_resource(engine)
            assert engine.dispose_count == 0

    asyncio.run(exercise_lifespans())

    assert engine.dispose_count == 1


def test_explicit_service_owner_can_dispose_an_unmanaged_engine():
    class TestService(DatabaseResourceOwner):
        pass

    service = TestService()
    service._engine = FakeEngine()

    assert service.close() is True
    assert service._engine.dispose_count == 1
