"""The API reference, generated from small packages written for each test. All behaviour here is SDK-defined."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from textwrap import dedent

import httpx2
import markdown
import pytest
from bs4 import BeautifulSoup
from inline_snapshot import snapshot

from docs_site.model import BuildError, Link, Page
from docs_site.reference import (
    Reference,
    ReferenceConfig,
    SymbolFinder,
    load_inventories,
    reference_pages,
    write_inventory,
)

PACKAGES = [Path("shop")]


def load(
    root: Path, files: Mapping[str, str], config: ReferenceConfig = ReferenceConfig(packages=PACKAGES)
) -> Reference:
    for name, source in {"shop/__init__.py": "", **files}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(dedent(source).lstrip(), encoding="utf-8")
    return Reference(root, config)


def render(
    reference: Reference, *, used_in: Mapping[str, Sequence[Link]] = {}, external: Mapping[str, str] = {}
) -> dict[str, Page]:
    pages = reference_pages(
        reference,
        markdown=lambda text: markdown.markdown(text, extensions=["fenced_code"]),
        used_in=used_in,
        external=external,
        site_url="https://docs.test",
        source_url="https://source.test",
    )
    return {page.url: page for page in pages}


def links(page: Page, selector: str) -> list[tuple[str, str]]:
    return [(link.get_text(), str(link["href"])) for link in BeautifulSoup(page.html, "html.parser").select(selector)]


def signatures(reference: Reference) -> dict[str, str]:
    return {symbol.name: symbol.signature for symbol in reference.symbols.values()}


def test_a_name_is_listed_only_if_it_has_a_docstring_or_a_package_exports_it(tmp_path: Path) -> None:
    """Private names and excluded modules stay out even when they have a docstring."""
    files = {
        "shop/__init__.py": 'from shop._private import exported\n__all__ = ["exported"]',
        "shop/_private.py": 'def exported(): ...\ndef not_exported(): "Docs."',
        "shop/excluded.py": 'def documented(): "Docs."',
        "shop/cart.py": """
            __all__ = ["undocumented"]
            def documented(): "Docs."
            def undocumented(): ...
            def _private(): "Docs."
            class Cart:
                "Docs."
                def _private(self): "Docs."
        """,
    }
    reference = load(tmp_path, files, ReferenceConfig(packages=PACKAGES, exclude=["shop.excluded"]))

    assert list(reference.modules) == snapshot(["shop", "shop.cart"])
    assert list(reference.symbols) == snapshot(["shop.exported", "shop.cart.documented", "shop.cart.Cart"])


def test_documenting_one_field_lists_neither_the_other_fields_nor_the_constructor(tmp_path: Path) -> None:
    """Listing them would make them public API under VERSIONING.md."""
    source = """
        from dataclasses import dataclass

        @dataclass
        class Receipt:
            "Proof of payment."
            total: int
            "The amount in cents."
            database_row: int
            _cache: int
            "Private, although it has a docstring."
    """
    reference = load(tmp_path, {"shop/cart.py": source})

    assert signatures(reference) == snapshot({"Receipt": "class Receipt", "Receipt.total": "total: int"})
    assert render(reference)["/api/shop/cart/Receipt/"].markdown == snapshot("""\
# Receipt

```python
from shop.cart import Receipt
```

Proof of payment.

## Fields

- `total: int` (required) The amount in cents.

