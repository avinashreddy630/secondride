import io
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from PIL.TiffImagePlugin import IFDRational

from apps.accounts.models import User
from apps.core.models import City, State
from apps.listings.models import Brand, Listing, ListingImage, VehicleModel


def _make_jpeg_with_exif(
    filename: str = "vehicle.jpg",
    size: tuple[int, int] = (2000, 1500),
) -> SimpleUploadedFile:
    img = Image.new("RGB", size, color=(30, 90, 200))
    exif = Image.Exif()
    exif[0x010F] = "CameraMaker"  # Make
    exif[0x0110] = "PhoneModel"  # Model
    exif.get_ifd(0x8825)[1] = "N"
    exif.get_ifd(0x8825)[2] = (IFDRational(19, 1), IFDRational(4, 1), IFDRational(33, 1))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return SimpleUploadedFile(filename, buf.getvalue(), content_type="image/jpeg")


def _create_seller(email: str, phone: str, *, verified: bool = True) -> User:
    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    return User.objects.create_user(
        email=email,
        password="StrongPassword!123",
        full_name="Test Seller",
        phone=phone,
        state=state,
        city=city,
        is_email_verified=verified,
        is_phone_verified=verified,
    )


def _create_listing(seller: User, **overrides) -> Listing:
    state = overrides.pop("state", None) or State.objects.get(code="MH")
    city = overrides.pop("city", None) or state.cities.order_by("name").first()
    vehicle_type = overrides.pop("vehicle_type", "car")
    default_brand_name = "Maruti Suzuki" if vehicle_type == "car" else "Royal Enfield"
    default_model_name = "Swift" if vehicle_type == "car" else "Classic 350"
    brand = overrides.pop("brand", None) or Brand.objects.get(name=default_brand_name)
    model = overrides.pop("model", None) or VehicleModel.objects.get(
        brand=brand, vehicle_type=vehicle_type, name=default_model_name
    )
    defaults = {
        "seller": seller,
        "vehicle_type": vehicle_type,
        "brand": brand,
        "model": model,
        "variant": "VXi",
        "year": 2021,
        "km_driven": 25000,
        "owners": 1,
        "fuel": "petrol",
        "transmission": "manual",
        "color": "White",
        "registration_state": state,
        "price": 525000,
        "price_negotiable": True,
        "state": state,
        "city": city,
        "area": "Bandra",
        "description": "Single owner well maintained vehicle with service book.",
        "status": Listing.Status.ACTIVE,
    }
    defaults.update(overrides)
    return Listing.objects.create(**defaults)


@pytest.mark.django_db
def test_brands_models_and_popular_cities_seeded():
    for expected_brand in (
        "Maruti Suzuki",
        "Hyundai",
        "Tata",
        "Honda",
        "Toyota",
        "Mahindra",
        "Hero",
        "Bajaj",
        "TVS",
        "Royal Enfield",
        "Yamaha",
        "Suzuki",
    ):
        assert Brand.objects.filter(name=expected_brand).exists()
    assert VehicleModel.objects.count() >= 60
    assert City.objects.filter(is_popular=True, name="Mumbai").exists()


