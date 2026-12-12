import json
from datetime import date, time, timedelta
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from appointment.models import Appointment
from patient.models import Patient
from users.models import User

from .models import LabOrder, LabResult, LabTestCatalog


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class LabWorkflowTests(TestCase):
    def setUp(self):
        self.doctor = User.objects.create_user(
            username='doctor', password='test-password', first_name='Ada',
            last_name='Doctor', email='doctor@example.com',
            role=User.DOCTOR, specialization=User.GENERAL_MEDICINE,
        )
        self.receptionist = User.objects.create_user(
            username='reception', password='test-password', role=User.RECEPTIONIST,
            email='reception@example.com', can_receive_payment=True,
        )
        self.technician = User.objects.create_user(
            username='labtech', password='test-password', role=User.LAB_TECHNICIAN,
        )
        self.patient = Patient.objects.create(
            first_name='Grace', last_name='Patient', gender=Patient.FEMALE,
            date_of_birth=date(1990, 1, 1), phone='', address='Kampala',
            emergency_contact_name='Contact', emergency_contact_phone='0700000000',
            emergency_contact_relation='Relative',
        )
        self.appointment = Appointment.objects.create(
            patient=self.patient, doctor=self.doctor,
            date=date.today() + timedelta(days=1), start_time=time(9), end_time=time(9, 30),
            reason='Routine checkup', created_by=self.receptionist,
        )
        self.test = LabTestCatalog.objects.create(
            name='Full Blood Count', code='FBC', category='HEMATOLOGY',
            price='25000.00', sample_type='BLOOD',
            reference_range='4.0-10.0', unit='10^9/L',
        )

    def test_appointment_detail_formats_specialization_and_missing_fields(self):
        self.doctor.first_name = ''
        self.doctor.last_name = ''
        self.doctor.save(update_fields=['first_name', 'last_name'])
        Appointment.objects.filter(pk=self.appointment.pk).update(created_by=None)
        self.appointment.refresh_from_db()
        self.client.force_login(self.doctor)

        response = self.client.get(reverse('appointment_detail', args=[self.appointment.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Appointment Details')
        self.assertContains(response, 'General Medicine')
        self.assertContains(response, 'Not assigned')
        self.assertContains(response, '—')

    def test_lab_order_payment_sample_results_and_completion(self):
        self.client.force_login(self.doctor)
        response = self.client.post(
            reverse('lab:order_create_api'),
            data=json.dumps({
                'appointment_id': self.appointment.pk,
                'test_ids': [self.test.pk],
                'notes': 'Check blood count',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        order_id = response.json()['id']
        order = LabOrder.objects.get(pk=order_id)
        self.assertEqual(order.status, LabOrder.PENDING_PAYMENT)
        self.assertEqual(order.items.get().price_at_order, Decimal('25000.00'))

        self.client.force_login(self.receptionist)
        response = self.client.post(
            reverse('lab:order_status_api', args=[order_id]),
            data=json.dumps({'status': LabOrder.PAID}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)

        self.client.force_login(self.technician)
        self.assertEqual(self.client.get(reverse('lab:catalog')).status_code, 200)
        response = self.client.post(
            reverse('lab:order_status_api', args=[order_id]),
            data=json.dumps({'status': LabOrder.SAMPLE_COLLECTED}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(reverse('lab:dashboard')).status_code, 200)

        item = order.items.get()
        response = self.client.post(
            reverse('lab:result_api', args=[item.pk]),
            data=json.dumps({'result_value': '7.2', 'abnormal_flag': LabResult.NORMAL}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['result_value'], '7.2')
        response = self.client.post(
            reverse('lab:order_status_api', args=[order_id]),
            data=json.dumps({'status': LabOrder.COMPLETED}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LabOrder.objects.get(pk=order_id).status, LabOrder.COMPLETED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertCountEqual(
            mail.outbox[0].to,
            ['doctor@example.com', 'reception@example.com'],
        )

    def test_lab_order_cannot_complete_without_results(self):
        order = LabOrder.objects.create(
            patient=self.patient, appointment=self.appointment, ordered_by=self.doctor,
            status=LabOrder.IN_PROGRESS,
        )
        order.items.create(test=self.test, price_at_order=self.test.price)
        self.client.force_login(self.technician)

        response = self.client.post(
            reverse('lab:order_status_api', args=[order.pk]),
            data=json.dumps({'status': LabOrder.COMPLETED}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 409)

    def test_doctor_dashboard_lists_and_reviews_completed_results(self):
        order = LabOrder.objects.create(
            patient=self.patient,
            appointment=self.appointment,
            ordered_by=self.doctor,
            status=LabOrder.COMPLETED,
        )
        item = order.items.create(test=self.test, price_at_order=self.test.price)
        LabResult.objects.create(
            lab_order_item=item,
            result_value='12.4',
            abnormal_flag=LabResult.HIGH,
            verified_by=self.technician,
        )
        self.client.force_login(self.doctor)

        response = self.client.get(reverse('doctor_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Pending Lab Results')
        self.assertContains(response, '12.4')
        self.assertEqual(response.context['pending_lab_results_count'], 1)

        response = self.client.post(reverse('lab:review_order', args=[order.pk]))

        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.doctor_reviewed_by, self.doctor)
        self.assertIsNotNone(order.doctor_reviewed_at)

    def test_lab_technician_can_add_catalog_test_through_api(self):
        self.client.force_login(self.technician)

        response = self.client.post(
            reverse('lab:catalog_api'),
            data=json.dumps({
                'name': 'Urinalysis',
                'code': 'UA',
                'category': 'BIOCHEMISTRY',
                'price': 12000,
                'sample_type': 'URINE',
                'reference_range': 'Negative',
                'unit': '',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(LabTestCatalog.objects.get(code='UA').price, Decimal('12000.00'))

    def test_receptionist_can_create_walk_in_order_and_view_queue_on_dashboard(self):
        self.client.force_login(self.receptionist)

        response = self.client.post(reverse('lab:create_walk_in_order'), {
            'patient_id': self.patient.pk,
            'test_ids': [self.test.pk],
        })

        self.assertEqual(response.status_code, 302)
        order = LabOrder.objects.get()
        self.assertIsNone(order.appointment_id)
        self.assertIsNone(order.ordered_by_id)
        queue_response = self.client.get(reverse('lab:reception_queue'))
        self.assertEqual(queue_response.status_code, 200)
        dashboard_response = self.client.get(reverse('receptionist_dashboard'))
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertEqual(dashboard_response.context['payment_confirmation_count'], 1)

    def test_lab_payment_confirmation_requires_profile_capability(self):
        order = LabOrder.objects.create(
            patient=self.patient,
            appointment=self.appointment,
            ordered_by=self.doctor,
        )
        order.items.create(test=self.test, price_at_order=self.test.price)
        self.receptionist.can_receive_payment = False
        self.receptionist.save(update_fields=['can_receive_payment'])
        self.client.force_login(self.receptionist)

        response = self.client.post(reverse('lab:confirm_payment', args=[order.pk]))
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, LabOrder.PENDING_PAYMENT)

        response = self.client.post(
            reverse('lab:order_status_api', args=[order.pk]),
            data=json.dumps({'status': LabOrder.PAID}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        dashboard_response = self.client.get(reverse('receptionist_dashboard'))
        self.assertNotContains(dashboard_response, 'Pending lab payments')
