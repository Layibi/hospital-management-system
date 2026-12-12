from django.test import SimpleTestCase

from users.middleware import RoleBasedAccessMiddleware
from users.models import User
from users.templatetags.name_formatting import doctor_name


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


class DoctorNameFormattingTests(SimpleTestCase):
    def test_doctor_title_is_not_duplicated(self):
        self.assertEqual(doctor_name('Dr. Dr Bukenya'), 'Dr. Bukenya')
        self.assertEqual(doctor_name('Bukenya'), 'Dr. Bukenya')
