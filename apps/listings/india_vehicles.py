"""Reference catalog of popular Indian car & bike brands and models."""

from django.utils.text import slugify

# Tuple: (brand_name, brand_vehicle_type, [(model_name, model_vehicle_type), ...])
INDIA_VEHICLES = [
    (
        "Maruti Suzuki",
        "car",
        [
            ("Alto K10", "car"),
            ("Baleno", "car"),
            ("Brezza", "car"),
            ("Celerio", "car"),
            ("Dzire", "car"),
            ("Ertiga", "car"),
            ("Fronx", "car"),
            ("Grand Vitara", "car"),
            ("Swift", "car"),
            ("Wagon R", "car"),
        ],
    ),
    (
        "Hyundai",
        "car",
        [
            ("Aura", "car"),
            ("Creta", "car"),
            ("Exter", "car"),
            ("Grand i10 Nios", "car"),
            ("i20", "car"),
            ("Venue", "car"),
            ("Verna", "car"),
        ],
    ),
    (
        "Tata",
        "car",
        [
            ("Altroz", "car"),
            ("Harrier", "car"),
            ("Nexon", "car"),
            ("Nexon EV", "car"),
            ("Punch", "car"),
            ("Safari", "car"),
            ("Tiago", "car"),
            ("Tigor", "car"),
        ],
    ),
    (
        "Honda",
        "both",
        [
            ("Amaze", "car"),
            ("City", "car"),
            ("Elevate", "car"),
            ("Jazz", "car"),
            ("WR-V", "car"),
            ("Activa 6G", "bike"),
            ("CB350", "bike"),
            ("Dio", "bike"),
            ("Hornet 2.0", "bike"),
            ("Shine 125", "bike"),
            ("SP 125", "bike"),
            ("Unicorn", "bike"),
        ],
    ),
    (
        "Toyota",
        "car",
        [
            ("Fortuner", "car"),
            ("Glanza", "car"),
            ("Innova Crysta", "car"),
            ("Innova Hycross", "car"),
            ("Urban Cruiser Hyryder", "car"),
        ],
    ),
    (
        "Mahindra",
        "car",
        [
            ("Bolero", "car"),
            ("Scorpio-N", "car"),
            ("Scorpio Classic", "car"),
            ("Thar", "car"),
            ("XUV300", "car"),
            ("XUV 3XO", "car"),
            ("XUV700", "car"),
        ],
    ),
    (
        "Kia",
        "car",
        [
            ("Carens", "car"),
            ("Seltos", "car"),
            ("Sonet", "car"),
        ],
    ),
    (
        "Volkswagen",
        "car",
        [
            ("Polo", "car"),
            ("Taigun", "car"),
            ("Virtus", "car"),
        ],
    ),
    (
        "Skoda",
        "car",
        [
            ("Kushaq", "car"),
            ("Rapid", "car"),
            ("Slavia", "car"),
        ],
    ),
    (
        "Renault",
        "car",
        [
            ("Duster", "car"),
            ("Kiger", "car"),
            ("Kwid", "car"),
            ("Triber", "car"),
        ],
    ),
    (
        "MG",
        "car",
        [
            ("Astor", "car"),
            ("Comet EV", "car"),
            ("Hector", "car"),
            ("ZS EV", "car"),
        ],
    ),
    (
        "Hero",
        "bike",
        [
            ("Glamour", "bike"),
            ("HF Deluxe", "bike"),
            ("Karizma XMR", "bike"),
            ("Passion Pro", "bike"),
            ("Pleasure+", "bike"),
            ("Splendor+", "bike"),
            ("Xpulse 200 4V", "bike"),
        ],
    ),
    (
        "Bajaj",
        "bike",
        [
            ("Avenger Cruise 220", "bike"),
            ("Chetak Electric", "bike"),
            ("Dominar 400", "bike"),
            ("Platina 110", "bike"),
            ("Pulsar 150", "bike"),
            ("Pulsar NS200", "bike"),
            ("Pulsar N160", "bike"),
        ],
    ),
    (
        "TVS",
        "bike",
        [
            ("Apache RTR 160", "bike"),
            ("Apache RTR 200 4V", "bike"),
            ("iQube Electric", "bike"),
            ("Jupiter", "bike"),
            ("Ntorq 125", "bike"),
            ("Raider 125", "bike"),
            ("Ronin", "bike"),
        ],
    ),
    (
        "Royal Enfield",
        "bike",
        [
            ("Bullet 350", "bike"),
            ("Classic 350", "bike"),
            ("Continental GT 650", "bike"),
            ("Himalayan 450", "bike"),
            ("Hunter 350", "bike"),
            ("Interceptor 650", "bike"),
            ("Meteor 350", "bike"),
        ],
    ),
    (
        "Yamaha",
        "bike",
        [
            ("Aerox 155", "bike"),
            ("Fascino 125", "bike"),
            ("FZ-S Fi", "bike"),
            ("MT-15", "bike"),
            ("R15 V4", "bike"),
            ("RayZR 125", "bike"),
        ],
    ),
    (
        "Suzuki",
        "bike",
        [
            ("Access 125", "bike"),
            ("Avenis 125", "bike"),
            ("Burgman Street", "bike"),
            ("Gixxer SF", "bike"),
            ("V-Strom SX", "bike"),
        ],
    ),
    (
        "KTM",
        "bike",
        [
            ("200 Duke", "bike"),
            ("250 Duke", "bike"),
            ("390 Duke", "bike"),
            ("RC 200", "bike"),
        ],
    ),
    (
        "Ather",
        "bike",
        [
            ("450S", "bike"),
            ("450X", "bike"),
            ("Rizta", "bike"),
        ],
    ),
    (
        "Ola Electric",
        "bike",
        [
            ("S1 Air", "bike"),
            ("S1 Pro", "bike"),
            ("S1 X", "bike"),
        ],
    ),
]


def seed_indian_vehicles(brand_model, vehicle_model) -> tuple[int, int]:
    """Idempotently seed popular Indian vehicle brands and models."""
    brands_created = 0
    models_created = 0

    for brand_name, brand_type, models_list in INDIA_VEHICLES:
        brand_obj, b_created = brand_model.objects.get_or_create(
            slug=slugify(brand_name),
            defaults={
                "name": brand_name,
                "vehicle_type": brand_type,
                "is_popular": True,
            },
        )
        if b_created:
            brands_created += 1

        for model_name, model_type in models_list:
            _, m_created = vehicle_model.objects.get_or_create(
                brand=brand_obj,
                vehicle_type=model_type,
                slug=slugify(model_name),
                defaults={"name": model_name},
            )
            if m_created:
                models_created += 1

    return brands_created, models_created
