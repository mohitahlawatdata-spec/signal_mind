"""Every table, for migrations and tests. Other code imports a table from its module."""

from signalmind import accounts, briefs, delivery, events, jobs, llm, sources
from signalmind.db import Base

__all__ = ["METADATA", "accounts", "briefs", "delivery", "events", "jobs", "llm", "sources"]

METADATA = Base.metadata