@pytest.mark.django_db
def test_create_listing_permissions_and_exif_stripping(client, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path

    # 1. Anonymous user redirected to login
    anon_resp = client.get(reverse("listings:create"))
    assert anon_resp.status_code == 302
    assert reverse("accounts:login") in anon_resp.url

    # 2. Unverified phone user redirected to verify_phone
    unverified = _create_seller("unverified@example.com", "9876500001", verified=False)
    client.force_login(unverified)
    unver_resp = client.get(reverse("listings:create"))
    assert unver_resp.status_code == 302
    assert unver_resp.url == reverse("accounts:verify_phone")

    # 3. Verified seller creates listing with photos (EXIF stripped, resized, thumbnail created)
    verified = _create_seller("verified@example.com", "9876500002", verified=True)
    client.force_login(verified)

    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    brand = Brand.objects.get(name="Maruti Suzuki")
    v_model = VehicleModel.objects.get(brand=brand, vehicle_type="car", name="Swift")

    photo1 = _make_jpeg_with_exif("front.jpg", size=(2400, 1800))
    photo2 = _make_jpeg_with_exif("side.jpg", size=(1200, 900))

    create_resp = client.post(
        reverse("listings:create"),
        {
            "vehicle_type": "car",
            "brand": brand.pk,
            "model": v_model.pk,
            "variant": "ZXi",
            "year": 2022,
            "km_driven": 18500,
            "owners": 1,
            "fuel": "petrol",
            "transmission": "manual",
            "color": "Red",
            "registration_state": state.pk,
            "price": 620000,
            "price_negotiable": "on",
            "state": state.pk,
            "city": city.pk,
            "area": "Andheri",
            "description": "Spotless Swift ZXi with company service record.",
            "status": "active",
            "photos": [photo1, photo2],
        },
        follow=True,
    )
    assert create_resp.status_code == 200
    listing = Listing.objects.get(seller=verified, variant="ZXi")
    assert 59 <= (listing.expires_at - listing.created_at).days <= 61

    images = list(listing.images.order_by("position"))
    assert len(images) == 2
    assert images[0].position == 0
    assert images[1].position == 1

    # Verify resized and EXIF/GPS completely stripped
    with Image.open(images[0].image.path) as saved_main:
        assert saved_main.width <= 1600
        assert saved_main.height <= 1200
        assert len(saved_main.getexif()) == 0
    with Image.open(images[0].thumbnail.path) as saved_thumb:
        assert saved_thumb.size == (640, 400)
        assert len(saved_thumb.getexif()) == 0


@pytest.mark.django_db
def test_image_validation_rejects_oversize_and_invalid_type(client):
    seller = _create_seller("imgval@example.com", "9876500003", verified=True)
    client.force_login(seller)

    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    brand = Brand.objects.get(name="Maruti Suzuki")
    v_model = VehicleModel.objects.get(brand=brand, vehicle_type="car", name="Swift")

    base_payload = {
        "vehicle_type": "car",
        "brand": brand.pk,
        "model": v_model.pk,
        "year": 2021,
        "km_driven": 20000,
        "owners": 1,
        "fuel": "petrol",
        "transmission": "manual",
        "price": 500000,
        "state": state.pk,
        "city": city.pk,
        "description": "Test listing.",
        "status": "active",
    }

    bad_file = SimpleUploadedFile("not_an_image.txt", b"hello world", content_type="text/plain")
    resp_bad = client.post(reverse("listings:create"), {**base_payload, "photos": [bad_file]})
    assert resp_bad.status_code == 200
    assert "not a valid JPEG, PNG, or WebP image" in resp_bad.content.decode("utf-8")

    huge_file = SimpleUploadedFile(
        "huge.jpg",
        b"\xff\xd8\xff" + (b"\x00" * (5 * 1024 * 1024 + 10)),
        content_type="image/jpeg",
    )
    resp_huge = client.post(reverse("listings:create"), {**base_payload, "photos": [huge_file]})
    assert resp_huge.status_code == 200
    assert "Maximum allowed size per photo is 5 MB" in resp_huge.content.decode("utf-8")


@pytest.mark.django_db
def test_owner_permissions_edit_mark_sold_renew_delete(client):
    owner = _create_seller("owner@example.com", "9876500004", verified=True)
    other = _create_seller("other@example.com", "9876500005", verified=True)
    listing = _create_listing(owner)

    # Non-owner gets 403 on edit, mark_sold, renew, delete
    client.force_login(other)
    for route_name in ("listings:edit", "listings:delete"):
        assert client.get(reverse(route_name, args=[listing.pk])).status_code == 403
    for route_name in ("listings:mark_sold", "listings:renew", "listings:delete"):
        assert client.post(reverse(route_name, args=[listing.pk])).status_code == 403

    # Owner can edit
    client.force_login(owner)
    edit_resp = client.post(
        reverse("listings:edit", args=[listing.pk]),
        {
            "vehicle_type": listing.vehicle_type,
            "brand": listing.brand_id,
            "model": listing.model_id,
            "variant": "VXi AGS",
            "year": 2021,
            "km_driven": 26000,
            "owners": 1,
            "fuel": "petrol",
            "transmission": "automatic",
            "price": 565000,
            "state": listing.state_id,
            "city": listing.city_id,
            "description": "Updated automatic Swift.",
            "status": "active",
        },
        follow=True,
    )
    assert edit_resp.status_code == 200
    listing.refresh_from_db()
    assert listing.variant == "VXi AGS"
    assert listing.price == 565000

    # Mark as sold
    sold_resp = client.post(reverse("listings:mark_sold", args=[listing.pk]), follow=True)
    assert sold_resp.status_code == 200
    listing.refresh_from_db()
    assert listing.status == Listing.Status.SOLD

    # Renew sets active & pushes expires_at ~60 days ahead
    listing.expires_at = timezone.now() - timedelta(days=5)
    listing.status = Listing.Status.EXPIRED
    listing.save(update_fields=["expires_at", "status"])
    client.post(reverse("listings:renew", args=[listing.pk]))
    listing.refresh_from_db()
    assert listing.status == Listing.Status.ACTIVE
    assert (listing.expires_at - timezone.now()).days >= 58

    # My Listings status tabs filter accurately
    my_active = client.get(reverse("listings:my_listings"), {"status": "active"})
    assert listing.title in my_active.content.decode("utf-8")

    # Delete soft-removes listing
    client.post(reverse("listings:delete", args=[listing.pk]))
    listing.refresh_from_db()
    assert listing.status == Listing.Status.REMOVED
    assert client.get(listing.get_absolute_url()).status_code == 404


@pytest.mark.django_db
def test_listing_detail_views_and_draft_visibility(client):
    owner = _create_seller("detail_owner@example.com", "9876500006", verified=True)
    active = _create_listing(owner, status=Listing.Status.ACTIVE)
    draft = _create_listing(owner, variant="DraftTrim", status=Listing.Status.DRAFT)

    # Draft hidden from public, visible to owner
    assert client.get(draft.get_absolute_url()).status_code == 404
    client.force_login(owner)
    assert client.get(draft.get_absolute_url()).status_code == 200
    client.logout()

    # Public view increments views_count and renders seller verified stamp
    resp = client.get(active.get_absolute_url())
    assert resp.status_code == 200
    html = resp.content.decode("utf-8")
    assert active.title in html
    assert "Verified" in html
    assert "Never pay in advance. Inspect first, then pay." in html
    active.refresh_from_db()
    assert active.views_count == 1


@pytest.mark.django_db
def test_browse_filters_fts_sorting_pagination_and_query_count(client, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    seller = _create_seller("browse@example.com", "9876500007", verified=True)

    mh = State.objects.get(code="MH")
    mumbai = City.objects.get(state=mh, name="Mumbai")
    ka = State.objects.get(code="KA")
    bengaluru = City.objects.get(state=ka, name="Bengaluru")

    maruti = Brand.objects.get(name="Maruti Suzuki")
    swift = VehicleModel.objects.get(brand=maruti, vehicle_type="car", name="Swift")
    hyundai = Brand.objects.get(name="Hyundai")
    creta = VehicleModel.objects.get(brand=hyundai, vehicle_type="car", name="Creta")
    re_brand = Brand.objects.get(name="Royal Enfield")
    classic = VehicleModel.objects.get(brand=re_brand, vehicle_type="bike", name="Classic 350")

    # Create 14 active listings so pagination (>12) triggers
    for i in range(12):
        listing = _create_listing(
            seller,
            vehicle_type="car",
            brand=maruti,
            model=swift,
            variant=f"VXi #{i}",
            year=2018 + (i % 5),
            km_driven=15000 + i * 2000,
            price=400000 + i * 25000,
            state=mh,
            city=mumbai,
            description="Clean hatchback with service records.",
        )
        ListingImage.objects.create(
            listing=listing,
            image=_make_jpeg_with_exif(f"car_{i}.jpg", size=(800, 600)),
            position=0,
        )

    creta_listing = _create_listing(
        seller,
        vehicle_type="car",
        brand=hyundai,
        model=creta,
        variant="SX Panoramic",
        year=2023,
        km_driven=9000,
        owners=1,
        fuel="diesel",
        transmission="automatic",
        price=1250000,
        state=ka,
        city=bengaluru,
        description="Sunroof diesel automatic SUV in Bengaluru.",
    )
    bike_listing = _create_listing(
        seller,
        vehicle_type="bike",
        brand=re_brand,
        model=classic,
        variant="Signals",
        year=2022,
        km_driven=7500,
        owners=1,
        fuel="petrol",
        transmission="manual",
        price=175000,
        state=ka,
        city=bengaluru,
        description="Touring motorcycle with dual-channel ABS.",
    )

    # Pagination: page 1 has 12, page 2 has 2
    p1 = client.get(reverse("listings:browse"))
    assert p1.status_code == 200
    assert len(p1.context["listings"]) == 12
    p2 = client.get(reverse("listings:browse"), {"page": 2})
    assert len(p2.context["listings"]) == 2

    # Combined filters + FTS
    fts_resp = client.get(
        reverse("listings:browse"),
        {
            "q": "panoramic",
            "vehicle_type": "car",
            "brand": hyundai.pk,
            "state": ka.pk,
            "city": bengaluru.pk,
            "min_price": 1000000,
            "max_price": 1500000,
            "min_year": 2022,
            "max_km": 15000,
            "fuel": "diesel",
            "transmission": "automatic",
            "owners": 1,
        },
    )
    assert fts_resp.status_code == 200
    assert list(fts_resp.context["listings"]) == [creta_listing]

    # Sort price ascending puts cheapest bike first
    sort_resp = client.get(reverse("listings:browse"), {"sort": "price_asc"})
    assert sort_resp.context["listings"][0] == bike_listing

    # fetch() partial JSON endpoint returns HTML snippet
    fetch_resp = client.get(
        reverse("listings:browse"),
        {"vehicle_type": "bike"},
        HTTP_X_REQUESTED_WITH="fetch",
    )
    assert fetch_resp.status_code == 200
    payload = fetch_resp.json()
    assert payload["count"] == 1
    assert "Classic 350" in payload["html"]

    # Query count stays low (no N+1 across 12 cards + images)
    with CaptureQueriesContext(connection) as queries:
        q_resp = client.get(reverse("listings:browse"))
        assert q_resp.status_code == 200
    assert len(queries) <= 12


@pytest.mark.django_db
def test_seed_demo_command_and_home_sections(client, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    call_command("seed_demo")
    first_count = Listing.objects.count()
    assert first_count >= 10

    # Idempotent second run
    call_command("seed_demo")
    assert Listing.objects.count() == first_count

    home_resp = client.get(reverse("core:home"))
    assert home_resp.status_code == 200
    html = home_resp.content.decode("utf-8")
    assert "Latest listings" in html
    assert "Popular cities" in html
    assert "Browse by state" in html
    assert "Used Bikes &amp; Scooters" in html
    assert "Used Cars &amp; SUVs" in html
