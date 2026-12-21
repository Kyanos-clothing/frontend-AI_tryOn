"""Read product data from Shopify's Storefront API."""

import re
from typing import Any
from urllib.parse import urlsplit

import httpx

DEFAULT_API_VERSION = "2026-07"
PRODUCT_ID = re.compile(r"(?:gid://shopify/Product/)?([0-9]+)")
PRODUCT_HANDLE = re.compile(r"[a-z0-9][a-z0-9-]{0,254}")
PRODUCT_IMAGE = "fragment ProductImage on Image { url altText width height }"
PRODUCT_QUERY = PRODUCT_IMAGE + """
query StudioProduct($handle: String, $id: ID) {
  product(handle: $handle, id: $id) {
    id handle title description vendor productType
    composition: metafield(namespace: "custom", key: "composition") { value }
    featuredImage { ...ProductImage }
    images(first: 50) { nodes { ...ProductImage } pageInfo { hasNextPage endCursor } }
    options { name values }
    variants(first: 250) {
      nodes {
        id title sku availableForSale
        selectedOptions { name value }
        price { amount currencyCode }
        compareAtPrice { amount currencyCode }
        image { ...ProductImage }
      }
      pageInfo { hasNextPage }
    }
  }
}
"""
IMAGE_PAGE_QUERY = PRODUCT_IMAGE + """
query StudioProductImages($id: ID!, $after: String!) {
  product(id: $id) {
    images(first: 50, after: $after) { nodes { ...ProductImage } pageInfo { hasNextPage endCursor } }
  }
}
"""


class ShopifyCatalogError(RuntimeError):
    pass


def product_reference(value: str) -> dict[str, str]:
    value = value.strip()
    if "/" in value and not value.startswith("gid:"):
        url = urlsplit(value)
        if url.scheme not in ("", "http", "https") or (url.scheme and not url.hostname):
            raise ValueError("Invalid product URL")
        segments = url.path.rstrip("/").split("/")
        if len(segments) < 2 or segments[-2] != "products":
            raise ValueError("Expected a product URL")
        value = segments[-1]

    if match := PRODUCT_ID.fullmatch(value):
        return {"id": f"gid://shopify/Product/{match[1]}"}
    if PRODUCT_HANDLE.fullmatch(value):
        return {"handle": value}
    raise ValueError("Invalid product reference")


class ShopifyCatalog:
    def __init__(self, domain: str, private_token: str, version: str = DEFAULT_API_VERSION) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", domain, re.IGNORECASE):
            raise ValueError("Invalid Shopify store domain")
        if not private_token or not re.fullmatch(r"\d{4}-(01|04|07|10)", version):
            raise ValueError("Invalid Shopify Storefront token or API version")
        self._url = f"https://{domain}/api/{version}/graphql.json"
        self._token = private_token

    def get_product(self, reference: dict[str, str]) -> dict[str, Any] | None:
        try:
            product = self._query(PRODUCT_QUERY, reference)["product"]
            if product is None:
                return None
            gallery = product.get("images")
            cursors = set()
            while gallery and gallery["pageInfo"]["hasNextPage"]:
                cursor = gallery["pageInfo"]["endCursor"]
                if not cursor or cursor in cursors:
                    raise ValueError("Invalid image gallery cursor")
                cursors.add(cursor)
                page = self._query(IMAGE_PAGE_QUERY, {"id": product["id"], "after": cursor})["product"]["images"]
                gallery["nodes"].extend(page["nodes"])
                gallery["pageInfo"] = page["pageInfo"]
            return product
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ShopifyCatalogError("Could not read the product from Shopify.") from exc

    def _query(self, query: str, variables: dict[str, str]) -> dict[str, Any]:
        try:
            response = httpx.post(
                self._url,
                headers={"Shopify-Storefront-Private-Token": self._token},
                json={"query": query, "variables": variables},
                timeout=httpx.Timeout(15, connect=5),
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("errors"):
                raise ShopifyCatalogError("Shopify rejected the catalogue query.")
            return payload["data"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise ShopifyCatalogError("Could not read the product from Shopify.") from exc