This class has other fields, which are listed only in its source.
""")


def test_a_constructor_lists_only_the_parameters_that_the_docstring_describes(tmp_path: Path) -> None:
    """`...` replaces the others, so that no parameter appears to be in the wrong position."""
    source = """
        class Cart:
            '''Holds items.

            Args:
                owner: The customer.
                coupon: A discount code.
                tax: The rate.
            '''
            def __init__(self, owner, pool=None, lock=None, coupon=None, *, clock=None, tax=0): ...
    """

    assert signatures(load(tmp_path, {"shop/cart.py": source})) == snapshot(
        {"Cart": "class Cart(owner, ..., coupon = None, *, tax = 0, ...)"}
    )


def test_the_configuration_lists_undocumented_constructors_and_fields(tmp_path: Path) -> None:
    """A class that the configuration doesn't name lists neither, and has no Fields section."""
    source = """
        from dataclasses import dataclass

        @dataclass
        class Cart:
            "Users construct this."
            owner: str

        @dataclass
        class Receipt:
            "Users read this."
            total: int

        @dataclass
        class Row:
            "Only the shop uses this."
            key: int
    """
    config = ReferenceConfig(
        packages=PACKAGES,
        public_constructors=["shop.cart.Cart"],
        public_fields=["shop.cart.Receipt"],
    )
    reference = load(tmp_path, {"shop/cart.py": source}, config)

    assert signatures(reference) == snapshot(
        {
            "Cart": "class Cart(owner: str)",
            "Receipt": "class Receipt",
            "Row": "class Row",
            "Cart.owner": "owner: str",
            "Receipt.total": "total: int",
        }
    )
    assert list(render(reference)["/api/shop/cart/Row/"].headings) == []


def test_a_configured_class_that_does_not_exist_fails_the_build(tmp_path: Path) -> None:
    """Otherwise moving a class would remove its constructor from the reference with no error."""
    with pytest.raises(BuildError) as error:
        load(tmp_path, {}, ReferenceConfig(packages=PACKAGES, public_constructors=["shop.Cart"]))
    assert str(error.value) == snapshot("reference.public_constructors: shop.Cart is not in the API reference")


def test_a_top_level_export_lists_its_whole_constructor_unless_that_is_excluded(tmp_path: Path) -> None:
    """VERSIONING.md already covers the classes in a top-level `__all__`."""
    files = {
        "shop/__init__.py": 'from shop.cart import Cart, Session\n__all__ = ["Cart", "Session"]',
        "shop/cart.py": """
            class Cart:
                def __init__(self, owner: str, /, *items: str, _clock=None, **options: int): ...
            class Session:
                def __init__(self, connection): ...
        """,
    }
    config = ReferenceConfig(packages=PACKAGES, exclude=["shop.Session.__init__"])

    assert signatures(load(tmp_path, files, config)) == snapshot(
        {"Cart": "class Cart(owner: str, /, *items: str, **options: int)", "Session": "class Session"}
    )


def test_a_model_lists_inherited_fields_with_their_defaults_and_required_fields_first(tmp_path: Path) -> None:
    """Defaults and descriptions are read out of `Field(...)`, wherever it is written."""
    source = """
        from typing import Annotated
        from pydantic import BaseModel, Field

        __all__ = ["Book"]

        class Item(BaseModel):
            tags: list[str] = Field(default_factory=list)

        class Book(Item):
            stock: Annotated[int, Field(default=0)]
            title: str = Field(..., description="As printed on the cover.")
    """

    assert render(load(tmp_path, {"shop/__init__.py": source}))["/api/shop/Book/"].markdown == snapshot("""\
# Book

Inherits from `Item`

```python
from shop import Book
```

## Fields

- `title: str` (required) As printed on the cover.
- `tags: list[str] = list()`
- `stock: int = 0`
""")


def test_a_class_page_has_the_signature_and_docstring_sections_of_each_method(tmp_path: Path) -> None:
    """Deprecated methods come last, and a method links to the guides that use it."""
    source = """
        from typing_extensions import deprecated

        class Cart:
            @deprecated("Use `pay`.")
            def checkout(self) -> None:
                "Pay for the items."

            async def pay(self, card_number: str, *, currency: str = "GBP", send_receipt: bool = True) -> str:
                '''Pay for the items. The steps are:
                - Call :meth:`reserve`.
                - Charge ``card_number``.

                Args:
                    card_number: The card to charge.
                    currency: An ISO 4217 code.

                Returns:
                    A URL such as https://shop.test/1.

                Raises:
                    ValueError: The cart is empty.

                Example:
                    >>> await cart.pay("4242")
                '''
    """
    uses = [Link("Testing", "/testing/"), Link("Payments", "/payments/#first"), Link("Payments", "/payments/#second")]
    pages = render(load(tmp_path, {"shop/cart.py": source}), used_in={"shop.cart.Cart.pay": uses})

    assert pages["/api/shop/cart/Cart/"].markdown == snapshot("""\
# Cart

```python
from shop.cart import Cart
```

## Methods

### Cart.pay

```python
async def pay(
    card_number: str,
    *,
    currency: str = "GBP",
    send_receipt: bool = True,
) -> str
```

Pay for the items. The steps are:

- Call `reserve`.
- Charge `card_number`.

**Parameters**

- `card_number: str` (required) The card to charge.
- `currency: str = "GBP"` An ISO 4217 code.

**Returns**

A URL such as https://shop.test/1.

**Raises**

- `ValueError` The cart is empty.

**Example**

```python
>>> await cart.pay("4242")
```

Used in these guides: [Payments](https://docs.test/payments/#first), [Testing](https://docs.test/testing/)

### Cart.checkout

```python
def checkout() -> None
```

**Deprecated.** Use `pay`.

Pay for the items.
""")


