"""The hosted web app (Vercel) calls the API (Render) cross-origin, so every HTTP method a router uses must pass
the CORS preflight. Saving teacher availability uses PUT and used to fail with a network error in the browser."""
from fastapi.routing import APIRoute
from starlette.middleware.cors import CORSMiddleware

from app.main import app


def _cors_methods() -> set[str]:
    for m in app.user_middleware:
        if m.cls is CORSMiddleware:
            return set(m.kwargs["allow_methods"])
    raise AssertionError("CORSMiddleware not installed")


def test_cors_allows_every_method_used_by_routes():
    used = {meth for r in app.routes if isinstance(r, APIRoute) for meth in r.methods} - {"HEAD"}
    assert used - _cors_methods() == set()


def test_preflight_put_availability(client):
    origin = "http://localhost:5173"
    r = client.options("/api/planning/teachers/T01/availability", headers={
        "Origin": origin, "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200
    assert "PUT" in r.headers["access-control-allow-methods"]
