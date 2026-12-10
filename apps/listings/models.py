"""Models for SecondRide vehicle listings, brands, models, and photos."""

from datetime import timedelta

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Value
from django.urls import reverse
from django.utils import timezone


class VehicleType(models.TextChoices):
    BIKE = "bike", "Bike"
    CAR = "car", "Car"


class BrandVehicleType(models.TextChoices):
    BIKE = "bike", "Bikes & Scooters"
    CAR = "car", "Cars"
    BOTH = "both", "Bikes & Cars"


class Brand(models.Model):
    """Vehicle manufacturer brand (e.g., Maruti Suzuki, Royal Enfield, Honda)."""

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    vehicle_type = models.CharField(
        max_length=10,
        choices=BrandVehicleType.choices,
        default=BrandVehicleType.CAR,
        db_index=True,
    )
    is_popular = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class VehicleModel(models.Model):
    """Specific vehicle model belonging to a Brand and vehicle type."""

    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="models")
    vehicle_type = models.CharField(
        max_length=10,
        choices=VehicleType.choices,
        db_index=True,
    )
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["brand", "vehicle_type", "slug"],
                name="unique_model_slug_per_brand_type",
            ),
            models.UniqueConstraint(
                fields=["brand", "vehicle_type", "name"],
                name="unique_model_name_per_brand_type",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.brand.name} {self.name}"


class Listing(models.Model):
    """Used bike or car listing posted by a verified SecondRide seller."""

    DEFAULT_EXPIRY_DAYS = 60

    class OwnersChoice(models.IntegerChoices):
        FIRST = 1, "1st Owner"
        SECOND = 2, "2nd Owner"
        THIRD_PLUS = 3, "3rd+ Owner"

    class FuelType(models.TextChoices):
        PETROL = "petrol", "Petrol"
        DIESEL = "diesel", "Diesel"
        CNG = "cng", "CNG"
        ELECTRIC = "electric", "Electric"

    class TransmissionType(models.TextChoices):
        MANUAL = "manual", "Manual"
        AUTOMATIC = "automatic", "Automatic"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        SOLD = "sold", "Sold"
        EXPIRED = "expired", "Expired"
        REMOVED = "removed", "Removed"

    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="listings",
    )
    vehicle_type = models.CharField(
        max_length=10,
        choices=VehicleType.choices,
        db_index=True,
    )
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="listings")
    model = models.ForeignKey(VehicleModel, on_delete=models.PROTECT, related_name="listings")
    variant = models.CharField(max_length=80, blank=True)

    year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1970), MaxValueValidator(2030)],
        db_index=True,
    )
    km_driven = models.PositiveIntegerField(
        validators=[MaxValueValidator(2_000_000)],
        db_index=True,
    )
    owners = models.PositiveSmallIntegerField(
        choices=OwnersChoice.choices,
        default=OwnersChoice.FIRST,
        db_index=True,
    )
    fuel = models.CharField(
        max_length=16,
        choices=FuelType.choices,
        db_index=True,
    )
    transmission = models.CharField(
        max_length=16,
        choices=TransmissionType.choices,
        db_index=True,
    )
    color = models.CharField(max_length=40, blank=True)
    registration_state = models.ForeignKey(
        "core.State",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registered_listings",
    )

    price = models.PositiveIntegerField(
        validators=[MinValueValidator(1000)],
        db_index=True,
    )
    price_negotiable = models.BooleanField(default=False)

    state = models.ForeignKey(
        "core.State",
        on_delete=models.PROTECT,
        related_name="listings",
    )
    city = models.ForeignKey(
        "core.City",
        on_delete=models.PROTECT,
        related_name="listings",
    )
    area = models.CharField(max_length=100, blank=True)
    description = models.TextField(max_length=3000)

    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    is_hidden_by_reports = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(db_index=True)
    views_count = models.PositiveIntegerField(default=0)

    search_vector = SearchVectorField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "-created_at"], name="idx_listing_status_created"),
            models.Index(
                fields=["status", "vehicle_type", "price"],
                name="idx_listing_type_price",
            ),
            models.Index(fields=["status", "state", "city"], name="idx_listing_location"),
            models.Index(fields=["status", "brand", "model"], name="idx_listing_brand_model"),
            models.Index(fields=["status", "year", "km_driven"], name="idx_listing_year_km"),
            models.Index(
                fields=["status", "fuel", "transmission", "owners"],
                name="idx_listing_specs",
            ),
            GinIndex(fields=["search_vector"], name="idx_listing_search_gin"),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(days=self.DEFAULT_EXPIRY_DAYS)

        super().save(*args, **kwargs)

        update_fields = kwargs.get("update_fields")
        search_fields = {"brand", "model", "variant", "description"}
        if update_fields is None or (search_fields & set(update_fields)):
            self.refresh_search_vector()

    def get_absolute_url(self) -> str:
        return reverse("listings:detail", kwargs={"pk": self.pk})

    def clean(self) -> None:
        super().clean()
        current_year = timezone.now().year
        if self.year and self.year > current_year + 1:
            raise ValidationError({"year": f"Year cannot be later than {current_year + 1}."})
        if self.model_id and self.brand_id and self.model.brand_id != self.brand_id:
            raise ValidationError({"model": "Selected model does not belong to the chosen brand."})
        if self.model_id and self.vehicle_type and self.model.vehicle_type != self.vehicle_type:
            raise ValidationError(
                {"model": "Selected model does not match the chosen vehicle type."}
            )
        if self.city_id and self.state_id and self.city.state_id != self.state_id:
            raise ValidationError({"city": "Selected city does not belong to the chosen state."})

    @property
    def title(self) -> str:
        parts = [str(self.year), self.brand.name, self.model.name]
        if self.variant:
            parts.append(self.variant)
        return " ".join(parts)

    @property
    def location_display(self) -> str:
        parts = []
        if self.area:
            parts.append(self.area)
        if self.city_id:
            parts.append(self.city.name)
        if self.state_id:
            parts.append(self.state.name)
        return ", ".join(parts)

    @property
    def cover_image(self):
        # Iterating `self.images.all()` leverages `prefetch_related("images")` without extra queries.
        images = list(self.images.all())
        return images[0] if images else None

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    @property
    def has_verified_documents(self) -> bool:
        return any(doc.is_verified for doc in self.documents.all())

    @property
    def rc_verified(self) -> bool:
        return any(doc.doc_type == "rc" and doc.is_verified for doc in self.documents.all())

    @property
    def insurance_verified(self) -> bool:
        return any(doc.doc_type == "insurance" and doc.is_verified for doc in self.documents.all())

    def refresh_search_vector(self) -> None:
        """Populate PostgreSQL tsvector from brand, model, variant, and description."""
        Listing.objects.filter(pk=self.pk).update(
            search_vector=(
                SearchVector(Value(self.brand.name), weight="A", config="english")
                + SearchVector(Value(self.model.name), weight="A", config="english")
                + SearchVector(Value(self.variant or ""), weight="B", config="english")
                + SearchVector(Value(self.description or ""), weight="C", config="english")
            )
        )


class ListingImage(models.Model):
    """Ordered vehicle photo (first image acts as listing cover)."""

    MAX_IMAGES_PER_LISTING = 10

    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="listings/photos/%Y/%m/")
    thumbnail = models.ImageField(upload_to="listings/thumbs/%Y/%m/", blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return f"Photo #{self.position + 1} for {self.listing_id}"

    @property
    def thumb_url(self) -> str:
        if self.thumbnail:
            return self.thumbnail.url
        return self.image.url
