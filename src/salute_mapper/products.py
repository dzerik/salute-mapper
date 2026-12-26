"""Trusted product codes, independent of user-editable names and room assignments."""

PRODUCTS = {"sberboom-r2": "SberBoom Home", "aura": "СберБум 2.0"}


def product_name(code: str | None) -> str | None:
    """Only public product codes have a display label. Opaque identifiers stay private."""
    return PRODUCTS.get((code or "").casefold())
