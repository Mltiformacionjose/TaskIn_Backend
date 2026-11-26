"""Base común de la API: prefijo, formato de error, CORS y CSRF (ADR-0009, AT-04).

Sin base de datos. Se usa una aplicación creada con create_app y un router
de prueba, para no añadir rutas a la aplicación real.
"""

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.errors import ApiError
from app.main import API_PREFIX, app, create_app

ORIGIN = settings.frontend_origin
OTHER_ORIGIN = "https://sitio-malicioso.example"


class Item(BaseModel):
    title: str = Field(min_length=1)
    quantity: int


def build_client() -> TestClient:
    router = APIRouter()

    @router.get("/ping")
    def ping() -> dict[str, str]:
        return {"status": "ok"}

    @router.post("/items", status_code=201)
    def create_item(item: Item) -> Item:
        return item

    @router.post("/logout", status_code=204)
    def logout() -> None:
        return None

    @router.get("/conflict")
    def conflict() -> None:
        raise ApiError(409, "duplicate_email", "Ese correo ya está registrado.", ["email"])

    @router.get("/boom")
    def boom() -> None:
        raise RuntimeError("detalle interno que no debe salir")

    return TestClient(create_app(router), raise_server_exceptions=False)


@pytest.fixture()
def client() -> TestClient:
    return build_client()


def assert_error(response, status: int, code: str, fields: list[str] | None = None) -> None:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "fields"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    if fields is not None:
        assert body["error"]["fields"] == fields


# ---------- Prefijo


def test_routes_live_under_api_v1(client: TestClient) -> None:
    assert API_PREFIX == "/api/v1"
    assert client.get("/api/v1/ping").json() == {"status": "ok"}
    assert_error(client.get("/ping"), 404, "not_found")


def test_real_app_exposes_openapi() -> None:
    response = TestClient(app).get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "TaskIn API"


# ---------- Formato de error único


def test_unknown_route_and_wrong_method_use_the_error_format(client: TestClient) -> None:
    assert_error(client.get("/api/v1/no-existe"), 404, "not_found", [])
    assert_error(client.delete("/api/v1/ping", headers={"Origin": ORIGIN}), 405, "method_not_allowed")


def test_api_error_is_returned_as_is(client: TestClient) -> None:
    response = client.get("/api/v1/conflict")

    assert_error(response, 409, "duplicate_email", ["email"])
    assert response.json()["error"]["message"] == "Ese correo ya está registrado."


def test_validation_errors_use_the_error_format_with_fields(client: TestClient) -> None:
    response = client.post(
        "/api/v1/items", json={"title": "", "quantity": "muchos"}, headers={"Origin": ORIGIN}
    )

    assert_error(response, 422, "validation_error", ["title", "quantity"])
    assert "detail" not in response.json()


def test_missing_body_is_a_validation_error(client: TestClient) -> None:
    response = client.post("/api/v1/items", headers={"Origin": ORIGIN})

    assert_error(response, 422, "validation_error")


def test_unexpected_errors_hide_technical_details(client: TestClient) -> None:
    response = client.get("/api/v1/boom")

    assert_error(response, 500, "internal_error", [])
    assert "detalle interno" not in response.text


# ---------- CORS