def test_indented_text_in_a_docstring_is_code_only_after_a_colon_and_a_blank_line(tmp_path: Path) -> None:
    """A note's second paragraph and the second line of `Returns:` are also indented."""
    source = """
        def pay():
            '''Pay for the items::

                pay()

            !!! warning
                This charges the card.

                There are no refunds.

            Returns: The total
                in cents.
            '''
    """

    assert render(load(tmp_path, {"shop/cart.py": source}))["/api/shop/cart/"].markdown == snapshot("""\
# shop.cart

## Functions

### pay

```python
from shop.cart import pay

def pay()
```

Pay for the items:

```python
pay()
```

!!! warning
    This charges the card.

    There are no refunds.

**Returns**

The total
in cents.
""")


def test_signatures_and_docstrings_link_to_the_names_they_mention(tmp_path: Path) -> None:
    """Another project's names link to its site. Builtins and subscripts in code are left alone."""
    source = """
        from pathlib import Path

        class Cart:
            "A cart."

        def save(cart: Cart, to: Path) -> str:
            "Save a `Cart` as `rows[i][j]`. See [`shop`][] and [paths][pathlib.Path]."
    """
    external = {"pathlib.Path": "https://python.test/#Path", "str": "https://python.test/#str"}
    page = render(load(tmp_path, {"shop/cart.py": source}), external=external)["/api/shop/cart/"]

    assert links(page, "pre a") == snapshot([("Cart", "/api/shop/cart/Cart/"), ("Path", "https://python.test/#Path")])
    assert links(page, "p a") == snapshot(
        [("Cart", "/api/shop/cart/Cart/"), ("shop", "/api/shop/"), ("paths", "https://python.test/#Path")]
    )
    assert links(page, ".api-member .api-source") == snapshot([("Source", "https://source.test/shop/cart.py#L6-L7")])


def test_a_cross_reference_to_an_unlisted_name_fails_the_build(tmp_path: Path) -> None:
    """Otherwise the page would show the brackets as text."""
    reference = load(tmp_path, {"shop/cart.py": 'def save(): "See [`load`][shop.cart.load]."'})

    with pytest.raises(BuildError) as error:
        render(reference)
    assert str(error.value) == snapshot("shop.cart.save: shop.cart.load is not in the API reference")


def test_a_module_page_forwards_the_anchors_of_its_classes_to_their_own_pages(tmp_path: Path) -> None:
    """Links such as `/api/shop/#shop.Cart.pay` keep working, and without JavaScript they land on the class's row."""
    files = {
        "shop/__init__.py": 'from shop.cart import Cart\n__all__ = ["Cart"]',
        "shop/cart.py": 'class Cart:\n    def pay(self): "Pay."',
    }
    page = render(load(tmp_path, files))["/api/shop/"]

    assert page.moved == snapshot(
        {"shop.Cart": "/api/shop/cart/Cart/", "shop.Cart.pay": "/api/shop/cart/Cart/#shop.cart.Cart.pay"}
    )
    assert [span["id"] for span in BeautifulSoup(page.html, "html.parser").select("dt [id]")] == list(page.moved)


