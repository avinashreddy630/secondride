"""Cookie helpers for storing and resolving the user's selected Indian location."""

from dataclasses import dataclass

from apps.core.models import City, State

LOCATION_COOKIE_NAME = "sr_location"
LOCATION_COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days


@dataclass(frozen=True)
class ResolvedLocation:
    state: State | None = None
    city: City | None = None

    @property
    def label(self) -> str:
        if self.city and self.state:
            return f"{self.city.name}, {self.state.name}"
        if self.state:
            return self.state.name
        return "All India"

    @property
    def is_all_india(self) -> bool:
        return self.state is None and self.city is None


def encode_location_cookie(state: State | None, city: City | None) -> str:
    """Encode selected State and optional City IDs into a compact cookie string."""
    if not state:
        return ""
    city_part = str(city.pk) if city else ""
    return f"{state.pk}:{city_part}"


def resolve_location_from_request(request) -> ResolvedLocation:
    """Resolve the current location from the request cookie, defaulting to All India."""
    raw = request.COOKIES.get(LOCATION_COOKIE_NAME, "").strip()
    if not raw or ":" not in raw:
        return ResolvedLocation()

    state_raw, city_raw = raw.split(":", 1)
    if not state_raw.isdigit():
        return ResolvedLocation()

    state = State.objects.filter(pk=int(state_raw)).first()
    if not state:
        return ResolvedLocation()

    city = None
    if city_raw.isdigit():
        city = City.objects.filter(pk=int(city_raw), state=state).first()

    return ResolvedLocation(state=state, city=city)
