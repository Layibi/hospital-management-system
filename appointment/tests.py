import unittest
from django.utils import timezone

from appointment.forms import AppointmentForm, AppointmentStatusForm


class ReceptionAppointmentFormTests(unittest.TestCase):
    def test_only_reason_is_required_for_front_desk_scheduling(self):
        form = AppointmentForm(allow_unscheduled=True)

        for field_name in ('doctor', 'date', 'start_time', 'end_time', 'appointment_type'):
            with self.subTest(field=field_name):
                self.assertFalse(form.fields[field_name].required)

        self.assertTrue(form.fields['reason'].required)
        self.assertEqual(form.initial['date'], timezone.localdate())

    def test_empty_reception_date_falls_back_to_today(self):
        form = AppointmentForm(allow_unscheduled=True)
        form.cleaned_data = {'date': None, 'is_emergency': False, 'appointment_type': ''}

        self.assertEqual(form.clean()['date'], timezone.localdate())

    def test_status_form_allows_later_schedule_updates(self):
        form = AppointmentStatusForm()

        for field_name in ('doctor', 'date', 'start_time', 'end_time'):
            with self.subTest(field=field_name):
                self.assertFalse(form.fields[field_name].required)
