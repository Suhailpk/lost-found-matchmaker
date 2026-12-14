from django.test import TestCase
from .models import User


class SetupTests(TestCase):
    def test_guest(self):
        self.assertEqual(self.client.get('/api/health/').json(),
                         {'database': 'ready', 'signed_in': False})

    def test_session(self):
        user = User.objects.create_user('demo', 'demo@example.test')
        self.assertFalse(user.is_staff)
        self.client.force_login(user)
        self.assertTrue(self.client.get('/api/health/').json()['signed_in'])
        self.client.logout()
        self.assertFalse(self.client.get('/api/health/').json()['signed_in'])
