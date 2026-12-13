from datetime import date
import unittest
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from patient.forms.patients import PatientRegistrationForm
from patient.models import Bed, Nurse, Patient, PatientAdmission, Room
from patient.normalization import normalize_name, normalize_phone, phone_search_key
from patient.selectors import find_available_nurse
from users.models import User


class PatientNormalizationTests(unittest.TestCase):
    def test_phone_normalization_handles_local_and_international_formats(self):
        self.assertEqual(normalize_phone('0779 316-478'), '256779316478')
        self.assertEqual(normalize_phone('+256 (779) 316 478'), '256779316478')

    def test_phone_search_key_preserves_partial_country_prefixes(self):
        self.assertEqual(phone_search_key('256779316478'), '779316478')
        self.assertEqual(phone_search_key('2567'), '2567')

    def test_name_normalization_collapses_spaces_and_case(self):
        self.assertEqual(normalize_name('  Amina   NAKATO '), 'amina nakato')

    def test_age_group_supplies_context_when_date_of_birth_is_missing(self):
        patient = Patient(date_of_birth=None, age_group='CHILD')

        self.assertIsNone(patient.age)
        self.assertEqual(patient.age_display, 'Child')


class PatientRegistrationOptionalFieldsTests(unittest.TestCase):
    def test_date_of_birth_and_emergency_contact_fields_are_optional(self):
        form = PatientRegistrationForm()

        for field_name in (
            'date_of_birth',
            'age_group',
            'emergency_contact_name',
            'emergency_contact_phone',
            'emergency_contact_relation',
        ):
            with self.subTest(field=field_name):
                self.assertFalse(form.fields[field_name].required)


class AdmissionNurseAssignmentTests(TestCase):
    def setUp(self):
        self.doctor = User.objects.create_user(
            username='admitting-doctor',
            password='test-password',
            role=User.DOCTOR,
            specialization=User.GENERAL_MEDICINE,
        )
        self.nurse_user = User.objects.create_user(
            username='assigned-nurse',
            password='test-password',
            role=User.NURSE,
        )
        self.nurse = Nurse.objects.create(
            nurse=self.nurse_user,
            assigned_floors=[3],
            is_on_duty=True,
            max_patients=5,
        )
        self.patient = Patient.objects.create(
            id=3,
            first_name='Admission',
            last_name='Patient',
            gender=Patient.FEMALE,
            date_of_birth=date(1990, 1, 1),
            phone='0700000000',
            address='Kampala',
            emergency_contact_name='Contact',
            emergency_contact_phone='0700000001',
            emergency_contact_relation='Relative',
        )
        self.room = Room.objects.create(
            room_number='F3-S01',
            floor=3,
            room_type=Room.STANDARD,
        )
        self.bed = Bed.objects.create(room=self.room, bed_number='B01')

    def _post_admission(self):
        return self.client.post(
            reverse('admission_create_for_patient', args=[self.patient.pk]),
            {
                'patient': self.patient.pk,
                'admitting_doctor': self.doctor.pk,
                'bed': self.bed.pk,
                'admission_type': PatientAdmission.REGULAR,
                'primary_diagnosis': 'Observation',
            },
        )

    def test_find_available_nurse_matches_assigned_floor_and_handles_none(self):
        self.assertEqual(find_available_nurse(3), self.nurse)
        self.assertIsNone(find_available_nurse(2))
        self.assertIsNone(find_available_nurse(None))

    def test_patient_specific_admission_post_assigns_nurse_and_occupies_bed(self):
        self.client.force_login(self.doctor)

        response = self._post_admission()

        self.assertEqual(response.status_code, 302)
        admission = PatientAdmission.objects.get(patient=self.patient)
        self.assertEqual(admission.assigned_nurse, self.nurse_user)
        self.bed.refresh_from_db()
        self.room.refresh_from_db()
        self.assertTrue(self.bed.is_occupied)
        self.assertTrue(self.room.is_occupied)

    def test_failed_admission_save_rolls_back_bed_and_room_updates(self):
        self.client.force_login(self.doctor)
        save_admission = PatientAdmission.save

        def save_then_fail(admission, *args, **kwargs):
            save_admission(admission, *args, **kwargs)
            raise RuntimeError('Simulated admission save failure')

        with patch.object(PatientAdmission, 'save', save_then_fail):
            with self.assertRaises(RuntimeError):
                self._post_admission()

        self.assertFalse(PatientAdmission.objects.filter(patient=self.patient).exists())
        self.bed.refresh_from_db()
        self.room.refresh_from_db()
        self.assertFalse(self.bed.is_occupied)
        self.assertFalse(self.room.is_occupied)
