"""The API is split into one router per area (app/api/<area>.py) mounted in order by app/main.py. Guards: no route
is shadowed by an earlier router's path, every area is mounted, and importing app.main builds nothing."""
import re

from starlette.routing import Match

from tests.conftest import api_routes


def _resolve(routes, scope):
    for candidate in routes:
        match, _ = candidate.matches(dict(scope))
        if match == Match.FULL:
            inner = getattr(candidate, "original_router", None)
            return _resolve(inner.routes, scope) if inner is not None else candidate
    return None


def test_every_route_is_reached_by_its_own_urls(tmp_path, monkeypatch):
    from app.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    app = create_app(start_worker=False)
    routes = [route for route in api_routes(app) if getattr(route, "methods", None)]
    assert len(routes) > 150
    shadowed = []
    for route in routes:
        sample = re.sub(r"\{[^}]+\}", "x1", route.path)
        for method in route.methods:
            hit = _resolve(app.routes, {"type": "http", "path": sample, "method": method, "root_path": ""})
            if hit is not route:
                shadowed.append((method, route.path, getattr(hit, "path", None)))
    assert shadowed == []


def test_every_area_module_is_mounted():
    from pathlib import Path

    from app import main

    areas = {path.stem for path in (Path(main.__file__).parent / "api").glob("*.py")} - {"__init__", "deps"}
    assert areas == {area.__name__.rsplit(".", 1)[1] for area in main.AREAS}
