from django.core.management.base import BaseCommand

from apps.core.india_locations import seed_indian_locations
from apps.core.models import City, State


class Command(BaseCommand):
    help = "Seed all Indian states, union territories, and cities."

    def handle(self, *args, **options):
        states_created, cities_created = seed_indian_locations(State, City)
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded Indian locations: {states_created} new states/UTs, "
                f"{cities_created} new cities (total: {State.objects.count()} states/UTs, "
                f"{City.objects.count()} cities)."
            )
        )
