import io
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import User
from apps.chat.models import Conversation
from apps.core.models import City, State
from apps.listings.models import Brand, Listing, VehicleModel
from apps.trust.models import ListingDocument, Report, SellerReview
from apps.trust.services import (
    dismiss_reports,
    remove_listings_from_reports,
    suspend_users_from_reports,
)


def _make_user(email: str, phone: str, *, verified: bool = True, staff: bool = False) -> User:
    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    return User.objects.create_user(
        email=email,
        password="StrongPassword!123",
        full_name=f"User {email.split('@')[0]}",
        phone=phone,
        state=state,
        city=city,
        is_email_verified=verified,
        is_phone_verified=verified,
        is_staff=staff,
    )


def _make_listing(seller: User, **overrides) -> Listing:
    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    brand = Brand.objects.get(name="Maruti Suzuki")
    v_model = VehicleModel.objects.get(brand=brand, vehicle_type="car", name="Swift")
    defaults = {
        "seller": seller,
        "vehicle_type": "car",
        "brand": brand,
        "model": v_model,
        "variant": "VXi",
        "year": 2021,
        "km_driven": 24000,
        "owners": 1,
        "fuel": "petrol",
        "transmission": "manual",
        "price": 530000,
        "state": state,
        "city": city,
        "description": "Clean car with full service records.",
        "status": Listing.Status.ACTIVE,
    }
    defaults.update(overrides)
    return Listing.objects.create(**defaults)


def _make_pdf() -> SimpleUploadedFile:
    return SimpleUploadedFile(
        "rc_copy.pdf",
        b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n",
        content_type="application/pdf",
    )


def _make_image(name: str = "insurance.jpg") -> SimpleUploadedFile:
    img = Image.new("RGB", (400, 300), color=(40, 120, 90))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


@pytest.mark.django_db
def test_reporting_auto_hide_at_three_unique_reports_and_admin_actions(client):
    seller = _make_user("rep_seller@example.com", "9876520001")
    admin_user = _make_user("rep_admin@example.com", "9876520002", staff=True)
    reporters = [_make_user(f"rep_{i}@example.com", f"987652001{i}") for i in range(3)]
    listing = _make_listing(seller)

    # First reporter cannot report twice
    client.force_login(reporters[0])
    r1 = client.post(
        reverse("listings:report", args=[listing.pk]),
        {"reason": "fake_or_scam", "note": "Suspicious price"},
        follow=True,
    )
    assert r1.status_code == 200
    assert Report.objects.filter(listing=listing).count() == 1

    dup = client.post(
        reverse("listings:report", args=[listing.pk]),
        {"reason": "wrong_details", "note": "Again"},
    )
    assert dup.status_code == 200
    assert "already reported" in dup.content.decode("utf-8")
    assert Report.objects.filter(listing=listing).count() == 1

    # Second report leaves listing visible
    client.force_login(reporters[1])
    client.post(reverse("listings:report", args=[listing.pk]), {"reason": "already_sold"})
    listing.refresh_from_db()
    assert listing.is_hidden_by_reports is False
    assert client.get(listing.get_absolute_url()).status_code == 200

    # Third unique report auto-hides listing from public browse & detail
    client.force_login(reporters[2])
    client.post(reverse("listings:report", args=[listing.pk]), {"reason": "fake_or_scam"})
    listing.refresh_from_db()
    assert listing.is_hidden_by_reports is True
    assert client.get(listing.get_absolute_url()).status_code == 404
    browse_resp = client.get(reverse("listings:browse"))
    assert listing not in list(browse_resp.context["listings"])

    # Owner still sees hidden notice on detail
    client.force_login(seller)
    assert client.get(listing.get_absolute_url()).status_code == 200

    # Admin dismiss action restores listing visibility once < 3 pending reports
    dismiss_reports(Report.objects.filter(listing=listing), admin_user)
    listing.refresh_from_db()
    assert listing.is_hidden_by_reports is False

    # User reporting + remove_listing + suspend_user actions
    client.force_login(reporters[0])
    client.post(
        reverse("trust:report_user", args=[seller.pk]),
        {"reason": "abusive", "note": "Abusive behavior"},
    )
    user_report = Report.objects.get(reporter=reporters[0], reported_user=seller)
    assert user_report.status == Report.Status.PENDING

    # Use a fresh listing to test remove_listings_from_reports and suspend_users_from_reports
    other_listing = _make_listing(seller, price=595000)
    rep_listing = Report.objects.create(
        reporter=reporters[1],
        listing=other_listing,
        reason=Report.Reason.FAKE_SCAM,
    )
    remove_listings_from_reports(Report.objects.filter(pk=rep_listing.pk), admin_user)
    other_listing.refresh_from_db()
    assert other_listing.status == Listing.Status.REMOVED

    suspend_users_from_reports(Report.objects.filter(pk=user_report.pk), admin_user)
    seller.refresh_from_db()
    assert seller.is_active is False


