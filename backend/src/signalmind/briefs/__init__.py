"""What a user is shown: ranking, project matches and composed briefs.

`compose_brief` chooses the items of one member's next brief, and `delivery` calls it:

- `ranking` scores an event for a member, with weights from the settings.
- `components` finds the parts of a project that an event names, without a model.
- `matching` asks the small model what an event means for the member's projects.
- `compose` reads, chooses and words the items, and saves the project matches.
"""

from signalmind.briefs.compose import compose_brief
from signalmind.briefs.feedback import clear_rating, rate_event
from signalmind.briefs.links import router as links_router
from signalmind.briefs.routes import router
from signalmind.briefs.tables import (
    Brief,
    BriefItem,
    BriefStatus,
    Feedback,
    FeedbackChannel,
    Rating,
    Recommendation,
    RecommendationChange,
    RecommendationStatus,
    SavedItem,
    Visit,
)

__all__ = [
    "Brief",
    "BriefItem",
    "BriefStatus",
    "Feedback",
    "FeedbackChannel",
    "Rating",
    "Recommendation",
    "RecommendationChange",
    "RecommendationStatus",
    "SavedItem",
    "Visit",
    "clear_rating",
    "compose_brief",
    "links_router",
    "rate_event",
    "router",
]
