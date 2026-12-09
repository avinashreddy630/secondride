"""Reference data for all Indian States, Union Territories, and their major cities."""

from django.utils.text import slugify

INDIA_LOCATIONS = [
    # 28 States
    (
        "Andhra Pradesh",
        "AP",
        False,
        [
            "Visakhapatnam",
            "Vijayawada",
            "Guntur",
            "Tirupati",
            "Kurnool",
            "Nellore",
            "Rajahmundry",
            "Kakinada",
        ],
    ),
    ("Arunachal Pradesh", "AR", False, ["Itanagar", "Naharlagun", "Pasighat", "Tawang"]),
    ("Assam", "AS", False, ["Guwahati", "Silchar", "Dibrugarh", "Jorhat", "Nagaon", "Tinsukia"]),
    ("Bihar", "BR", False, ["Patna", "Gaya", "Bhagalpur", "Muzaffarpur", "Purnia", "Darbhanga"]),
    ("Chhattisgarh", "CG", False, ["Raipur", "Bhilai", "Bilaspur", "Korba", "Durg"]),
    ("Goa", "GA", False, ["Panaji", "Margao", "Vasco da Gama", "Mapusa", "Ponda"]),
    (
        "Gujarat",
        "GJ",
        False,
        ["Ahmedabad", "Surat", "Vadodara", "Rajkot", "Bhavnagar", "Jamnagar", "Gandhinagar"],
    ),
    (
        "Haryana",
        "HR",
        False,
        ["Gurugram", "Faridabad", "Panipat", "Ambala", "Hisar", "Karnal", "Rohtak"],
    ),
    ("Himachal Pradesh", "HP", False, ["Shimla", "Dharamshala", "Solan", "Mandi", "Kullu"]),
    ("Jharkhand", "JH", False, ["Ranchi", "Jamshedpur", "Dhanbad", "Bokaro", "Hazaribagh"]),
    (
        "Karnataka",
        "KA",
        False,
        ["Bengaluru", "Mysuru", "Mangaluru", "Hubballi-Dharwad", "Belagavi", "Kalaburagi"],
    ),
    (
        "Kerala",
        "KL",
        False,
        ["Kochi", "Thiruvananthapuram", "Kozhikode", "Thrissur", "Kollam", "Kannur"],
    ),
    ("Madhya Pradesh", "MP", False, ["Indore", "Bhopal", "Jabalpur", "Gwalior", "Ujjain", "Sagar"]),
    (
        "Maharashtra",
        "MH",
        False,
        ["Mumbai", "Pune", "Nagpur", "Nashik", "Thane", "Chhatrapati Sambhajinagar", "Kolhapur"],
    ),
    ("Manipur", "MN", False, ["Imphal", "Thoubal", "Bishnupur"]),
    ("Meghalaya", "ML", False, ["Shillong", "Tura", "Jowai"]),
    ("Mizoram", "MZ", False, ["Aizawl", "Lunglei", "Champhai"]),
    ("Nagaland", "NL", False, ["Kohima", "Dimapur", "Mokokchung"]),
    (
        "Odisha",
        "OD",
        False,
        ["Bhubaneswar", "Cuttack", "Rourkela", "Berhampur", "Sambalpur", "Puri"],
    ),
    ("Punjab", "PB", False, ["Ludhiana", "Amritsar", "Jalandhar", "Patiala", "Bathinda", "Mohali"]),
    ("Rajasthan", "RJ", False, ["Jaipur", "Jodhpur", "Udaipur", "Kota", "Ajmer", "Bikaner"]),
    ("Sikkim", "SK", False, ["Gangtok", "Namchi", "Gyalshing"]),
    (
        "Tamil Nadu",
        "TN",
        False,
        ["Chennai", "Coimbatore", "Madurai", "Tiruchirappalli", "Salem", "Tirunelveli", "Vellore"],
    ),
    ("Telangana", "TS", False, ["Hyderabad", "Warangal", "Nizamabad", "Karimnagar", "Khammam"]),
    ("Tripura", "TR", False, ["Agartala", "Udaipur", "Dharmanagar"]),
    (
        "Uttar Pradesh",
        "UP",
        False,
        ["Lucknow", "Kanpur", "Ghaziabad", "Agra", "Varanasi", "Meerut", "Prayagraj", "Noida"],
    ),
    ("Uttarakhand", "UK", False, ["Dehradun", "Haridwar", "Haldwani", "Roorkee", "Nainital"]),
    ("West Bengal", "WB", False, ["Kolkata", "Howrah", "Siliguri", "Durgapur", "Asansol"]),
    # 8 Union Territories
    ("Andaman and Nicobar Islands", "AN", True, ["Port Blair"]),
    ("Chandigarh", "CH", True, ["Chandigarh"]),
    ("Dadra and Nagar Haveli and Daman and Diu", "DN", True, ["Daman", "Diu", "Silvassa"]),
    ("Delhi", "DL", True, ["New Delhi", "North Delhi", "South Delhi", "Dwarka", "Rohini"]),
    ("Jammu and Kashmir", "JK", True, ["Srinagar", "Jammu", "Anantnag", "Baramulla"]),
    ("Ladakh", "LA", True, ["Leh", "Kargil"]),
    ("Lakshadweep", "LD", True, ["Kavaratti"]),
    ("Puducherry", "PY", True, ["Puducherry", "Karaikal", "Yanam", "Mahe"]),
]


def seed_indian_locations(state_model, city_model) -> tuple[int, int]:
    """Idempotently seed all Indian states, union territories, and cities."""
    states_created = 0
    cities_created = 0

    for state_name, code, is_ut, cities in INDIA_LOCATIONS:
        state_obj, created = state_model.objects.get_or_create(
            code=code,
            defaults={
                "name": state_name,
                "slug": slugify(state_name),
                "is_union_territory": is_ut,
            },
        )
        if created:
            states_created += 1

        for city_name in cities:
            _, city_created = city_model.objects.get_or_create(
                state=state_obj,
                slug=slugify(city_name),
                defaults={"name": city_name},
            )
            if city_created:
                cities_created += 1

    return states_created, cities_created
