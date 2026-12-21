"""Thread-safe in-memory item store.

Deliberately simple: the focus of this repository is the delivery pipeline,
not persistence. State is per process, which is acceptable for a demo but not
for multiple replicas (see README, "Limitations").
"""

import threading
import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    quantity: int
    price_cents: int


class ItemStore:
    def __init__(self) -> None:
        self._items: dict[str, Item] = {}
        self._lock = threading.Lock()

    def list(self) -> list[Item]:
        with self._lock:
            return list(self._items.values())

    def get(self, item_id: str) -> Item | None:
        with self._lock:
            return self._items.get(item_id)

    def create(self, name: str, quantity: int, price_cents: int) -> Item:
        item = Item(id=str(uuid.uuid4()), name=name, quantity=quantity, price_cents=price_cents)
        with self._lock:
            self._items[item.id] = item
        return item

    def delete(self, item_id: str) -> bool:
        with self._lock:
            return self._items.pop(item_id, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def ping(self) -> bool:
        """Readiness hook. A real backend would check its database connection here."""
        return True
