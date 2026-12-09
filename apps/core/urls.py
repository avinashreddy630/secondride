from django.urls import path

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
        PlaceholderSectionView.as_view(
            section_title="Browse Used Bikes & Cars",
            section_description=(
                "Search and filter verified used bikes and cars across all Indian states and cities."
            ),
            phase_label="Phase 2: Listings, search & filters",
        ),
        name="browse",
    ),
    path(
        "sell/",
        PlaceholderSectionView.as_view(
            section_title="Sell Your Bike or Car",
            section_description=(
                "Upload vehicle photos, specs, and asking price in INR. Buyers message you privately inside SecondRide."
            ),
            phase_label="Phase 2: Listings, search & filters",
        ),
        name="sell",
    ),
    path(
        "my-listings/",
        PlaceholderSectionView.as_view(
            section_title="My Listings",
            section_description=(
                "Manage your active, paused, and sold bike and car listings in one place."
            ),
            phase_label="Phase 2: Listings, search & filters",
        ),
        name="my_listings",
    ),
    path(
        "messages/",
        PlaceholderSectionView.as_view(
            section_title="Messages",
            section_description=(
                "Chat privately with verified buyers and sellers without sharing phone numbers."
            ),
            phase_label="Phase 3: In-site private chat",
        ),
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