def test_the_import_line_is_the_one_the_examples_use_or_else_the_shortest(tmp_path: Path) -> None:
    """A name from a mirrored package is always imported through the mirror."""
    files = {
        "shop/__init__.py": 'from shop.cart import Cart, Coupon\n__all__ = ["Cart", "Coupon"]',
        "shop/cart.py": 'class Cart: "Docs."\nclass Coupon: "Docs."',
        "shop_types/__init__.py": 'class Price: "Docs."',
        "docs_src/coupon.py": "from shop.cart import Coupon",
    }
    config = ReferenceConfig(packages=[*PACKAGES, Path("shop_types")], mirrors={"shop.types": "shop_types"})

    assert [symbol.import_line for symbol in load(tmp_path, files, config).symbols.values()] == snapshot(
        ["from shop import Cart", "from shop.cart import Coupon", "from shop.types import Price"]
    )


def test_the_published_inventory_lists_every_import_path_and_is_downloaded_once(tmp_path: Path) -> None:
    """The second build reads the inventory from the cache."""
    files = {
        "shop/__init__.py": 'from shop.cart import Cart\n__all__ = ["Cart"]',
        "shop/cart.py": 'class Cart:\n    def pay(self): "Pay."',
    }
    responses = [httpx2.Response(200, content=write_inventory(load(tmp_path, files), "Shop"))]
    transport = httpx2.MockTransport(lambda request: responses.pop())

    first = load_inventories(["https://docs.test/objects.inv"], tmp_path, transport)
    assert first == snapshot(
        {
            "shop": "https://docs.test/api/shop/#shop",
            "shop.Cart": "https://docs.test/api/shop/cart/Cart/",
            "shop.Cart.pay": "https://docs.test/api/shop/cart/Cart/#shop.cart.Cart.pay",
            "shop.cart": "https://docs.test/api/shop/cart/#shop.cart",
            "shop.cart.Cart": "https://docs.test/api/shop/cart/Cart/",
            "shop.cart.Cart.pay": "https://docs.test/api/shop/cart/Cart/#shop.cart.Cart.pay",
        }
    )
    assert load_inventories(["https://docs.test/objects.inv"], tmp_path, transport) == first


@pytest.mark.parametrize("status", [200, 404])
def test_an_inventory_that_cannot_be_read_fails_the_build_and_is_not_cached(tmp_path: Path, status: int) -> None:
    """Otherwise the site would silently lose its links to that project."""
    transport = httpx2.MockTransport(lambda request: httpx2.Response(status, text="Not an inventory"))

    with pytest.raises(BuildError) as error:
        load_inventories(["https://docs.test/objects.inv"], tmp_path, transport)
    # The rest of the message comes from httpx2 or zlib.
    assert str(error.value).startswith("Could not load https://docs.test/objects.inv:")
    assert list(tmp_path.iterdir()) == []


def test_a_name_in_an_example_is_linked_by_its_inferred_type(tmp_path: Path) -> None:
    """The example's own `pay` method has the same name as a documented one, and gets no link."""
    finder = SymbolFinder(load(tmp_path, {"shop/cart.py": 'class Cart:\n    def pay(self): "Pay."'}))
    code = dedent("""
        from shop.cart import Cart

        class Employer:
            def pay(self): ...

        basket = Cart()
        basket.pay()
        Employer().pay()
    """)

    found = [(code[:start].rpartition("\n")[2], code[start:end], path) for start, end, path in finder.find(code)]
    assert found == snapshot(
        [
            ("from shop.cart import ", "Cart", "shop.cart.Cart"),
            ("basket = ", "Cart", "shop.cart.Cart"),
            ("basket.", "pay", "shop.cart.Cart.pay"),
        ]
    )


def test_a_name_is_linked_when_another_copy_of_its_package_is_installed(tmp_path: Path) -> None:
    """The documented `mcp` package here is not the installed one, as in a second checkout."""
    files = {"src/mcp/__init__.py": 'class Cart: "Docs."'}
    finder = SymbolFinder(load(tmp_path, files, ReferenceConfig(packages=[Path("src/mcp")])))

    assert [path for _, _, path in finder.find("from mcp import Cart")] == ["mcp.Cart"]
