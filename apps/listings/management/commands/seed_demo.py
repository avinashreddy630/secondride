"""Management command to seed sample SecondRide users and used bike/car listings."""

import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw

from apps.accounts.models import User
from apps.core.india_locations import seed_indian_locations
from apps.core.models import City, State
from apps.listings.images import process_listing_image
from apps.listings.india_vehicles import seed_indian_vehicles
from apps.listings.models import Brand, Listing, ListingImage, VehicleModel


def _make_sample_photo(title: str, bg_color: tuple[int, int, int]) -> SimpleUploadedFile:
    img = Image.new("RGB", (960, 600), color=bg_color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([24, 24, 936, 576], outline=(255, 255, 255), width=4)
    draw.text((52, 260), f"SecondRide Demo\n{title}", fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return SimpleUploadedFile("demo.jpg", buf.getvalue(), content_type="image/jpeg")


class Command(BaseCommand):
    help = "Seed demo verified sellers and realistic bike/car listings across India."

    def handle(self, *args, **options):
        seed_indian_locations(State, City)
        seed_indian_vehicles(Brand, VehicleModel)

        demo_sellers_spec = [
            ("aarav@secondride.in", "Aarav Kulkarni", "+919820111001", "MH", "Mumbai", True),
            ("diya@secondride.in", "Diya Menon", "+919845111002", "KA", "Bengaluru", True),
            ("rohit@secondride.in", "Rohit Verma", "+919811111003", "DL", "New Delhi", True),
            ("sanya@secondride.in", "Sanya Reddy", "+919849111004", "TS", "Hyderabad", True),
            ("karthik@secondride.in", "Karthik Rajan", "+919840111005", "TN", "Chennai", True),
            ("neha@secondride.in", "Neha Joshi", "+919823111006", "MH", "Pune", False),
        ]

        sellers = {}
        users_created = 0
        for email, full_name, phone, state_code, city_name, verified in demo_sellers_spec:
            state = State.objects.get(code=state_code)
            city = City.objects.get(state=state, name=city_name)
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": full_name,
                    "phone": phone,
                    "state": state,
                    "city": city,
                    "is_email_verified": verified,
                    "is_phone_verified": verified,
                },
            )
            if created:
                user.set_password("DemoPass!2026")
                user.save()
                users_created += 1
            sellers[email] = user

        demo_listings_spec = [
            (
                "aarav@secondride.in",
                "car",
                "Maruti Suzuki",
                "Swift",
                "VXi",
                2021,
                28400,
                1,
                "petrol",
                "manual",
                "Pearl White",
                "MH",
                "Mumbai",
                "Bandra West",
                545000,
                True,
                "Single-owner Swift VXi with full Maruti authorized service history and valid comprehensive insurance.",
                "active",
                (29, 78, 216),
            ),
            (
                "diya@secondride.in",
                "bike",
                "Royal Enfield",
                "Classic 350",
                "Signals",
                2022,
                11200,
                1,
                "petrol",
                "manual",
                "Marsh Grey",
                "KA",
                "Bengaluru",
                "Indiranagar",
                175000,
                False,
                "Well-maintained Royal Enfield Classic 350 dual-channel ABS with sump guard and touring seat.",
                "active",
                (21, 128, 61),
            ),
            (
                "rohit@secondride.in",
                "car",
                "Hyundai",
                "Creta",
                "SX Diesel",
                2020,
                44900,
                1,
                "diesel",
                "automatic",
                "Phantom Black",
                "DL",
                "New Delhi",
                "Vasant Kunj",
                1180000,
                True,
                "Top-spec automatic diesel Creta with panoramic sunroof, recent tyre change, and clean NCR RC.",
                "active",
                (30, 64, 175),
            ),
            (
                "sanya@secondride.in",
                "car",
                "Tata",
                "Nexon",
                "XZ+",
                2022,
                19500,
                1,
                "petrol",
                "manual",
                "Foliage Green",
                "TS",
                "Hyderabad",
                "Jubilee Hills",
                895000,
                True,
                "5-star GNCAP rated Tata Nexon XZ+ in spotless condition. Non-accidental, all records available.",
                "active",
                (15, 118, 110),
            ),
            (
                "karthik@secondride.in",
                "bike",
                "Honda",
                "Activa 6G",
                "Deluxe",
                2023,
                6800,
                1,
                "petrol",
                "automatic",
                "Matte Axis Grey",
                "TN",
                "Chennai",
                "Adyar",
                69000,
                False,
                "Smooth city scooter, first owner, serviced every 3,000 km at Honda dealership.",
                "active",
                (194, 65, 12),
            ),
            (
                "aarav@secondride.in",
                "bike",
                "Yamaha",
                "MT-15",
                "V2",
                2023,
                8400,
                1,
                "petrol",
                "manual",
                "Racing Blue",
                "MH",
                "Mumbai",
                "Andheri West",
                152000,
                True,
                "Weekend-ridden MT-15 V2 with USD forks, traction control, and zero scratches.",
                "active",
                (37, 99, 235),
            ),
            (
                "diya@secondride.in",
                "car",
                "Honda",
                "City",
                "ZX CVT",
                2019,
                51200,
                2,
                "petrol",
                "automatic",
                "Lunar Silver",
                "KA",
                "Bengaluru",
                "Koramangala",
                940000,
                True,
                "Honda City ZX CVT with paddle shifters, leather seats, and clean service record.",
                "active",
                (71, 85, 105),
            ),
            (
                "rohit@secondride.in",
                "bike",
                "Bajaj",
                "Pulsar NS200",
                "ABS",
                2021,
                16300,
                1,
                "petrol",
                "manual",
                "Burnt Red",
                "DL",
                "New Delhi",
                "Dwarka",
                114000,
                False,
                "Crisp engine, fresh chain-sprocket kit, ideal daily and highway commuter.",
                "active",
                (185, 28, 28),
            ),
            (
                "sanya@secondride.in",
                "bike",
                "TVS",
                "Apache RTR 200 4V",
                "Dual Channel ABS",
                2022,
                12900,
                1,
                "petrol",
                "manual",
                "Gloss Black",
                "TS",
                "Hyderabad",
                "Gachibowli",
                122000,
                True,
                "Riding modes + SmartXonnect enabled, single owner, spotless paint.",
                "active",
                (31, 41, 55),
            ),
            (
                "karthik@secondride.in",
                "car",
                "Mahindra",
                "Thar",
                "LX Hard Top",
                2022,
                22000,
                1,
                "diesel",
                "automatic",
                "Napoli Black",
                "TN",
                "Chennai",
                "Velachery",
                1475000,
                False,
                "4x4 diesel automatic hard-top Thar, stock condition with zero aftermarket electrical mods.",
                "active",
                (55, 65, 81),
            ),
            (
                "aarav@secondride.in",
                "car",
                "Maruti Suzuki",
                "Baleno",
                "Alpha",
                2018,
                61000,
                2,
                "petrol",
                "manual",
                "Nexa Blue",
                "MH",
                "Mumbai",
                "Powai",
                510000,
                False,
                "Sold to a verified buyer via SecondRide.",
                "sold",
                (30, 58, 138),
            ),
            (
                "diya@secondride.in",
                "bike",
                "Hero",
                "Xpulse 200 4V",
                "Rally Edition",
                2023,
                4200,
                1,
                "petrol",
                "manual",
                "White/Red",
                "KA",
                "Bengaluru",
                "HSR Layout",
                138000,
                True,
                "Draft listing ready to publish with trail tyres.",
                "draft",
                (234, 88, 12),
            ),
        ]

        listings_created = 0
        for spec in demo_listings_spec:
            (
                seller_email,
                v_type,
                brand_name,
                model_name,
                variant,
                year,
                km,
                owners,
                fuel,
                transmission,
                color,
                state_code,
                city_name,
                area,
                price,
                negotiable,
                desc,
                status,
                bg_color,
            ) = spec

            seller = sellers[seller_email]
            brand = Brand.objects.get(name=brand_name)
            v_model = VehicleModel.objects.get(brand=brand, vehicle_type=v_type, name=model_name)
            state = State.objects.get(code=state_code)
            city = City.objects.get(state=state, name=city_name)

            listing, created = Listing.objects.get_or_create(
                seller=seller,
                brand=brand,
                model=v_model,
                year=year,
                variant=variant,
                defaults={
                    "vehicle_type": v_type,
                    "km_driven": km,
                    "owners": owners,
                    "fuel": fuel,
                    "transmission": transmission,
                    "color": color,
                    "registration_state": state,
                    "price": price,
                    "price_negotiable": negotiable,
                    "state": state,
                    "city": city,
                    "area": area,
                    "description": desc,
                    "status": status,
                },
            )
            if created:
                listings_created += 1
                sample_upload = _make_sample_photo(listing.title, bg_color)
                main_file, thumb_file = process_listing_image(sample_upload)
                ListingImage.objects.create(
                    listing=listing,
                    image=main_file,
                    thumbnail=thumb_file,
                    position=0,
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded demo data: {users_created} new users, {listings_created} new listings "
                f"(total listings: {Listing.objects.count()})."
            )
        )
