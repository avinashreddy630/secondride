"""Views for SecondRide listings: browse, detail, create, edit, status actions, and APIs."""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, TemplateView

from apps.listings.filters import SORT_CHOICES, filter_listings, get_base_listings_queryset
from apps.listings.forms import ListingFilterForm, ListingForm
from apps.listings.images import process_listing_image
from apps.listings.models import Brand, Listing, ListingImage, VehicleModel
from apps.trust.models import ListingDocument
from apps.trust.services import is_eligible_to_review, save_listing_document
from apps.trust.spam import check_new_account_daily_limit


class VerifiedSellerRequiredMixin(LoginRequiredMixin):
    """Require an authenticated user whose mobile phone is verified."""

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not (request.user.is_phone_verified and request.user.is_seller_verified):
            messages.warning(
                request,
                "Verify your mobile number before posting a bike or car on SecondRide.",
            )
            return redirect("accounts:verify_phone")
        return super().dispatch(request, *args, **kwargs)


class OwnerRequiredMixin(LoginRequiredMixin):
    """Ensure the signed-in user owns the target Listing (403 Forbidden otherwise)."""

    def get_listing(self) -> Listing:
        listing = get_object_or_404(
            get_base_listings_queryset(include_all_statuses=True),
            pk=self.kwargs["pk"],
        )
        if listing.seller_id != self.request.user.id:
            raise PermissionDenied("Only the listing owner can manage this vehicle.")
        if listing.status == Listing.Status.REMOVED:
            raise Http404("Listing has been removed.")
        return listing


class BrowseListingsView(View):
    """Search, filter, sort, and paginate active vehicle listings (supports fetch() updates)."""

    template_name = "listings/browse.html"
    partial_template_name = "listings/partials/_browse_results.html"
    paginate_by = 12

    def get(self, request: HttpRequest) -> HttpResponse:
        filter_form = ListingFilterForm(request.GET)
        qs = filter_listings(request.GET)

        paginator = Paginator(qs, self.paginate_by)
        page_obj = paginator.get_page(request.GET.get("page"))

        clean_query = request.GET.copy()
        clean_query.pop("page", None)
        clean_query.pop("partial", None)
        base_qs = clean_query.urlencode()

        current_sort = request.GET.get("sort", "newest")
        if current_sort not in dict(SORT_CHOICES):
            current_sort = "newest"

        context = {
            "filter_form": filter_form,
            "page_obj": page_obj,
            "listings": page_obj.object_list,
            "total_count": paginator.count,
            "sort_choices": SORT_CHOICES,
            "current_sort": current_sort,
            "base_query_string": base_qs,
            "has_active_filters": any(
                bool(request.GET.get(key))
                for key in (
                    "q",
                    "vehicle_type",
                    "brand",
                    "model",
                    "state",
                    "city",
                    "min_price",
                    "max_price",
                    "min_year",
                    "max_year",
                    "max_km",
                    "fuel",
                    "transmission",
                    "owners",
                )
            ),
        }

        if request.headers.get("X-Requested-With") == "fetch" or request.GET.get("partial") == "1":
            html = render_to_string(self.partial_template_name, context, request=request)
            return JsonResponse({"html": html, "count": paginator.count})

        return render(request, self.template_name, context)


class ListingDetailView(DetailView):
    """Display full vehicle details, photo gallery, seller card, safety banner, and similar rides."""

    model = Listing
    template_name = "listings/detail.html"
    context_object_name = "listing"

    def get_object(self, queryset=None) -> Listing:
        listing = get_object_or_404(
            get_base_listings_queryset(include_all_statuses=True),
            pk=self.kwargs["pk"],
        )
        if listing.status == Listing.Status.REMOVED:
            raise Http404("Listing not found.")

        public_statuses = {Listing.Status.ACTIVE, Listing.Status.SOLD}
        is_owner = self.request.user.is_authenticated and listing.seller_id == self.request.user.id
        is_staff = self.request.user.is_authenticated and self.request.user.is_staff
        if listing.is_hidden_by_reports and not (is_owner or is_staff):
            raise Http404("Listing not found.")
        if listing.status not in public_statuses and not (is_owner or is_staff):
            raise Http404("Listing not found.")

        if (
            listing.status == Listing.Status.ACTIVE
            and not listing.is_hidden_by_reports
            and not is_owner
        ):
            Listing.objects.filter(pk=listing.pk).update(views_count=F("views_count") + 1)
            listing.views_count += 1
        return listing

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        listing = self.object
        images = list(listing.images.all())
        similar = (
            get_base_listings_queryset()
            .filter(vehicle_type=listing.vehicle_type)
            .filter(Q(state_id=listing.state_id) | Q(brand_id=listing.brand_id))
            .exclude(pk=listing.pk)[:3]
        )
        is_owner = self.request.user.is_authenticated and listing.seller_id == self.request.user.id
        is_staff = self.request.user.is_authenticated and self.request.user.is_staff
        context["images"] = images
        context["similar_listings"] = list(similar)
        context["is_owner"] = is_owner
        context["is_review_eligible"] = is_eligible_to_review(self.request.user, listing)
        context["owner_documents"] = list(listing.documents.all()) if (is_owner or is_staff) else []
        return context


