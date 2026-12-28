"""The key in an email's links. It says which email they came from, and proves it."""

import hmac
import re
from dataclasses import dataclass
from typing import Self
from uuid import UUID

from signalmind.db import WorkspaceSession
from signalmind.delivery.tables import Delivery

_KEY = re.compile(r"([0-9a-f]{32})\.([0-9a-f]{32})\.([0-9a-f]{64})")


@dataclass(frozen=True)
class LinkKey:
    workspace_id: UUID
    delivery_id: UUID
    secret: str

    @classmethod
    def of(cls, delivery: Delivery) -> Self:
        return cls(delivery.workspace_id, delivery.id, delivery.link_secret)

    @classmethod
    def parse(cls, key: str) -> Self | None:
        found = _KEY.fullmatch(key)
        return cls(UUID(found[1]), UUID(found[2]), found[3]) if found else None

    def __str__(self) -> str:
        return f"{self.workspace_id.hex}.{self.delivery_id.hex}.{self.secret}"

    async def open(self, session: WorkspaceSession) -> Delivery | None:
        """The email it belongs to, if the key is genuine. The session is in its workspace."""
        delivery = await session.get(Delivery, self.delivery_id)
        if delivery and hmac.compare_digest(delivery.link_secret, self.secret):
            return delivery
        return None
