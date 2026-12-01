from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalog.models import Product, StockMovement
from catalog.services import adjust_stock
from clients.models import Client
from core.models import CompanySettings
from core.validators import normalize_bd_phone

User = get_user_model()
Category = Product.Category
CustomerType = Client.CustomerType
Zone = Client.Zone

USERS = [
    {
        "username": "admin",
        "first_name": "Detox",
        "last_name": "Administrator",
        "email": "admin@example.com",
        "phone": "01711000201",
        "role": User.Role.ADMIN,
        "is_staff": True,
        "is_superuser": True,
    },
    {
        "username": "accounts",
        "first_name": "Mahbub",
        "last_name": "Alam",
        "email": "accounts@example.com",
        "phone": "01811000202",
        "role": User.Role.ACCOUNTANT,
        "is_staff": False,
        "is_superuser": False,
    },
    {
        "username": "staff",
        "first_name": "Sabbir",
        "last_name": "Hossain",
        "email": "staff@example.com",
        "phone": "01911000203",
        "role": User.Role.STAFF,
        "is_staff": False,
        "is_superuser": False,
    },
]

CLIENTS = [
    {
        "name": "Tanvir Ahmed",
        "customer_type": CustomerType.RETAIL,
        "phone": "01711000101",
        "email": "tanvir.ahmed@example.com",
        "address": "House 14, Road 3, Block C, Mohammadpur, Dhaka-1207",
        "area": "Mohammadpur",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
    },
    {
        "name": "Nusrat Jahan",
        "customer_type": CustomerType.RETAIL,
        "phone": "01811000102",
        "email": "nusrat.jahan@example.com",
        "address": "Flat 5B, House 27, Road 8A, Dhanmondi, Dhaka-1209",
        "area": "Dhanmondi",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
    },
    {
        "name": "Rafiqul Islam",
        "customer_type": CustomerType.RETAIL,
        "phone": "01911000103",
        "email": "",
        "address": "House 9, Road 12, Sector 7, Uttara, Dhaka-1230",
        "area": "Uttara",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
    },
    {
        "name": "Farhana Akter",
        "customer_type": CustomerType.RETAIL,
        "phone": "01611000104",
        "email": "farhana.akter@example.com",
        "address": "Flat 3A, House 41, Road 11, Banani, Dhaka-1213",
        "area": "Banani",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
    },
    {
        "name": "Tasnim Sultana",
        "customer_type": CustomerType.RETAIL,
        "phone": "01711000105",
        "email": "",
        "address": "House 22, Road 5, Section 10, Mirpur, Dhaka-1216",
        "area": "Mirpur",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
    },
    {
        "name": "Mahmudul Hasan",
        "customer_type": CustomerType.RETAIL,
        "phone": "01811000106",
        "email": "mahmudul.hasan@example.com",
        "address": "Road 2, Agrabad Commercial Area, Chattogram-4100",
        "area": "Agrabad",
        "district": "Chattogram",
        "delivery_zone": Zone.OUTSIDE,
    },
    {
        "name": "Sadia Rahman",
        "customer_type": CustomerType.RETAIL,
        "phone": "01911000107",
        "email": "",
        "address": "House 6, Zindabazar Road, Sylhet-3100",
        "area": "Zindabazar",
        "district": "Sylhet",
        "delivery_zone": Zone.OUTSIDE,
    },
    {
        "name": "Imran Hossain",
        "customer_type": CustomerType.RETAIL,
        "phone": "01611000108",
        "email": "imran.hossain@example.com",
        "address": "Shaheb Bazar, Boalia, Rajshahi-6100",
        "area": "Shaheb Bazar",
        "district": "Rajshahi",
        "delivery_zone": Zone.OUTSIDE,
    },
    {
        "name": "Pixel Arena Gaming Cafe",
        "customer_type": CustomerType.CORPORATE,
        "contact_person": "Shahriar Kabir",
        "phone": "01711000109",
        "email": "accounts@pixelarena.example.com",
        "address": "Level 3, Sector 3 Commercial Plaza, Uttara, Dhaka-1230",
        "area": "Uttara",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
        "bin_number": "1002345678901",
        "tin_number": "345678901234",
        "default_due_days": 15,
        "credit_limit": "150000.00",
    },
    {
        "name": "Banani Esports Lounge",
        "customer_type": CustomerType.CORPORATE,
        "contact_person": "Nazmul Haque",
        "phone": "01811000110",
        "email": "billing@bananiesports.example.com",
        "address": "4th Floor, 63 Kemal Ataturk Avenue, Banani, Dhaka-1213",
        "area": "Banani",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
        "bin_number": "1003456789012",
        "tin_number": "456789012345",
        "default_due_days": 10,
        "credit_limit": "100000.00",
    },
    {
        "name": "Rupayan Tech Solutions Ltd.",
        "customer_type": CustomerType.CORPORATE,
        "contact_person": "Mahbubur Rahman",
        "phone": "01911000111",
        "email": "procurement@rupayantech.example.com",
        "address": "Level 7, 52 Motijheel C/A, Dhaka-1000",
        "area": "Motijheel",
        "district": "Dhaka",
        "delivery_zone": Zone.INSIDE,
        "bin_number": "1004567890123",
        "tin_number": "567890123456",
        "default_due_days": 30,
        "credit_limit": "500000.00",
    },
    {
        "name": "Chattogram Gaming Hub",
        "customer_type": CustomerType.CORPORATE,
        "contact_person": "Jahidul Alam",
        "phone": "01611000112",
        "email": "hello@ctggaminghub.example.com",
        "address": "2nd Floor, GEC Circle, Chattogram-4000",
        "area": "GEC Circle",
        "district": "Chattogram",
        "delivery_zone": Zone.OUTSIDE,
        "bin_number": "1005678901234",
        "tin_number": "678901234567",
        "default_due_days": 7,
        "credit_limit": "80000.00",
    },
]

