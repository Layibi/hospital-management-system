from unittest.mock import patch

from django.test import SimpleTestCase
from django.test import RequestFactory

from users.middleware import RoleBasedAccessMiddleware
from users.forms.accounts import AdminUserUpdateForm, UserRegistrationForm, UserUpdateForm
from users.models import User
from users.templatetags.name_formatting import doctor_name
from users.views.dashboard import financial_overview


class FinanceAccessTests(SimpleTestCase):
    def setUp(self):
        self.middleware = RoleBasedAccessMiddleware(lambda request: None)

    def test_administrators_have_finance_access_by_role(self):
        user = User(role=User.ADMIN, can_view_finances=False)

        self.assertTrue(user.has_finance_access)

    def test_finance_access_is_opt_in_for_other_roles(self):
        doctor = User(role=User.DOCTOR)
        enabled_doctor = User(role=User.DOCTOR, can_view_finances=True)

        self.assertFalse(doctor.has_finance_access)
        self.assertTrue(enabled_doctor.has_finance_access)

    def test_finance_overview_route_respects_profile_capability(self):
        doctor = User(role=User.DOCTOR)
        enabled_doctor = User(role=User.DOCTOR, can_view_finances=True)

        self.assertFalse(self.middleware.check_permission(
            doctor,
            'financial_overview',
            '/users/financial-overview/',
        ))
        self.assertTrue(self.middleware.check_permission(
            enabled_doctor,
            'financial_overview',
            '/users/financial-overview/',
        ))

    @patch('users.views.dashboard.render')
    @patch('users.views.dashboard.financial_analytics')
    @patch('users.views.dashboard.financial_chart_data')
    def test_finance_overview_uses_selected_period(self, chart_data, analytics, render):
        request = RequestFactory().get('/users/financial-overview/', {'period': '90'})
        request.user = User(role=User.ADMIN)
        render.return_value = object()

        financial_overview(request)

        analytics.assert_called_once_with(days=90)
        chart_data.assert_called_once_with(days=90)
        self.assertEqual(render.call_args.args[2]['selected_days'], 90)

    @patch('users.views.dashboard.render')
    @patch('users.views.dashboard.financial_analytics')
    @patch('users.views.dashboard.financial_chart_data')
    def test_finance_overview_defaults_invalid_period_to_30_days(self, chart_data, analytics, render):
        request = RequestFactory().get('/users/financial-overview/', {'period': '999'})
        request.user = User(role=User.ADMIN)
        render.return_value = object()

        financial_overview(request)

        analytics.assert_called_once_with(days=30)
        chart_data.assert_called_once_with(days=30)


class PaymentAccessTests(SimpleTestCase):
    def setUp(self):
        self.middleware = RoleBasedAccessMiddleware(lambda request: None)

    def test_administrators_have_payment_access_by_role(self):
        administrator = User(role=User.ADMIN, can_receive_payment=False)

        self.assertTrue(administrator.has_payment_access)

    def test_payment_access_is_opt_in_for_other_roles(self):
        doctor = User(role=User.DOCTOR)
        enabled_doctor = User(role=User.DOCTOR, can_receive_payment=True)

        self.assertFalse(doctor.has_payment_access)
        self.assertTrue(enabled_doctor.has_payment_access)

    def test_payment_queue_routes_require_the_profile_capability(self):
        receptionist = User(role=User.RECEPTIONIST)
        enabled_doctor = User(role=User.DOCTOR, can_receive_payment=True)
        enabled_pharmacist = User(role=User.PHARMACIST, can_receive_payment=True)

        self.assertFalse(self.middleware.check_permission(
            receptionist,
            'reception_queue',
            '/lab/reception/',
        ))
        self.assertTrue(self.middleware.check_permission(
            enabled_doctor,
            'reception_queue',
            '/lab/reception/',
        ))
        self.assertTrue(self.middleware.check_permission(
            enabled_pharmacist,
            'order_status_api',
            '/lab/api/orders/12/status/',
        ))

    def test_payment_capability_is_admin_managed_only(self):
        self.assertIn('can_receive_payment', UserRegistrationForm.Meta.fields)
        self.assertIn('can_receive_payment', AdminUserUpdateForm.Meta.fields)
        self.assertNotIn('can_receive_payment', UserUpdateForm.Meta.fields)


class DoctorNameFormattingTests(SimpleTestCase):
    def test_doctor_title_is_not_duplicated(self):
        self.assertEqual(doctor_name('Dr. Dr Bukenya'), 'Dr. Bukenya')
        self.assertEqual(doctor_name('Bukenya'), 'Dr. Bukenya')
