import httpx
import pytest
from fastapi.testclient import TestClient

from kyanos_tryon.shopify import ShopifyCatalog
from kyanos_tryon.webapp import create_app


def test_imports_product_data_from_the_configured_shop(monkeypatch):
    product = {
        "handle": "cream-jumper",
        "title": "Cream jumper",
        "productType": "Knitwear",
        "featuredImage": {"url": "https://cdn.shopify.com/cream-jumper.jpg"},
        "variants": {"nodes": [{"title": "Cream / UK 4"}]},
    }

    def post(url, *, headers, json, timeout):
        assert url == "https://catalog.myshopify.com/api/2026-07/graphql.json"
        assert headers == {"Shopify-Storefront-Private-Token": "private-test-token"}
        assert json["variables"] == {"handle": "cream-jumper"}
        assert "productType" in json["query"]
        return httpx.Response(200, request=httpx.Request("POST", url), json={"data": {"product": product}})

    monkeypatch.setattr(httpx, "post", post)
    with TestClient(create_app(shopify=ShopifyCatalog("catalog.myshopify.com", "private-test-token"))) as studio:
        response = studio.get("/api/v1/products", params={"reference": "https://dev.kyanos.eu/pt/products/cream-jumper?variant=1"})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == product


@pytest.mark.parametrize("reference", ["123", "gid://shopify/Product/123", "https://admin.shopify.com/store/kyanos/products/123"])
def test_supports_shopify_product_ids(monkeypatch, reference):
    def post(url, *, json, **_):
        assert json["variables"] == {"id": "gid://shopify/Product/123"}
        return httpx.Response(200, request=httpx.Request("POST", url), json={"data": {"product": None}})

    monkeypatch.setattr(httpx, "post", post)
    with TestClient(create_app(shopify=ShopifyCatalog("catalog.myshopify.com", "private-test-token"))) as studio:
        response = studio.get("/api/v1/products", params={"reference": reference})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "product_not_found"


def test_imports_images_from_every_shopify_gallery_page(monkeypatch):
    product_id = "gid://shopify/Product/123"
    seen = []

    def post(url, *, json, **_):
        variables = json["variables"]
        seen.append(variables)
        second_page = "after" in variables
        data = {"product": {"id": product_id, "images": {
            "nodes": [{"url": "back.jpg" if second_page else "front.jpg"}],
            "pageInfo": {"hasNextPage": not second_page, "endCursor": "last" if second_page else "first"},
        }}}
        return httpx.Response(200, request=httpx.Request("POST", url), json={"data": data})

    monkeypatch.setattr(httpx, "post", post)
    with TestClient(create_app(shopify=ShopifyCatalog("catalog.myshopify.com", "private-test-token"))) as studio:
        response = studio.get("/api/v1/products", params={"reference": "cream-jumper"})

    assert response.status_code == 200
    assert seen == [{"handle": "cream-jumper"}, {"id": product_id, "after": "first"}]
    assert response.json()["images"]["nodes"] == [{"url": "front.jpg"}, {"url": "back.jpg"}]


def test_reports_invalid_reference_or_missing_configuration():
    with TestClient(create_app()) as studio:
        invalid = studio.get("/api/v1/products", params={"reference": "https://dev.kyanos.eu/cart"})
        unconfigured = studio.get("/api/v1/products", params={"reference": "cream-jumper"})

    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_product_reference"
    assert unconfigured.status_code == 503
    assert unconfigured.json()["error"]["code"] == "shopify_not_configured"


def test_does_not_expose_shopify_error_details(monkeypatch):
    def post(url, **_):
        return httpx.Response(200, request=httpx.Request("POST", url), json={"errors": [{"message": "upstream detail"}]})

    monkeypatch.setattr(httpx, "post", post)
    with TestClient(create_app(shopify=ShopifyCatalog("catalog.myshopify.com", "private-test-token"))) as studio:
        response = studio.get("/api/v1/products", params={"reference": "cream-jumper"})

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "shopify_error"
    assert "upstream detail" not in response.text
