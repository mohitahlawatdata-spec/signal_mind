"""What a person can take away, and how everything about them is deleted.

`export` copies every private table, found from the table definitions, so a new one is included
by itself. `leaving` calls one database function that deletes the account in one transaction.

For someone who writes to us instead of using the Settings page:

    python -m signalmind.privacy export someone@example.com > their-data.json
    python -m signalmind.privacy delete someone@example.com
"""

from signalmind.privacy.export import NOT_EXPORTED, export_account
from signalmind.privacy.leaving import Deleted, delete_account
from signalmind.privacy.routes import router as privacy_router

__all__ = ["NOT_EXPORTED", "Deleted", "delete_account", "export_account", "privacy_router"]
