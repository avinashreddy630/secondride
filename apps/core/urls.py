from django.urls import path
from django.views.generic import RedirectView

from .views import (
    CityListView,
    HomeView,
    PlaceholderSectionView,
    SetLocationView,
    custom_404_view,
    custom_500_view,
)

app_name = "core"

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("location/set/", SetLocationView.as_view(), name="set_location"),
    path("location/cities/", CityListView.as_view(), name="city_list"),
    path(
        "browse/",
        RedirectView.as_view(pattern_name="listings:browse", query_string=True),
        name="browse",
    ),
    path(
        "sell/",
        RedirectView.as_view(pattern_name="listings:create"),
        name="sell",
    ),
    path(
        "my-listings/",
        RedirectView.as_view(pattern_name="listings:my_listings"),
        name="my_listings",
    ),
    path(
        "messages/",
        RedirectView.as_view(pattern_name="chat:inbox"),
        name="messages_inbox",
    ),
    path(
        "favorites/",
        PlaceholderSectionView.as_view(
            section_title="Favorites",
            section_description="Keep track of saved bikes and cars you want to compare or inspect.",
            phase_label="Phase 5: Engagement & notifications",
        ),
        name="favorites",
    ),
    path("404-preview/", custom_404_view, name="preview_404"),
    path("500-preview/", custom_500_view, name="preview_500"),
]
