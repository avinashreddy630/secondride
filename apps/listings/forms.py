"""Forms for creating, editing, and filtering SecondRide vehicle listings."""

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.urls import reverse_lazy
from django.utils import timezone

from apps.accounts.forms import StateCityMixin, StyledFormMixin
from apps.core.models import City, State
from apps.listings.images import validate_uploaded_image
from apps.listings.models import Brand, Listing, ListingImage, VehicleModel, VehicleType
from apps.trust.services import validate_document_file
from apps.trust.spam import HoneypotMixin, contains_profanity, is_duplicate_listing


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Django 5.x multi-file field accepting a list of uploaded files."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(item, initial) for item in data if item]
        if not data:
            return []
        return [single_clean(data, initial)]


class ListingForm(HoneypotMixin, StyledFormMixin, StateCityMixin, forms.ModelForm):
    """Unified form for creating or editing a used bike/car listing with photos."""

    PUBLISH_STATUS_CHOICES = (
        (Listing.Status.ACTIVE, "Publish now (Active)"),
        (Listing.Status.DRAFT, "Save as Draft"),
    )

    photos = MultipleFileField(
        required=False,
        label="Vehicle photos (up to 10, max 5 MB each)",
        help_text="Upload JPEG, PNG, or WebP images. Drag thumbnails to reorder; the first photo is the cover.",
        widget=MultipleFileInput(
            attrs={
                "accept": "image/jpeg,image/png,image/webp",
                "data-photo-input": "",
            }
        ),
    )
    rc_document = forms.FileField(
        required=False,
        label="RC copy (optional, private — admin verification only)",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,image/jpeg,image/png,image/webp"}),
    )
    insurance_document = forms.FileField(
        required=False,
        label="Insurance copy (optional, private — admin verification only)",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,image/jpeg,image/png,image/webp"}),
    )

    class Meta:
        model = Listing
        fields = (
            "vehicle_type",
            "brand",
            "model",
            "variant",
            "year",
            "km_driven",
            "owners",
            "fuel",
            "transmission",
            "color",
            "registration_state",
            "price",
            "price_negotiable",
            "state",
            "city",
            "area",
            "description",
            "status",
        )
        widgets = {
            "variant": forms.TextInput(attrs={"placeholder": "e.g. VXi, Classic Signals, SX"}),
            "year": forms.NumberInput(attrs={"min": 1970, "max": 2030, "placeholder": "2021"}),
            "km_driven": forms.NumberInput(attrs={"min": 0, "placeholder": "e.g. 24500"}),
            "color": forms.TextInput(attrs={"placeholder": "e.g. Pearl White, Matte Black"}),
            "price": forms.NumberInput(attrs={"min": 1000, "placeholder": "Asking price in INR"}),
            "area": forms.TextInput(attrs={"placeholder": "e.g. Indiranagar, Bandra West"}),
            "description": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": (
                        "Share service history, insurance validity, tyre/battery condition, "
                        "and preferred inspection timings."
                    ),
                }
            ),
        }

    def __init__(self, *args, existing_images_count: int = 0, seller=None, **kwargs):
        self.existing_images_count = existing_images_count
        self.seller = seller
        super().__init__(*args, **kwargs)
        self._configure_location_fields()

        self.fields["status"].choices = self.PUBLISH_STATUS_CHOICES
        self.fields["registration_state"].queryset = State.objects.order_by("name")
        self.fields["registration_state"].empty_label = "Select registration state (optional)"
        self.fields["price_negotiable"].label = "Price is negotiable"

        self.fields["vehicle_type"].widget.attrs.update(
            {
                "data-vehicle-type-select": "",
                "data-brands-url": reverse_lazy("listings:api_brands"),
            }
        )
        self.fields["brand"].empty_label = "Select brand"
        self.fields["brand"].widget.attrs.update(
            {
                "data-brand-select": "",
                "data-models-url": reverse_lazy("listings:api_models"),
            }
        )
        self.fields["model"].empty_label = "Select model"
        self.fields["model"].widget.attrs.update(
            {
                "data-model-select": "",
                "data-empty-label": "Select model",
            }
        )

        if self.is_bound:
            self.fields["brand"].queryset = Brand.objects.order_by("name")
            self.fields["model"].queryset = VehicleModel.objects.select_related("brand").order_by(
                "name"
            )
        else:
            v_type = (
                self.instance.vehicle_type
                if getattr(self.instance, "pk", None)
                else self.initial.get("vehicle_type")
            )
            if v_type in {VehicleType.BIKE, VehicleType.CAR}:
                self.fields["brand"].queryset = Brand.objects.filter(
                    Q(vehicle_type=v_type) | Q(vehicle_type="both")
                ).order_by("name")
            else:
                self.fields["brand"].queryset = Brand.objects.order_by("name")

            if getattr(self.instance, "brand_id", None):
                qs = VehicleModel.objects.filter(brand_id=self.instance.brand_id)
                if v_type in {VehicleType.BIKE, VehicleType.CAR}:
                    qs = qs.filter(vehicle_type=v_type)
                self.fields["model"].queryset = qs.order_by("name")
            else:
                self.fields["model"].queryset = VehicleModel.objects.none()
                self.fields["model"].widget.attrs["disabled"] = "disabled"

    def clean_year(self) -> int:
        year = self.cleaned_data["year"]
        max_year = timezone.now().year + 1
        if year > max_year:
            raise ValidationError(f"Year cannot be later than {max_year}.")
        return year

    def clean_photos(self) -> list:
        files = self.cleaned_data.get("photos") or []
        for uploaded in files:
            validate_uploaded_image(uploaded)

        if self.existing_images_count + len(files) > ListingImage.MAX_IMAGES_PER_LISTING:
            raise ValidationError(
                f"You can attach at most {ListingImage.MAX_IMAGES_PER_LISTING} photos per listing."
            )
        return files

    def clean_rc_document(self):
        doc = self.cleaned_data.get("rc_document")
        if doc:
            validate_document_file(doc)
        return doc

    def clean_insurance_document(self):
        doc = self.cleaned_data.get("insurance_document")
        if doc:
            validate_document_file(doc)
        return doc

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data = self._clean_location(cleaned_data)

        vehicle_type = cleaned_data.get("vehicle_type")
        brand = cleaned_data.get("brand")
        model = cleaned_data.get("model")

        if model and brand and model.brand_id != brand.id:
            self.add_error("model", "Selected model does not belong to the chosen brand.")
        if model and vehicle_type and model.vehicle_type != vehicle_type:
            self.add_error("model", "Selected model does not match the chosen vehicle type.")

        for field_name in ("variant", "area", "description"):
            value = cleaned_data.get(field_name) or ""
            if contains_profanity(value):
                self.add_error(
                    field_name,
                    "Please remove inappropriate or abusive language from this field.",
                )

        seller = self.seller or getattr(self.instance, "seller", None)
        year = cleaned_data.get("year")
        price = cleaned_data.get("price")
        if seller and brand and model and year and price:
            exclude_pk = self.instance.pk if getattr(self.instance, "pk", None) else None
            if is_duplicate_listing(
                seller=seller,
                brand=brand,
                model=model,
                year=year,
                price=price,
                exclude_pk=exclude_pk,
            ):
                raise ValidationError(
                    "Duplicate listing detected: you already have a listing for this exact vehicle and price."
                )

        return cleaned_data