# sku, name, brand, category, unit_price, cost_price, warranty, opening_stock, low_stock_threshold
PRODUCTS = [
    ("MS-VXE-R1PRO", "VXE R1 Pro Wireless Gaming Mouse", "VXE", Category.MOUSE, "3200", "2450", "6 Months Seller Warranty", 18, 5),
    ("MS-ATK-RS7", "ATK RS7 Wireless Gaming Mouse", "ATK", Category.MOUSE, "5900", "4700", "1 Year Brand Warranty", 9, 4),
    ("MS-LGT-G102", "Logitech G102 Lightsync Gaming Mouse", "Logitech", Category.MOUSE, "2600", "2100", "2 Years Brand Warranty", 24, 6),
    ("MS-LGT-GPXS2", "Logitech G Pro X Superlight 2", "Logitech", Category.MOUSE, "17500", "15200", "2 Years Brand Warranty", 4, 3),
    ("MS-RZR-V3HS", "Razer Viper V3 HyperSpeed", "Razer", Category.MOUSE, "8200", "6900", "2 Years Brand Warranty", 6, 3),
    ("KB-MCH-G75", "MCHOSE G75 Wireless Mechanical Keyboard", "MCHOSE", Category.KEYBOARD, "7800", "6300", "6 Months Seller Warranty", 12, 4),
    ("KB-WTG-60HE", "Wooting 60HE Hall Effect Keyboard", "Wooting", Category.KEYBOARD, "28500", "25000", "1 Year Brand Warranty", 2, 2),
    ("KB-KCH-K2HE", "Keychron K2 HE Wireless Hall Effect Keyboard", "Keychron", Category.KEYBOARD, "21000", "18200", "1 Year Brand Warranty", 5, 2),
    ("KB-RDG-K552", "Redragon K552 Kumara TKL Mechanical Keyboard", "Redragon", Category.KEYBOARD, "4300", "3500", "1 Year Brand Warranty", 15, 5),
    ("AU-KZ-CASTOR", "KZ Castor Dual Dynamic Driver IEM", "KZ", Category.AUDIO, "4500", "3400", "6 Months Seller Warranty", 14, 4),
    ("AU-MDP-CHU2", "Moondrop Chu II IEM", "Moondrop", Category.AUDIO, "2900", "2200", "6 Months Seller Warranty", 20, 5),
    ("AU-MDP-DAWNPRO", "Moondrop Dawn Pro USB-C DAC Dongle", "Moondrop", Category.AUDIO, "4200", "3300", "6 Months Seller Warranty", 11, 4),
    ("AU-FIF-AM8", "Fifine AmpliGame AM8 USB Microphone", "Fifine", Category.AUDIO, "4800", "3900", "6 Months Seller Warranty", 7, 3),
    ("CT-8BD-U2C", "8BitDo Ultimate 2C Wireless Controller", "8BitDo", Category.CONTROLLER, "4200", "3300", "6 Months Seller Warranty", 10, 3),
    ("CT-XBX-WRLS", "Xbox Wireless Controller, Carbon Black", "Microsoft", Category.CONTROLLER, "9500", "8100", "6 Months Seller Warranty", 5, 3),
    ("MN-AOC-24G2SP", "AOC 24G2SP 24-inch 165Hz IPS Gaming Monitor", "AOC", Category.MONITOR, "18500", "16200", "3 Years Brand Warranty", 6, 2),
    ("MN-MSI-G244F", "MSI G244F E2 24-inch 180Hz Gaming Monitor", "MSI", Category.MONITOR, "17200", "15000", "3 Years Brand Warranty", 4, 2),
    ("MN-XMI-G27I", "Xiaomi G27i 27-inch 165Hz Gaming Monitor", "Xiaomi", Category.MONITOR, "22500", "19800", "1 Year Brand Warranty", 0, 2),
    ("AC-ART-HAYATE", "Artisan Ninja FX Hayate Otsu Mousepad, Large", "Artisan", Category.ACCESSORY, "6500", "5200", "7 Days Replacement", 6, 2),
    ("AC-GAT-MYP35", "Gateron Milky Yellow Pro Switch Set, 35 pcs", "Gateron", Category.ACCESSORY, "1450", "1050", "7 Days Replacement", 40, 10),
    ("AC-DTB-COILUSBC", "Coiled USB-C Aviator Cable", "Detox Tech", Category.ACCESSORY, "1800", "950", "7 Days Replacement", 22, 6),
]


