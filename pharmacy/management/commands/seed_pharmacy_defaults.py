from django.core.management.base import BaseCommand
from django.db import transaction

from pharmacy.models import Category, Manufacturer


MEDICINE_CATEGORIES = (
    ('Analgesics & Antipyretics', 'Pain relief and fever-reducing medicines.'),
    ('Antibiotics', 'Medicines used to treat bacterial infections.'),
    ('Antimalarials', 'Medicines used to prevent or treat malaria.'),
    ('Antihistamines', 'Medicines used to treat allergic conditions.'),
    ('Gastrointestinal', 'Medicines for digestive and gastrointestinal conditions.'),
    ('Cardiovascular', 'Medicines for heart and blood vessel conditions.'),
    ('Vitamins & Supplements', 'Vitamins, minerals, and nutritional supplements.'),
    ('Antiseptics & Wound Care', 'Antiseptics and supplies for wound care.'),
    ('Consumables', 'Routine medical and pharmacy consumables.'),
)

MANUFACTURERS = (
    ('CiplaQCIL', 'Uganda'),
    ('Rene Industries', 'Uganda'),
    ('Kampala Pharmaceutical Industries (KPI)', 'Uganda'),
    ('Abacus Parenteral Drugs', 'Uganda'),
    ('Pfizer', 'United States'),
    ('Johnson & Johnson', 'United States'),
    ('Roche', 'Switzerland'),
    ('Novartis', 'Switzerland'),
    ('Merck & Co.', 'United States'),
    ('GlaxoSmithKline', 'United Kingdom'),
    ('Sanofi', 'France'),
    ('AstraZeneca', 'United Kingdom'),
    ('Bayer', 'Germany'),
    ('Boehringer Ingelheim', 'Germany'),
    ('Cipla', 'India'),
    ('Sun Pharmaceutical', 'India'),
    ("Dr. Reddy's Laboratories", 'India'),
)


class Command(BaseCommand):
    help = 'Seed standard pharmacy medicine categories and manufacturers.'

    @transaction.atomic
    def handle(self, *args, **options):
        created_categories = 0
        if not Category.objects.filter(type=Category.MEDICINE).exists():
            for name, description in MEDICINE_CATEGORIES:
                _, created = Category.objects.get_or_create(
                    name=name,
                    type=Category.MEDICINE,
                    defaults={'description': description},
                )
                created_categories += int(created)

        created_manufacturers = 0
        for name, country in MANUFACTURERS:
            manufacturer, created = Manufacturer.objects.get_or_create(
                name=name,
                defaults={'country': country},
            )
            created_manufacturers += int(created)
            if not created and not manufacturer.country:
                manufacturer.country = country
                manufacturer.save(update_fields=('country', 'updated_at'))

        self.stdout.write(self.style.SUCCESS(
            f'Created {created_categories} medicine categories and '
            f'{created_manufacturers} manufacturers.'
        ))
