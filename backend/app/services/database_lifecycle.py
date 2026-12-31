"""Application-scoped ownership for long-lived SQLAlchemy engines."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from threading import RLock
from typing import Any

from sqlalchemy import create_engine as sqlalchemy_create_engine

logger = logging.getLogger(__name__)

_resource_lock = RLock()


class DatabaseResourceRegistry:
    """Tracks engines used by one application lifespan, including shared engines."""

    def __init__(self) -> None:
        self._resources: dict[int, Any] = {}
        self._closed = False

    def register(self, resource: Any) -> None:
        key = id(resource)
        with _resource_lock:
            if self._closed:
                raise RuntimeError("Cannot register a database resource after shutdown")
            entry = _resource_owners.get(key)
            if entry is None:
                entry = (resource, set())
                _resource_owners[key] = entry
            elif entry[0] is not resource:
                raise RuntimeError("Database resource identity collision")
            entry[1].add(self)
            self._resources[key] = resource

    def release(self, resource: Any) -> bool:
        key = id(resource)
        with _resource_lock:
            entry = _resource_owners.get(key)
            self._resources.pop(key, None)
            if entry is None or entry[0] is not resource:
                return False
            entry[1].discard(self)
            if entry[1]:
                return False
            del _resource_owners[key]
            resource.dispose()
            return True

    def close(self) -> None:
        with _resource_lock:
            if self._closed:
                return
            self._closed = True
            resources = list(reversed(tuple(self._resources.values())))

        errors = []
        for resource in resources:
            try:
                self.release(resource)
            except Exception as error:
                logger.exception("Failed to dispose an application-owned database engine")
                errors.append(error)
        if errors:
            raise RuntimeError(
                f"Failed to dispose {len(errors)} application-owned database engine(s)"
            ) from errors[0]


def register_database_resource(resource: Any) -> Any:
    registry = _current_registry.get()
    if registry is not None:
        registry.register(resource)
    return resource


def create_engine(*args: Any, **kwargs: Any) -> Any:
    return register_database_resource(sqlalchemy_create_engine(*args, **kwargs))


def dispose_database_resource(resource: Any) -> bool:
    with _resource_lock:
        entry = _resource_owners.get(id(resource))
        if entry is not None and entry[0] is resource:
            return False
        resource.dispose()
        return True


class DatabaseResourceOwner:
    """Mixin that gives explicitly constructed database services a close method."""

    def _register_database_engine(self) -> None:
        engine = getattr(self, "_engine", None)
        if engine is not None:
            register_database_resource(engine)

    def close(self) -> bool:
        engine = getattr(self, "_engine", None)
        if engine is None:
            return False
        return dispose_database_resource(engine)


_current_registry: ContextVar[DatabaseResourceRegistry | None] = ContextVar(
    "database_resource_registry",
    default=None,
)
_resource_owners: dict[int, tuple[Any, set[DatabaseResourceRegistry]]] = {}


@contextmanager
def use_database_resource_registry(registry: DatabaseResourceRegistry):
    token = _current_registry.set(registry)
    try:
        yield
    finally:
        _current_registry.reset(token)


@asynccontextmanager
async def database_resource_lifespan(app):
    registry = DatabaseResourceRegistry()
    app.state.database_resource_registry = registry
    token = _current_registry.set(registry)
    startup_complete = False
    try:
        await app.router.startup()
        startup_complete = True
        yield
    finally:
        try:
            if startup_complete:
                await app.router.shutdown()
        finally:
            _current_registry.reset(token)
            try:
                registry.close()
            finally:
                app.state.database_resource_registry = None
