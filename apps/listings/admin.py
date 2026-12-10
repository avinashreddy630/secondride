from django.contrib import admin

from apps.listings.models import Brand, Listing, ListingImage, VehicleModel


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ("name", "vehicle_type", "is_popular")
    list_filter = ("vehicle_type", "is_popular")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(VehicleModel)
class VehicleModelAdmin(admin.ModelAdmin):
    list_display = ("name", "brand", "vehicle_type")
    list_filter = ("vehicle_type", "brand")
    search_fields = ("name", "brand__name")
    prepopulated_fields = {"slug": ("name",)}


class ListingImageInline(admin.TabularInline):
    model = ListingImage
    extra = 0
    fields = ("position", "image", "thumbnail")


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "vehicle_type",
        "price",
        "city",
        "state",
        "seller",
        "status",
        "created_at",
    )
    list_filter = ("status", "vehicle_type", "fuel", "transmission", "state")
    search_fields = ("brand__name", "model__name", "variant", "description", "seller__email")
    readonly_fields = ("created_at", "updated_at", "views_count")
    inlines = [ListingImageInline]