class ListingFilterForm(StyledFormMixin, forms.Form):
    """Query-string filter & sort form for the Browse page."""

    q = forms.CharField(
        required=False,
        label="Search",
        widget=forms.SearchInput(attrs={"placeholder": "Brand, model, or keyword"}),
    )
    vehicle_type = forms.ChoiceField(
        required=False,
        label="Type",
        choices=[("", "All Bikes & Cars"), *VehicleType.choices],
    )
    brand = forms.ModelChoiceField(
        required=False,
        label="Brand",
        queryset=Brand.objects.order_by("name"),
        empty_label="All brands",
    )
    state = forms.ModelChoiceField(
        required=False,
        label="State / UT",
        queryset=State.objects.order_by("name"),
        empty_label="All India",
    )
    city = forms.ModelChoiceField(
        required=False,
        label="City",
        queryset=City.objects.none(),
        empty_label="All cities",
    )
    min_price = forms.IntegerField(
        required=False,
        min_value=0,
        label="Min price (₹)",
        widget=forms.NumberInput(attrs={"placeholder": "Min ₹"}),
    )
    max_price = forms.IntegerField(
        required=False,
        min_value=0,
        label="Max price (₹)",
        widget=forms.NumberInput(attrs={"placeholder": "Max ₹"}),
    )
    min_year = forms.IntegerField(
        required=False,
        min_value=1970,
        label="From year",
        widget=forms.NumberInput(attrs={"placeholder": "e.g. 2018"}),
    )
    max_year = forms.IntegerField(
        required=False,
        min_value=1970,
        label="To year",
        widget=forms.NumberInput(attrs={"placeholder": "e.g. 2026"}),
    )
    max_km = forms.IntegerField(
        required=False,
        min_value=0,
        label="Max km driven",
        widget=forms.NumberInput(attrs={"placeholder": "e.g. 50000"}),
    )
    fuel = forms.ChoiceField(
        required=False,
        label="Fuel",
        choices=[("", "Any fuel"), *Listing.FuelType.choices],
    )
    transmission = forms.ChoiceField(
        required=False,
        label="Transmission",
        choices=[("", "Any transmission"), *Listing.TransmissionType.choices],
    )
    owners = forms.ChoiceField(
        required=False,
        label="Owners",
        choices=[("", "Any owners"), *Listing.OwnersChoice.choices],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["state"].widget.attrs.update(
            {
                "data-state-select": "",
                "data-cities-url": reverse_lazy("core:city_list"),
            }
        )
        self.fields["city"].widget.attrs.update(
            {
                "data-city-select": "",
                "data-empty-label": "All cities",
            }
        )
        state_val = (self.data.get("state") or "").strip() if self.is_bound else ""
        if state_val.isdigit():
            self.fields["city"].queryset = City.objects.filter(state_id=int(state_val)).order_by(
                "name"
            )
        else:
            self.fields["city"].queryset = City.objects.none()
            self.fields["city"].widget.attrs["disabled"] = "disabled"
