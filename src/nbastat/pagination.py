from __future__ import annotations

from typing import Callable, Generic, Iterator, List, Optional, TypeVar

from .models import Pagination

T = TypeVar("T")


class Page(Generic[T]):
    """One page of a paginated list.

    Iterating a `Page` yields only its own items; `len()` and indexing work on them too.
    Use `iter_all()` to walk every page from this one onward.

    Attributes:
        items (list): The records on this page.
        meta (Pagination): Paging metadata from the response.
        request_id (str | None): The API's ID for the request that returned this page.

    Example:
        ```python
        page = client.player_movements.list(transaction_type="Trade", per_page=100)
        print(page.total, "trades")
        for trade in page.iter_all():
            print(trade.transaction_date, trade.player_name)
        ```
    """

    def __init__(
        self,
        items: List[T],
        meta: Pagination,
        request_id: Optional[str],
        fetch_page: Callable[[int], "Page[T]"],
    ) -> None:
        self.items = items
        self.meta = meta
        self.request_id = request_id
        self._fetch_page = fetch_page

    @property
    def page(self) -> int:
        """This page's number, starting at 1."""
        return self.meta.page

    @property
    def total(self) -> int:
        """Total number of records across all pages."""
        return self.meta.total

    @property
    def total_pages(self) -> int:
        """Number of pages at this `per_page`."""
        return self.meta.total_pages

    @property
    def has_next(self) -> bool:
        """Whether there is a page after this one."""
        return self.meta.page < self.meta.total_pages

    def next_page(self) -> Optional["Page[T]"]:
        """Fetch the next page (one request), or return `None` on the last page."""
        return self._fetch_page(self.meta.page + 1) if self.has_next else None

    def iter_all(self) -> Iterator[T]:
        """Yield the items on this page and every following page.

        Pages are fetched lazily, one request each, as the iteration reaches them.
        """
        page: Optional[Page[T]] = self
        while page is not None:
            yield from page.items
            page = page.next_page()

    def __iter__(self) -> Iterator[T]:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int) -> T:
        return self.items[index]

    def __repr__(self) -> str:
        return f"Page(page={self.meta.page}/{self.meta.total_pages}, items={len(self.items)}, total={self.meta.total})"
