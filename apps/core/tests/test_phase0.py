import pytest
from django.conf import settings
from django.urls import reverse

from apps.core.formatting import format_inr, format_inr_lakh
from apps.core.location_cookies import LOCATION_COOKIE_NAME
from apps.core.models import City, State


def test_database_is_postgresql():
    engine = settings.DATABASES["default"]["ENGINE"]
    assert "postgresql" in engine


def test_inr_formatting():
    assert format_inr(450000) == "₹4,50,000"
    assert format_inr(85000) == "₹85,000"
    assert format_inr(1250000) == "₹12,50,000"
    assert format_inr(950) == "₹950"
    assert format_inr_lakh(450000) == "₹4.5 Lakh"
    assert format_inr_lakh(1180000) == "₹11.8 Lakh"
    assert format_inr_lakh(85000) == "₹85,000"


@pytest.mark.django_db
def test_indian_states_and_cities_seeded():
    # 28 states + 8 union territories = 36
    assert State.objects.count() == 36
    assert State.objects.filter(is_union_territory=True).count() == 8
    assert City.objects.count() > 100
    assert City.objects.filter(is_popular=True).count() >= 10


@pytest.mark.django_db
def test_home_page_renders_with_design_system_and_all_india_default(client):
    response = client.get(reverse("core:home"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "SecondRide" in html
    assert "All India" in html
    assert "Never pay in advance. Inspect first, then pay." in html
    assert "Latest listings" in html
    assert "Browse by vehicle type" in html
    assert "Popular cities" in html
    assert "Browse by state" in html
    assert "How SecondRide works" in html
    assert "Built to be trusted" in html


@pytest.mark.django_db
def test_location_cookie_persistence_and_reset(client):
    state = State.objects.order_by("name").first()
    city = state.cities.order_by("name").first()

    # Set State + City
    response = client.post(
        reverse("core:set_location"),
        {"state": state.pk, "city": city.pk},
        follow=True,
    )
    assert response.status_code == 200
    assert LOCATION_COOKIE_NAME in client.cookies
    assert f"{city.name}, {state.name}" in response.content.decode("utf-8")

    # Reset to All India (including when form still submits existing state/city values)
    reset_response = client.post(
        reverse("core:set_location"),
        {"state": state.pk, "city": city.pk, "reset": "1"},
        follow=True,
    )
    assert reset_response.status_code == 200
    assert "All India" in reset_response.content.decode("utf-8")


@pytest.mark.django_db
def test_location_rejects_mismatched_city_and_state(client):
    states = list(State.objects.order_by("name")[:2])
    first_state, second_state = states[0], states[1]
    second_city = second_state.cities.first()

    response = client.post(
        reverse("core:set_location"),
        {"state": first_state.pk, "city": second_city.pk},
        HTTP_ACCEPT="application/json",
    )
    assert response.status_code == 400
    assert response.json()["ok"] is False


@pytest.mark.django_db
def test_city_list_json_endpoint(client):
    state = State.objects.order_by("name").first()
    response = client.get(reverse("core:city_list"), {"state": state.pk})
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["cities"]) == state.cities.count()


@pytest.mark.django_db
def test_error_and_placeholder_pages(client):
    for route_name in (
        "listings:browse",
        "core:favorites",
        "accounts:login",
    ):
        resp = client.get(reverse(route_name))
        assert resp.status_code == 200

    resp_404 = client.get(reverse("core:preview_404"))
    assert resp_404.status_code == 404
    assert "404" in resp_404.content.decode("utf-8")

    resp_500 = client.get(reverse("core:preview_500"))
    assert resp_500.status_code == 500
    assert "500" in resp_500.content.decode("utf-8")