@pytest.mark.django_db
def test_private_document_storage_access_control_and_verified_tag(client, tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / "private"
    settings.MEDIA_ROOT = tmp_path / "public"

    seller = _make_user("doc_seller@example.com", "9876520021")
    other_buyer = _make_user("doc_buyer@example.com", "9876520022")
    admin_user = _make_user("doc_admin@example.com", "9876520023", staff=True)
    listing = _make_listing(seller)

    # Buyer cannot upload documents to someone else's listing
    client.force_login(other_buyer)
    assert client.get(reverse("trust:manage_documents", args=[listing.pk])).status_code == 403

    # Owner uploads RC PDF and Insurance image
    client.force_login(seller)
    upload_resp = client.post(
        reverse("trust:manage_documents", args=[listing.pk]),
        {"rc_document": _make_pdf(), "insurance_document": _make_image()},
        follow=True,
    )
    assert upload_resp.status_code == 200
    rc_doc = ListingDocument.objects.get(listing=listing, doc_type=ListingDocument.DocType.RC)
    assert rc_doc.is_verified is False

    # Public URL must fail; file resides under private storage
    with pytest.raises(ValueError):
        _ = rc_doc.file.url

    # Access control: anonymous redirects, other buyer gets 403, owner and admin get 200
    download_url = reverse("trust:serve_document", args=[rc_doc.pk])
    client.logout()
    assert client.get(download_url).status_code == 302

    client.force_login(other_buyer)
    assert client.get(download_url).status_code == 403

    client.force_login(seller)
    owner_dl = client.get(download_url)
    assert owner_dl.status_code == 200
    assert b"%PDF-" in b"".join(owner_dl.streaming_content)

    client.force_login(admin_user)
    admin_dl = client.get(download_url)
    assert admin_dl.status_code == 200
    assert b"%PDF-" in b"".join(admin_dl.streaming_content)

    # Before verification, listing does not show Documents verified tag
    client.force_login(other_buyer)
    assert "Documents verified" not in client.get(listing.get_absolute_url()).content.decode(
        "utf-8"
    )

    # Admin verifies document via dashboard action
    client.force_login(admin_user)
    client.post(reverse("trust:verify_document", args=[rc_doc.pk]))
    rc_doc.refresh_from_db()
    assert rc_doc.is_verified is True

    # Buyer sees Documents verified tag on detail & browse, but never document download URL
    client.force_login(other_buyer)
    detail_html = client.get(listing.get_absolute_url()).content.decode("utf-8")
    assert "Documents verified" in detail_html
    assert download_url not in detail_html


@pytest.mark.django_db
def test_seller_reviews_eligibility_uniqueness_and_single_reply(client):
    seller = _make_user("rev_seller@example.com", "9876520031")
    chatted_buyer = _make_user("rev_buyer@example.com", "9876520032")
    random_buyer = _make_user("rev_random@example.com", "9876520033")
    listing = _make_listing(seller, status=Listing.Status.ACTIVE)

    Conversation.objects.create(listing=listing, buyer=chatted_buyer, seller=seller)

    # Active (not sold) listing cannot be reviewed
    client.force_login(chatted_buyer)
    assert client.get(reverse("trust:create_review", args=[listing.pk])).status_code == 403

    # Mark listing sold
    listing.status = Listing.Status.SOLD
    listing.save(update_fields=["status"])

    # Buyer who never chatted cannot review
    client.force_login(random_buyer)
    assert client.get(reverse("trust:create_review", args=[listing.pk])).status_code == 403

    # Seller cannot review self
    client.force_login(seller)
    assert client.get(reverse("trust:create_review", args=[listing.pk])).status_code == 403

    # Eligible buyer leaves 5-star review
    client.force_login(chatted_buyer)
    rev_resp = client.post(
        reverse("trust:create_review", args=[listing.pk]),
        {"rating": "5", "comment": "Smooth inspection and transparent paperwork."},
        follow=True,
    )
    assert rev_resp.status_code == 200
    review = SellerReview.objects.get(listing=listing, buyer=chatted_buyer, seller=seller)
    assert review.rating == 5

    # Second review on same listing is blocked
    assert (
        client.post(
            reverse("trust:create_review", args=[listing.pk]),
            {"rating": "4", "comment": "Duplicate attempt"},
        ).status_code
        == 403
    )

    # Seller can reply once; second reply blocked; non-seller blocked
    client.force_login(random_buyer)
    assert (
        client.post(
            reverse("trust:reply_review", args=[review.pk]),
            {"seller_reply": "Unauthorized"},
        ).status_code
        == 403
    )

    client.force_login(seller)
    reply_resp = client.post(
        reverse("trust:reply_review", args=[review.pk]),
        {"seller_reply": "Thank you for the quick inspection!"},
        follow=True,
    )
    assert reply_resp.status_code == 200
    seller_html = reply_resp.content.decode("utf-8")
    assert "5.0 / 5" in seller_html
    assert "Thank you for the quick inspection!" in seller_html

    # Second reply blocked
    assert (
        client.post(
            reverse("trust:reply_review", args=[review.pk]),
            {"seller_reply": "Second reply"},
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_spam_protection_daily_limit_duplicate_honeypot_and_profanity(client):
    new_seller = _make_user("spam_seller@example.com", "9876520041")
    client.force_login(new_seller)

    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    brand = Brand.objects.get(name="Maruti Suzuki")
    v_model = VehicleModel.objects.get(brand=brand, vehicle_type="car", name="Swift")

    def payload(price: int, **extra):
        data = {
            "vehicle_type": "car",
            "brand": brand.pk,
            "model": v_model.pk,
            "variant": "VXi",
            "year": 2021,
            "km_driven": 20000,
            "owners": 1,
            "fuel": "petrol",
            "transmission": "manual",
            "price": price,
            "state": state.pk,
            "city": city.pk,
            "description": "Clean used Swift.",
            "status": "active",
        }
        data.update(extra)
        return data

    # Honeypot filled -> rejected
    hp_resp = client.post(reverse("listings:create"), payload(510000, website="http://bot.spam"))
    assert hp_resp.status_code == 200
    assert Listing.objects.filter(seller=new_seller).count() == 0

    # Profanity in description -> rejected
    prof_resp = client.post(
        reverse("listings:create"),
        payload(515000, description="This fucking car runs fast."),
    )
    assert prof_resp.status_code == 200
    assert "inappropriate or abusive language" in prof_resp.content.decode("utf-8")
    assert Listing.objects.filter(seller=new_seller).count() == 0

    # Create 1st listing cleanly
    assert client.post(reverse("listings:create"), payload(520000), follow=True).status_code == 200

    # Duplicate listing (same seller, brand, model, year, price) -> rejected
    dup_resp = client.post(reverse("listings:create"), payload(520000))
    assert "Duplicate listing detected" in dup_resp.content.decode("utf-8")

    # Create 2nd & 3rd listings at different prices -> allowed
    client.post(reverse("listings:create"), payload(530000), follow=True)
    client.post(reverse("listings:create"), payload(540000), follow=True)
    assert Listing.objects.filter(seller=new_seller).count() == 3

    # 4th listing on same day for new account -> blocked by 3/day limit
    fourth_resp = client.post(reverse("listings:create"), payload(550000))
    assert "up to 3 listings per day" in fourth_resp.content.decode("utf-8")
    assert Listing.objects.filter(seller=new_seller).count() == 3


@pytest.mark.django_db
def test_safety_tips_verified_badge_method_and_admin_dashboard(client):
    user = _make_user("dash_user@example.com", "9876520051", verified=False, staff=False)
    assert user.has_verified_seller_badge() is False
    user.is_phone_verified = True
    user.save()
    assert user.has_verified_seller_badge() is True

    # Safety tips page is public
    tips_resp = client.get(reverse("trust:safety_tips"))
    assert tips_resp.status_code == 200
    assert "Never pay in advance. Inspect first, then pay." in tips_resp.content.decode("utf-8")

    # Non-staff blocked from Trust Admin Dashboard
    client.force_login(user)
    assert client.get(reverse("trust:admin_dashboard")).status_code == 403

    # Staff sees dashboard with 7-day metrics
    admin_user = _make_user("dash_admin@example.com", "9876520052", staff=True)
    _make_listing(user)
    old_user = _make_user("old_user@example.com", "9876520053")
    User.objects.filter(pk=old_user.pk).update(created_at=timezone.now() - timedelta(days=15))

    client.force_login(admin_user)
    dash_resp = client.get(reverse("trust:admin_dashboard"))
    assert dash_resp.status_code == 200
    assert dash_resp.context["counts"]["recent_listings"] == 1
    # user + admin_user created within 7 days, old_user excluded
    assert dash_resp.context["counts"]["recent_users"] == 2