class CreateListingView(VerifiedSellerRequiredMixin, View):
    """Create a new bike or car listing with validated, resized, EXIF-stripped photos."""

    template_name = "listings/form.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        allowed, limit_msg = check_new_account_daily_limit(request.user)
        if not allowed:
            messages.warning(request, limit_msg)
        form = ListingForm(seller=request.user)
        return render(
            request,
            self.template_name,
            {"form": form, "is_edit": False, "existing_images": []},
        )

    def post(self, request: HttpRequest) -> HttpResponse:
        form = ListingForm(request.POST, request.FILES, seller=request.user)
        allowed, limit_msg = check_new_account_daily_limit(request.user)
        if not allowed:
            form.add_error(None, limit_msg)
            return render(
                request,
                self.template_name,
                {"form": form, "is_edit": False, "existing_images": []},
            )

        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {"form": form, "is_edit": False, "existing_images": []},
            )

        with transaction.atomic():
            listing = form.save(commit=False)
            listing.seller = request.user
            listing.save()

            for idx, uploaded in enumerate(form.cleaned_data.get("photos") or []):
                main_file, thumb_file = process_listing_image(uploaded)
                ListingImage.objects.create(
                    listing=listing,
                    image=main_file,
                    thumbnail=thumb_file,
                    position=idx,
                )

            if form.cleaned_data.get("rc_document"):
                save_listing_document(
                    listing,
                    ListingDocument.DocType.RC,
                    form.cleaned_data["rc_document"],
                )
            if form.cleaned_data.get("insurance_document"):
                save_listing_document(
                    listing,
                    ListingDocument.DocType.INSURANCE,
                    form.cleaned_data["insurance_document"],
                )

        if listing.status == Listing.Status.DRAFT:
            messages.success(request, "Listing saved as draft.")
        else:
            messages.success(request, "Your vehicle listing is now live!")
        return redirect(listing.get_absolute_url())


class EditListingView(OwnerRequiredMixin, View):
    """Edit listing details, reorder/remove existing photos, and add new photos."""

    template_name = "listings/form.html"

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        existing_images = list(listing.images.all())
        form = ListingForm(
            instance=listing,
            existing_images_count=len(existing_images),
            seller=request.user,
        )
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "listing": listing,
                "is_edit": True,
                "existing_images": existing_images,
            },
        )

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        existing_images = list(listing.images.all())
        delete_ids = {int(raw) for raw in request.POST.getlist("delete_images") if raw.isdigit()}
        kept_existing = [img for img in existing_images if img.id not in delete_ids]

        form = ListingForm(
            request.POST,
            request.FILES,
            instance=listing,
            existing_images_count=len(kept_existing),
            seller=request.user,
        )
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "form": form,
                    "listing": listing,
                    "is_edit": True,
                    "existing_images": existing_images,
                },
            )

        with transaction.atomic():
            listing = form.save()

            if delete_ids:
                ListingImage.objects.filter(listing=listing, id__in=delete_ids).delete()

            # Reorder kept existing images based on comma-separated existing_order hidden input
            raw_order = (request.POST.get("existing_order") or "").strip()
            ordered_ids = [int(item) for item in raw_order.split(",") if item.strip().isdigit()]
            kept_map = {img.id: img for img in kept_existing}
            ordered_existing = [kept_map[i] for i in ordered_ids if i in kept_map]
            for img in kept_existing:
                if img not in ordered_existing:
                    ordered_existing.append(img)

            position = 0
            for img in ordered_existing:
                if img.position != position:
                    img.position = position
                    img.save(update_fields=["position"])
                position += 1

            for uploaded in form.cleaned_data.get("photos") or []:
                main_file, thumb_file = process_listing_image(uploaded)
                ListingImage.objects.create(
                    listing=listing,
                    image=main_file,
                    thumbnail=thumb_file,
                    position=position,
                )
                position += 1

            if form.cleaned_data.get("rc_document"):
                save_listing_document(
                    listing,
                    ListingDocument.DocType.RC,
                    form.cleaned_data["rc_document"],
                )
            if form.cleaned_data.get("insurance_document"):
                save_listing_document(
                    listing,
                    ListingDocument.DocType.INSURANCE,
                    form.cleaned_data["insurance_document"],
                )

        messages.success(request, "Listing updated.")
        return redirect(listing.get_absolute_url())


