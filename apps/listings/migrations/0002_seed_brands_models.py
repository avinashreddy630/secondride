from django.db import migrations

from apps.listings.india_vehicles import seed_indian_vehicles


def seed_forward(apps, schema_editor):
    Brand = apps.get_model("listings", "Brand")
    VehicleModel = apps.get_model("listings", "VehicleModel")
    seed_indian_vehicles(Brand, VehicleModel)


def seed_reverse(apps, schema_editor):
    VehicleModel = apps.get_model("listings", "VehicleModel")
    Brand = apps.get_model("listings", "Brand")
    VehicleModel.objects.all().delete()
    Brand.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("listings", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_forward, reverse_code=seed_reverse),
    ]
