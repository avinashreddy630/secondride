from django.db import migrations

from apps.core.india_locations import seed_indian_locations


def seed_forward(apps, schema_editor):
    State = apps.get_model("core", "State")
    City = apps.get_model("core", "City")
    seed_indian_locations(State, City)


def seed_reverse(apps, schema_editor):
    City = apps.get_model("core", "City")
    City.objects.update(is_popular=False)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_city_is_popular"),
    ]

    operations = [
        migrations.RunPython(seed_forward, reverse_code=seed_reverse),
    ]
