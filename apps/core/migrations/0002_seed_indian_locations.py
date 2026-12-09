from django.db import migrations

from apps.core.india_locations import seed_indian_locations


def seed_forward(apps, schema_editor):
    State = apps.get_model("core", "State")
    City = apps.get_model("core", "City")
    seed_indian_locations(State, City)


def seed_reverse(apps, schema_editor):
    City = apps.get_model("core", "City")
    State = apps.get_model("core", "State")
    City.objects.all().delete()
    State.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_forward, reverse_code=seed_reverse),
    ]
