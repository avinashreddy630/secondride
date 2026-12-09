from django.contrib import messages
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import TemplateView

from apps.core.forms import LocationSelectionForm
from apps.core.location_cookies import (
    LOCATION_COOKIE_MAX_AGE,
    LOCATION_COOKIE_NAME,
    encode_location_cookie,
)
from apps.core.models import City


class HomeView(TemplateView):
    """Landing page showcasing SecondRide's layout, search preview, and trust pillars."""

    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Placeholder sample cards for Phase 0 visual layout only (replaced by DB listings in Phase 2).
        context["preview_listings"] = [
            {
                "vehicle_type": "Car",
                "title": "2021 Maruti Suzuki Swift VXi",
                "price": 545000,
                "year": 2021,
                "km_driven": "28,400 km",
                "fuel": "Petrol",
                "transmission": "Manual",
                "location_hint": "Pan-India Listings",
                "verified_seller": True,
                "badge": "Preview",
            },
            {
                "vehicle_type": "Bike",
                "title": "2022 Royal Enfield Classic 350",
                "price": 175000,
                "year": 2022,
                "km_driven": "11,200 km",
                "fuel": "Petrol",
                "transmission": "5-Speed",
                "location_hint": "Verified Sellers",
                "verified_seller": True,
                "badge": "Preview",
            },
            {
                "vehicle_type": "Car",
                "title": "2020 Hyundai Creta SX Diesel",
                "price": 1180000,
                "year": 2020,
                "km_driven": "44,900 km",
                "fuel": "Diesel",
                "transmission": "Automatic",
                "location_hint": "Direct Chat Only",
                "verified_seller": True,
                "badge": "Preview",
            },
        ]
        return context


class SetLocationView(View):
    """Persist the user's preferred State/City (or All India) in a cookie."""

    def post(self, request: HttpRequest) -> HttpResponse:
        wants_json = "application/json" in request.headers.get("Accept", "")
        if request.POST.get("reset") == "1":
            state = None
            city = None
        else:
            form = LocationSelectionForm(request.POST)
            if not form.is_valid():
                if wants_json:
                    return JsonResponse({"ok": False, "errors": form.errors}, status=400)
                messages.error(request, "Please select a valid state and city.")
                return redirect(self._get_safe_redirect_url(request))

            state = form.cleaned_data.get("state")
            city = form.cleaned_data.get("city")

        cookie_value = encode_location_cookie(state, city)

        if city and state:
            label = f"{city.name}, {state.name}"
        elif state:
            label = state.name
        else:
            label = "All India"

        if wants_json:
            response: HttpResponse = JsonResponse(
                {
                    "ok": True,
                    "label": label,
                    "state_id": state.pk if state else None,
                    "city_id": city.pk if city else None,
                }
            )
        else:
            messages.success(request, f"Location updated to {label}.")
            response = redirect(self._get_safe_redirect_url(request))

        if cookie_value:
            response.set_cookie(
                LOCATION_COOKIE_NAME,
                cookie_value,
                max_age=LOCATION_COOKIE_MAX_AGE,
                httponly=True,
                samesite="Lax",
            )
        else:
            response.delete_cookie(LOCATION_COOKIE_NAME)

        return response

    @staticmethod
    def _get_safe_redirect_url(request: HttpRequest) -> str:
        next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or ""
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return next_url
        return reverse("core:home")


class CityListView(View):
    """Return cities for a given State ID as JSON for dynamic State -> City dropdowns."""

    def get(self, request: HttpRequest) -> JsonResponse:
        state_id = request.GET.get("state", "").strip()
        if not state_id.isdigit():
            return JsonResponse({"cities": []})
        cities = list(City.objects.filter(state_id=int(state_id)).values("id", "name", "slug"))
        return JsonResponse({"cities": cities})


class PlaceholderSectionView(TemplateView):
    """Phase 0 placeholder for upcoming sections (Browse, Sell, Login/Account)."""

    template_name = "core/placeholder.html"
    section_title = "Coming Soon"
    section_description = "This section will be activated in an upcoming phase."
    phase_label = "Upcoming Phase"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["section_title"] = self.section_title
        context["section_description"] = self.section_description
        context["phase_label"] = self.phase_label
        return context


def custom_404_view(request: HttpRequest, exception=None) -> HttpResponse:
    return render(request, "404.html", status=404)


def custom_500_view(request: HttpRequest) -> HttpResponse:
    return render(request, "500.html", status=500)
