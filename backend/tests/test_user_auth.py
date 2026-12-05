"""Email-verification gate for the password signup form — mocked at the
UserRepository/mailer boundary, same style as test_admin.py.
Run from backend/:  py -m unittest discover -s tests -v"""

import unittest
from datetime import timedelta
from unittest import mock

from app.modules.user import service
from app.modules.user.repository import UserRepository
from app.shared.errors import BadRequestError, UnauthorizedError
from app.shared.utils import now_utc


def user_doc(**overrides):
    base = {
        "_id": "u1", "email": "a@b.com", "fullName": "A B", "firstName": "A", "lastName": "B",
        "password": "hashed", "isActive": True,
    }
    base.update(overrides)
    return base


class RegisterSendsVerificationTests(unittest.TestCase):
    def test_register_creates_unverified_user_and_sends_email_no_token_returned(self):
        with mock.patch.object(UserRepository, "find_by_email", return_value=None), \
             mock.patch.object(UserRepository, "create", return_value=user_doc(emailVerified=False)) as create, \
             mock.patch.object(service, "mailer") as mailer:
            result = service.register({"fullName": "A B", "email": "a@b.com", "password": "password1"})

        self.assertTrue(result["verificationRequired"])
        self.assertNotIn("token", result)
        self.assertFalse(create.call_args[0][0]["emailVerified"])
        mailer.send_email.assert_called_once()


class LoginVerificationGateTests(unittest.TestCase):
    def _login(self, user):
        with mock.patch.object(UserRepository, "find_by_email", return_value=user), \
             mock.patch.object(service, "_verify_password", return_value=True), \
             mock.patch.object(UserRepository, "update_by_id", return_value=user):
            return service.login({"email": "a@b.com", "password": "password1"})

    def test_explicitly_unverified_user_is_blocked(self):
        with self.assertRaises(UnauthorizedError):
            self._login(user_doc(emailVerified=False))

    def test_verified_user_can_log_in(self):
        result = self._login(user_doc(emailVerified=True))
        self.assertTrue(result["success"])

    def test_legacy_user_with_no_emailVerified_field_can_still_log_in(self):
        """A password account created before this feature has no
        emailVerified key at all — must be grandfathered in, not locked
        out."""
        result = self._login(user_doc())
        self.assertTrue(result["success"])


class VerifyEmailTests(unittest.TestCase):
    def test_valid_token_verifies_and_returns_a_login_token(self):
        pending = user_doc(emailVerified=False, emailVerificationExpires=now_utc() + timedelta(hours=1))
        with mock.patch.object(UserRepository, "find_by_verification_token", return_value=pending), \
             mock.patch.object(UserRepository, "update_by_id", return_value=user_doc(emailVerified=True)):
            result = service.verify_email({"token": "tok"})
        self.assertTrue(result["success"])
        self.assertIn("token", result)

    def test_expired_token_is_rejected(self):
        expired = user_doc(emailVerified=False, emailVerificationExpires=now_utc() - timedelta(hours=1))
        with mock.patch.object(UserRepository, "find_by_verification_token", return_value=expired):
            with self.assertRaises(BadRequestError):
                service.verify_email({"token": "tok"})

    def test_unknown_token_is_rejected(self):
        with mock.patch.object(UserRepository, "find_by_verification_token", return_value=None):
            with self.assertRaises(BadRequestError):
                service.verify_email({"token": "does-not-exist"})


if __name__ == "__main__":
    unittest.main()
