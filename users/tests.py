from unittest.mock import patch

from django.test import SimpleTestCase
from django.test import RequestFactory

from users.middleware import RoleBasedAccessMiddleware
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


class DoctorNameFormattingTests(SimpleTestCase):
    def test_doctor_title_is_not_duplicated(self):
        self.assertEqual(doctor_name('Dr. Dr Bukenya'), 'Dr. Bukenya')
        self.assertEqual(doctor_name('Bukenya'), 'Dr. Bukenya')
