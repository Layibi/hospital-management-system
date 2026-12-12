import json
from datetime import date

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from patient.models import Patient
from pharmacy.models import Category, Manufacturer, MedicineItem, PrescriptionLine, Supplier
from users.models import User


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


class ClinicalPrescriptionLineTests(TestCase):
    def setUp(self):
        self.doctor = User.objects.create_user(
            username='prescribing-doctor',
            password='test-password',
            role=User.DOCTOR,
            specialization=User.GENERAL_MEDICINE,
        )
        self.patient = Patient.objects.create(
            first_name='Patient',
            last_name='Example',
            gender=Patient.FEMALE,
            date_of_birth=date(1990, 1, 1),
            phone='0700000000',
            address='Kampala',
            emergency_contact_name='Contact',
            emergency_contact_phone='0700000001',
            emergency_contact_relation='Relative',
        )
        category = Category.objects.create(name='Tablets', type=Category.MEDICINE)
        supplier = Supplier.objects.create(name='Clinic Supplier', phone='0700000002', address='Kampala')
        self.medicine = MedicineItem.objects.create(
            name='Example Medicine',
            generic_name='Example ingredient',
            category=category,
            supplier=supplier,
            purchase_price='500.00',
            selling_price='800.00',
            stock_quantity=12,
            dosage_form='Tablet',
            strength='500 mg',
        )

    def test_api_keeps_inventory_custom_and_unavailable_form_lines_distinct(self):
        self.client.force_login(self.doctor)

        response = self.client.post(
            reverse('prescription_create_api'),
            data=json.dumps({
                'patient_id': self.patient.pk,
                'lines': [
                    {
                        'medicine_id': self.medicine.pk,
                        'dosage': '1 tablet',
                    },
                    {
                        'medicine_id': self.medicine.pk,
                        'medication_name': self.medicine.name,
                        'dosage_form': 'Syrup',
                        'strength': '250 mg',
                        'dosage': '5 ml',
                    },
                    {
                        'medication_name': 'External medicine',
                        'dosage': '1 capsule',
                    },
                ],
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        inventory_line, unavailable_line, custom_line = PrescriptionLine.objects.order_by('id')
        self.assertTrue(inventory_line.is_from_inventory)
        self.assertEqual(inventory_line.medicine, self.medicine)
        self.assertTrue(unavailable_line.is_unavailable_form)
        self.assertIsNone(unavailable_line.medicine)
        self.assertIn('source externally', unavailable_line.availability_note)
        self.assertTrue(custom_line.is_custom)
        self.assertIn('source externally', custom_line.availability_note)

    def test_api_returns_validation_error_for_non_text_prescription_fields(self):
        self.client.force_login(self.doctor)

        response = self.client.post(
            reverse('prescription_create_api'),
            data=json.dumps({
                'patient_id': self.patient.pk,
                'lines': [{
                    'medication_name': ['invalid'],
                    'dosage': '1 tablet',
                }],
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('Medication name must be text', response.json()['error'])

    def test_inventory_prescription_can_open_a_patient_linked_sale(self):
        pharmacist = User.objects.create_user(
            username='dispensing-pharmacist',
            password='test-password',
            role=User.PHARMACIST,
        )
        self.client.force_login(pharmacist)

        response = self.client.get(reverse('add_sale'), {
            'patient_id': self.patient.pk,
            'medicine_id': self.medicine.pk,
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['selected_patient'], self.patient)
        self.assertEqual(response.context['selected_medicine'], self.medicine)
        self.assertContains(response, f'medicine.id === {self.medicine.pk}')
