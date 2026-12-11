from django.core.management import call_command
from django.test import TestCase

from pharmacy.models import Category, Manufacturer


class SeedPharmacyDefaultsTests(TestCase):
    def test_command_seeds_default_catalog_idempotently(self):
        call_command('seed_pharmacy_defaults')

        self.assertTrue(Category.objects.filter(
            name='Antimalarials',
            type=Category.MEDICINE,
        ).exists())
        self.assertTrue(Manufacturer.objects.filter(name='CiplaQCIL').exists())
        self.assertTrue(Manufacturer.objects.filter(name='Abacus Parenteral Drugs').exists())

        category_count = Category.objects.count()
        manufacturer_count = Manufacturer.objects.count()
        call_command('seed_pharmacy_defaults')

        self.assertEqual(Category.objects.count(), category_count)
        self.assertEqual(Manufacturer.objects.count(), manufacturer_count)