class Command(BaseCommand):
    help = "Seed demo users, Bangladeshi clients and a PC peripherals catalog for Detox Tech BD."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default="DetoxDemo#2026",
            help="Password assigned to newly created demo users.",
        )
        parser.add_argument(
            "--skip-users", action="store_true", help="Do not create demo users."
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Allow seeding when DEBUG is False.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to seed demo data while DEBUG is False. Re-run with --force to override."
            )

        company = self._seed_company()
        created_users = [] if options["skip_users"] else self._seed_users(options["password"])
        admin_user = User.objects.filter(role=User.Role.ADMIN).order_by("pk").first()
        clients_created = self._seed_clients(admin_user)
        products_created = self._seed_products(admin_user)

        self.stdout.write(self.style.SUCCESS("Seed complete."))
        self.stdout.write(f"  Company profile : {company.name}")
        self.stdout.write(f"  Users created   : {len(created_users)}")
        self.stdout.write(f"  Clients created : {clients_created} of {len(CLIENTS)}")
        self.stdout.write(f"  Products created: {products_created} of {len(PRODUCTS)}")
        if created_users:
            self.stdout.write("")
            self.stdout.write("Demo sign-ins (change these passwords before any real use):")
            for username, role in created_users:
                self.stdout.write(f"  {username:<10} {role:<11} password: {options['password']}")
        self.stdout.write("")
        self.stdout.write(
            "Fill in bKash, Nagad, bank details, BIN and TIN under Settings > Company before issuing invoices."
        )

    def _seed_company(self):
        company = CompanySettings.load()
        if not company.phone:
            company.phone = company.whatsapp
            company.save()
        return company

    def _seed_users(self, password):
        created = []
        for data in USERS:
            if User.objects.filter(username=data["username"]).exists():
                continue
            extra = {key: value for key, value in data.items() if key not in ("username", "email")}
            User.objects.create_user(
                username=data["username"],
                email=data["email"],
                password=password,
                **extra,
            )
            created.append((data["username"], data["role"]))
        return created

    def _seed_clients(self, admin_user):
        created_count = 0
        for data in CLIENTS:
            phone = normalize_bd_phone(data["phone"])
            defaults = {key: value for key, value in data.items() if key != "phone"}
            defaults["created_by"] = admin_user
            _, created = Client.objects.get_or_create(phone=phone, defaults=defaults)
            created_count += int(created)
        return created_count

    def _seed_products(self, admin_user):
        created_count = 0
        for sku, name, brand, category, price, cost, warranty, stock, threshold in PRODUCTS:
            product, created = Product.objects.get_or_create(
                sku=sku,
                defaults={
                    "name": name,
                    "brand": brand,
                    "category": category,
                    "unit_price": price,
                    "cost_price": cost,
                    "default_vat_rate": 15,
                    "warranty_period": warranty,
                    "low_stock_threshold": threshold,
                },
            )
            if not created:
                continue
            created_count += 1
            if stock > 0:
                adjust_stock(
                    product,
                    stock,
                    StockMovement.Reason.OPENING,
                    note="Opening stock (seed data)",
                    user=admin_user,
                )
        return created_count
