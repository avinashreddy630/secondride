"""Reference data loader for all Indian States, Union Territories, and cities from CSV."""

import csv
from pathlib import Path

LOCATIONS_CSV_PATH = Path(__file__).resolve().parent / "data" / "indian_locations.csv"


def _parse_bool(raw: str) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes"}


def seed_indian_locations(
    state_model,
    city_model,
    csv_path: Path | None = None,
) -> tuple[int, int]:
    """Idempotently seed all Indian states, UTs, and cities (with slugs & is_popular) from CSV."""
    path = csv_path or LOCATIONS_CSV_PATH
    states_created = 0
    cities_created = 0
    states_cache = {}
    has_is_popular = any(field.name == "is_popular" for field in city_model._meta.fields)

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            code = row["state_code"].strip()
            state_obj = states_cache.get(code)
            if state_obj is None:
                state_obj, created = state_model.objects.get_or_create(
                    code=code,
                    defaults={
                        "name": row["state_name"].strip(),
                        "slug": row["state_slug"].strip(),
                        "is_union_territory": _parse_bool(row["is_union_territory"]),
                    },
                )
                states_cache[code] = state_obj
                if created:
                    states_created += 1

            city_slug = row["city_slug"].strip()
            city_name = row["city_name"].strip()
            defaults = {"name": city_name}
            if has_is_popular:
                defaults["is_popular"] = _parse_bool(row.get("is_popular", ""))

            city_obj, city_created = city_model.objects.get_or_create(
                state=state_obj,
                slug=city_slug,
                defaults=defaults,
            )
            if city_created:
                cities_created += 1
            elif has_is_popular:
                popular = _parse_bool(row.get("is_popular", ""))
                if city_obj.is_popular != popular:
                    city_obj.is_popular = popular
                    city_obj.save(update_fields=["is_popular"])

    return states_created, cities_created
