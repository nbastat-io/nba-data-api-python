from __future__ import annotations

from typing import Callable, Generic, Iterator, List, Optional, TypeVar

from .models import Pagination

T = TypeVar("T")


class Page(Generic[T]):
    """One page of a paginated list.

    Iterating a `Page` yields only its own items. Use `iter_all()` to walk every
    page from this one onward, fetching the next page as needed.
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
        return self.meta.page

    @property
    def total(self) -> int:
        return self.meta.total

    @property
    def total_pages(self) -> int:
        return self.meta.total_pages

    @property
    def has_next(self) -> bool:
        return self.meta.page < self.meta.total_pages

    def next_page(self) -> Optional["Page[T]"]:
        return self._fetch_page(self.meta.page + 1) if self.has_next else None

    def iter_all(self) -> Iterator[T]:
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