def test_cors_allows_the_frontend_origin_with_credentials(client: TestClient) -> None:
    response = client.options(
        "/api/v1/items",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_rejects_other_origins(client: TestClient) -> None:
    preflight = client.options(
        "/api/v1/items",
        headers={"Origin": OTHER_ORIGIN, "Access-Control-Request-Method": "POST"},
    )
    simple = client.get("/api/v1/ping", headers={"Origin": OTHER_ORIGIN})

    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers
    assert "access-control-allow-origin" not in simple.headers


# ---------- CSRF: Origin y cuerpo JSON


def test_reads_do_not_need_origin(client: TestClient) -> None:
    assert client.get("/api/v1/ping").status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": OTHER_ORIGIN},
        {"Origin": "null"},
        {"Referer": f"{OTHER_ORIGIN}/pagina"},
        {"Origin": f"{ORIGIN}.sitio-malicioso.example"},
    ],
    ids=["sin-origin", "otro-origen", "origin-null", "referer-ajeno", "prefijo-enganoso"],
)
def test_changes_from_other_origins_are_rejected(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.post("/api/v1/items", json={"title": "x", "quantity": 1}, headers=headers)

    assert_error(response, 403, "forbidden_origin", [])


def test_changes_from_the_frontend_are_accepted(client: TestClient) -> None:
    response = client.post(
        "/api/v1/items", json={"title": "x", "quantity": 1}, headers={"Origin": ORIGIN}
    )

    assert response.status_code == 201
    assert response.json() == {"title": "x", "quantity": 1}


DOCS = "http://localhost:8000"


def test_docs_origin_is_rejected_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "docs_origin", "")
    response = build_client().post(
        "/api/v1/items", json={"title": "x", "quantity": 1}, headers={"Origin": DOCS}
    )

    assert_error(response, 403, "forbidden_origin", [])


def test_docs_origin_is_accepted_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "docs_origin", f"{DOCS}/")
    client = build_client()
    from_docs = client.post(
        "/api/v1/items", json={"title": "x", "quantity": 1}, headers={"Origin": DOCS}
    )
    from_frontend = client.post(
        "/api/v1/items", json={"title": "x", "quantity": 1}, headers={"Origin": ORIGIN}
    )
    from_other = client.post(
        "/api/v1/items", json={"title": "x", "quantity": 1}, headers={"Origin": OTHER_ORIGIN}
    )

    assert from_docs.status_code == 201
    assert from_frontend.status_code == 201
    assert_error(from_other, 403, "forbidden_origin", [])


def test_referer_from_the_frontend_is_accepted_when_origin_is_missing(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/items",
        json={"title": "x", "quantity": 1},
        headers={"Referer": f"{ORIGIN}/lists/1"},
    )

    assert response.status_code == 201


def test_body_must_be_json(client: TestClient) -> None:
    response = client.post(
        "/api/v1/items",
        content="title=x&quantity=1",
        headers={"Origin": ORIGIN, "Content-Type": "application/x-www-form-urlencoded"},
    )

    assert_error(response, 415, "unsupported_media_type")


def test_changes_without_body_do_not_need_a_content_type(client: TestClient) -> None:
    response = client.post("/api/v1/logout", headers={"Origin": ORIGIN})

    assert response.status_code == 204


def test_csrf_rejection_still_carries_cors_headers(client: TestClient) -> None:
    response = client.post(
        "/api/v1/items",
        content="x",
        headers={"Origin": ORIGIN, "Content-Type": "text/plain"},
    )

    assert response.status_code == 415
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_real_app_applies_csrf() -> None:
    # Cualquier ruta: la comprobación va antes del enrutado.
    response = TestClient(app).post("/api/v1/auth/login", json={})

    assert_error(response, 403, "forbidden_origin")


def test_real_app_is_the_one_built_by_create_app() -> None:
    assert isinstance(app, FastAPI)
    assert app.title == "TaskIn API"


# --- Cabeceras de seguridad (mejora 5) ---


def test_api_responses_carry_security_headers() -> None:
    response = build_client().get(f"{API_PREFIX}/ping")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert response.headers["cache-control"] == "no-store"


def test_csrf_rejections_also_carry_security_headers() -> None:
    response = build_client().post(f"{API_PREFIX}/items", json={"title": "x", "quantity": 1}, headers={"Origin": OTHER_ORIGIN})
    assert response.status_code == 403
    assert response.headers["x-frame-options"] == "DENY"


def test_docs_keep_working_without_api_csp() -> None:
    response = TestClient(app).get("/docs")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in response.headers
