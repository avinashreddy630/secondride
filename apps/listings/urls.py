from django.urls import path

from apps.listings.views import (
    BrandListAPIView,
    BrowseListingsView,
    CreateListingView,
    DeleteListingView,
    EditListingView,
    ListingDetailView,
    MarkListingSoldView,
    MyListingsView,
    RenewListingView,
    VehicleModelListAPIView,
)
from apps.trust.views import ReportListingView

app_name = "listings"

urlpatterns = [
    path("", BrowseListingsView.as_view(), name="browse"),
    path("create/", CreateListingView.as_view(), name="create"),
    path("mine/", MyListingsView.as_view(), name="my_listings"),
    path("<int:pk>/", ListingDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", EditListingView.as_view(), name="edit"),
    path("<int:pk>/mark-sold/", MarkListingSoldView.as_view(), name="mark_sold"),
    path("<int:pk>/renew/", RenewListingView.as_view(), name="renew"),
    path("<int:pk>/delete/", DeleteListingView.as_view(), name="delete"),
    path("<int:pk>/report/", ReportListingView.as_view(), name="report"),
    path("api/brands/", BrandListAPIView.as_view(), name="api_brands"),
    path("api/models/", VehicleModelListAPIView.as_view(), name="api_models"),
]