class MarkListingSoldView(OwnerRequiredMixin, View):
    """Mark an owner's listing as Sold."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        listing.status = Listing.Status.SOLD
        listing.save(update_fields=["status"])
        messages.success(request, f"'{listing.title}' marked as Sold.")
        return redirect("listings:my_listings")


class RenewListingView(OwnerRequiredMixin, View):
    """Renew an active or expired listing for another 60 days."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        listing.status = Listing.Status.ACTIVE
        listing.expires_at = timezone.now() + timedelta(days=Listing.DEFAULT_EXPIRY_DAYS)
        listing.save(update_fields=["status", "expires_at"])
        messages.success(request, f"'{listing.title}' renewed for 60 days.")
        return redirect("listings:my_listings")


class DeleteListingView(OwnerRequiredMixin, View):
    """Soft-delete (remove) an owner's listing after confirmation."""

    template_name = "listings/confirm_delete.html"

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        return render(request, self.template_name, {"listing": listing})

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        listing.status = Listing.Status.REMOVED
        listing.save(update_fields=["status"])
        messages.info(request, f"'{listing.title}' has been deleted.")
        return redirect("listings:my_listings")


class MyListingsView(LoginRequiredMixin, TemplateView):
    """Seller dashboard listing the user's vehicles grouped by status tabs."""

    template_name = "listings/my_listings.html"

    VALID_TABS = ("active", "draft", "sold", "expired", "all")

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        base_qs = (
            get_base_listings_queryset(include_all_statuses=True)
            .filter(seller=self.request.user)
            .exclude(status=Listing.Status.REMOVED)
        )

        counts_raw = base_qs.values("status").annotate(total=Count("id"))
        counts = {row["status"]: row["total"] for row in counts_raw}

        active_tab = (self.request.GET.get("status") or "active").strip().lower()
        if active_tab not in self.VALID_TABS:
            active_tab = "active"

        filtered_qs = base_qs if active_tab == "all" else base_qs.filter(status=active_tab)

        context["active_tab"] = active_tab
        context["listings"] = list(filtered_qs)
        context["tab_counts"] = {
            "active": counts.get(Listing.Status.ACTIVE, 0),
            "draft": counts.get(Listing.Status.DRAFT, 0),
            "sold": counts.get(Listing.Status.SOLD, 0),
            "expired": counts.get(Listing.Status.EXPIRED, 0),
            "all": sum(counts.values()),
        }
        return context


class BrandListAPIView(View):
    """Return brands filtered by optional vehicle_type as JSON."""

    def get(self, request: HttpRequest) -> JsonResponse:
        vehicle_type = (request.GET.get("vehicle_type") or "").strip().lower()
        qs = Brand.objects.order_by("name")
        if vehicle_type in {"bike", "car"}:
            qs = qs.filter(Q(vehicle_type=vehicle_type) | Q(vehicle_type="both"))
        brands = list(qs.values("id", "name", "slug", "vehicle_type"))
        return JsonResponse({"brands": brands})


class VehicleModelListAPIView(View):
    """Return models for a Brand (and optional vehicle_type) as JSON."""

    def get(self, request: HttpRequest) -> JsonResponse:
        brand_id = (request.GET.get("brand") or "").strip()
        if not brand_id.isdigit():
            return JsonResponse({"models": []})
        qs = VehicleModel.objects.filter(brand_id=int(brand_id)).order_by("name")
        vehicle_type = (request.GET.get("vehicle_type") or "").strip().lower()
        if vehicle_type in {"bike", "car"}:
            qs = qs.filter(vehicle_type=vehicle_type)
        models_data = list(qs.values("id", "name", "slug", "vehicle_type"))
        return JsonResponse({"models": models_data})
