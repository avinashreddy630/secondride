"""Queryset filtering, PostgreSQL full-text search, and sorting for vehicle listings."""

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F, Prefetch, Q, QuerySet

from apps.listings.models import Listing, ListingImage

SORT_CHOICES = (
    ("newest", "Newest first"),
    ("price_asc", "Price: Low to High"),
    ("price_desc", "Price: High to Low"),
    ("year_desc", "Year: Newest first"),
    ("km_asc", "Kilometres: Lowest first"),
)

SORT_ORDER_MAP = {
    "newest": ("-created_at", "-id"),
    "price_asc": ("price", "-created_at"),
    "price_desc": ("-price", "-created_at"),
    "year_desc": ("-year", "-created_at"),
    "km_asc": ("km_driven", "-created_at"),
}


def get_base_listings_queryset(*, include_all_statuses: bool = False) -> QuerySet[Listing]:
    """Return an optimized Listing queryset with related entities and ordered images prefetched."""
    qs = Listing.objects.select_related(
        "seller",
        "brand",
        "model",
        "state",
        "city",
        "registration_state",
    ).prefetch_related(
        Prefetch("images", queryset=ListingImage.objects.order_by("position", "id")),
        "documents",
    )
    if not include_all_statuses:
        qs = qs.filter(
            status=Listing.Status.ACTIVE,
            is_hidden_by_reports=False,
            seller__is_active=True,
        )
    return qs


def _parse_int(value: str | None) -> int | None:
    cleaned = (value or "").strip()
    if cleaned.isdigit():
        return int(cleaned)
    return None


def filter_listings(params, *, queryset: QuerySet[Listing] | None = None) -> QuerySet[Listing]:
    """Apply browse filters, PostgreSQL full-text search, and sort order from query params."""
    qs = queryset if queryset is not None else get_base_listings_queryset()

    vehicle_type = (params.get("vehicle_type") or "").strip().lower()
    if vehicle_type in {"bike", "car"}:
        qs = qs.filter(vehicle_type=vehicle_type)

    brand_id = _parse_int(params.get("brand"))
    if brand_id is not None:
        qs = qs.filter(brand_id=brand_id)

    model_id = _parse_int(params.get("model"))
    if model_id is not None:
        qs = qs.filter(model_id=model_id)

    state_id = _parse_int(params.get("state"))
    if state_id is not None:
        qs = qs.filter(state_id=state_id)

    city_id = _parse_int(params.get("city"))
    if city_id is not None:
        qs = qs.filter(city_id=city_id)

    min_price = _parse_int(params.get("min_price"))
    if min_price is not None:
        qs = qs.filter(price__gte=min_price)

    max_price = _parse_int(params.get("max_price"))
    if max_price is not None:
        qs = qs.filter(price__lte=max_price)

    min_year = _parse_int(params.get("min_year"))
    if min_year is not None:
        qs = qs.filter(year__gte=min_year)

    max_year = _parse_int(params.get("max_year"))
    if max_year is not None:
        qs = qs.filter(year__lte=max_year)

    max_km = _parse_int(params.get("max_km"))
    if max_km is not None:
        qs = qs.filter(km_driven__lte=max_km)

    fuel = (params.get("fuel") or "").strip().lower()
    if fuel in {choice.value for choice in Listing.FuelType}:
        qs = qs.filter(fuel=fuel)

    transmission = (params.get("transmission") or "").strip().lower()
    if transmission in {choice.value for choice in Listing.TransmissionType}:
        qs = qs.filter(transmission=transmission)

    owners = _parse_int(params.get("owners"))
    if owners in {1, 2, 3}:
        if owners == 3:
            qs = qs.filter(owners__gte=3)
        else:
            qs = qs.filter(owners=owners)

    query_text = (params.get("q") or "").strip()
    if query_text:
        search_query = SearchQuery(query_text, search_type="websearch", config="english")
        qs = qs.annotate(search_rank=SearchRank(F("search_vector"), search_query)).filter(
            Q(search_vector=search_query)
            | Q(brand__name__icontains=query_text)
            | Q(model__name__icontains=query_text)
            | Q(variant__icontains=query_text)
        )

    sort_key = (params.get("sort") or "newest").strip()
    order_fields = SORT_ORDER_MAP.get(sort_key, SORT_ORDER_MAP["newest"])
    return qs.order_by(*order_fields)
