from django.contrib import admin

from .models import City, State


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_union_territory")
    list_filter = ("is_union_territory",)
    search_fields = ("name", "code")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "state", "is_popular")
    list_filter = ("is_popular", "state")
    search_fields = ("name", "state__name")
    prepopulated_fields = {"slug": ("name",)}
