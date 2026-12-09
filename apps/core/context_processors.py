"""Shared template context for SecondRide layout, navigation, and safety notices."""

from django.db.utils import OperationalError, ProgrammingError

from apps.core.location_cookies import ResolvedLocation, resolve_location_from_request
from apps.core.models import City, State

SAFETY_NOTICE = "Never pay in advance. Inspect first, then pay."


def site_context(request):
    """Provide pan-India location picker state and global safety messaging to all templates."""
    try:
        states = list(State.objects.all())
        current_location = resolve_location_from_request(request)
        current_cities = (
            list(City.objects.filter(state=current_location.state))
            if current_location.state
            else []
        )
    except (OperationalError, ProgrammingError):
        # Allow error pages or initial setup commands to render before migrations complete.
        states = []
        current_location = ResolvedLocation()
        current_cities = []

    return {
        "location_states": states,
        "location_cities": current_cities,
        "current_location": current_location,
        "safety_notice": SAFETY_NOTICE,
    }
