"""Admin module tests — mocked at the function boundary (no real/fake Mongo),
same style as test_question_judge.py and test_evaluator.py.
Run from backend/:  py -m unittest discover -s tests -v"""

import unittest
from types import SimpleNamespace
from unittest import mock

from app.modules.admin import dependencies, repository, service
from app.modules.admin.schemas import PatchQuestionBody, PatchUserBody
from app.shared.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError, UnauthorizedError


def user_doc(**overrides):
    base = {"_id": "u1", "email": "a@b.com", "fullName": "A B", "role": "admin", "isActive": True, "password": "hash-should-never-leak"}
    base.update(overrides)
    return base


# ---- require_admin ---------------------------------------------------------


class RequireAdminTests(unittest.TestCase):
    def _call(self, authorization="Bearer tok"):
        return dependencies.require_admin(request=SimpleNamespace(), authorization=authorization)

    def test_no_token_is_401(self):
        with mock.patch.object(dependencies, "get_user_from_token", side_effect=UnauthorizedError("Access denied. No token provided.")):
            with self.assertRaises(UnauthorizedError):
                self._call(authorization="")

    def test_normal_user_is_403(self):
        with mock.patch.object(dependencies, "get_user_from_token", return_value=user_doc(role="user")):
            with self.assertRaises(ForbiddenError):
                self._call()

    def test_missing_role_field_is_403(self):
        """A user document from before the admin module existed has no
        `role` key at all — must be treated as "user", not crash or pass."""
        doc = user_doc()
        del doc["role"]
        with mock.patch.object(dependencies, "get_user_from_token", return_value=doc):
            with self.assertRaises(ForbiddenError):
                self._call()

    def test_admin_passes(self):
        with mock.patch.object(dependencies, "get_user_from_token", return_value=user_doc(role="admin")):
            result = self._call()
        self.assertEqual(result["role"], "admin")

    def test_demoted_or_disabled_admin_loses_access_next_request(self):
        """get_user_from_token re-reads the DB every call (it's not patched
        to return a static value here) — this test simulates that by
        changing the mocked return value between two require_admin calls,
        exactly like a demotion/disable landing between two requests."""
        with mock.patch.object(dependencies, "get_user_from_token", return_value=user_doc(role="admin")):
            self._call()  # first request: still admin, passes
        with mock.patch.object(dependencies, "get_user_from_token", return_value=user_doc(role="user")):
            with self.assertRaises(ForbiddenError):
                self._call()  # second request: demoted, rejected
        with mock.patch.object(dependencies, "get_user_from_token", side_effect=UnauthorizedError("Token is no longer valid. Please log in again.")):
            with self.assertRaises(UnauthorizedError):
                self._call()  # or disabled: get_user_from_token itself rejects it


class ClientIpTests(unittest.TestCase):
    def test_prefers_forwarded_header(self):
        request = SimpleNamespace(headers={"x-forwarded-for": "1.2.3.4, 5.6.7.8"}, client=SimpleNamespace(host="9.9.9.9"))
        self.assertEqual(dependencies.client_ip(request), "1.2.3.4")

    def test_falls_back_to_client_host(self):
        request = SimpleNamespace(headers={}, client=SimpleNamespace(host="9.9.9.9"))
        self.assertEqual(dependencies.client_ip(request), "9.9.9.9")

    def test_no_client_is_empty_string(self):
        request = SimpleNamespace(headers={}, client=None)
        self.assertEqual(dependencies.client_ip(request), "")


# ---- pure aggregation shaping (fixture data, no DB) ------------------------


class HistogramTests(unittest.TestCase):
    def test_buckets_label_correctly(self):
        raw = [{"_id": 0, "count": 2}, {"_id": 70, "count": 5}, {"_id": 100, "count": 1}]
        result = service.histogram_buckets(raw)
        self.assertEqual(result["0-9"], 2)
        self.assertEqual(result["70-79"], 5)
        self.assertEqual(result["100"], 1)
        self.assertEqual(result["10-19"], 0)

    def test_empty_input_is_all_zero(self):
        result = service.histogram_buckets([])
        self.assertTrue(all(count == 0 for count in result.values()))


class JudgeOutcomeRateTests(unittest.TestCase):
    def test_no_data_is_null_rates(self):
        self.assertEqual(service.judge_outcome_rates([]), {"totalQuestions": 0, "fallbackRate": None, "regenerationRate": None})

    def test_rates_computed_correctly(self):
        outcomes = [
            {"maxAttempt": 1, "anyFallback": 0},
            {"maxAttempt": 3, "anyFallback": 0},
            {"maxAttempt": 1, "anyFallback": 1},
            {"maxAttempt": 5, "anyFallback": 1},
        ]
        result = service.judge_outcome_rates(outcomes)
        self.assertEqual(result["totalQuestions"], 4)
        self.assertEqual(result["fallbackRate"], 0.5)
        self.assertEqual(result["regenerationRate"], 0.5)


class RoleQueryTests(unittest.TestCase):
    def test_user_role_matches_missing_field_too(self):
        query = repository.role_query("user")
        self.assertIn({"role": "user"}, query["$or"])
        self.assertIn({"role": {"$exists": False}}, query["$or"])

    def test_admin_role_is_exact(self):
        self.assertEqual(repository.role_query("admin"), {"role": "admin"})


# ---- users: pagination, sensitive fields, self/last-admin protection ------


class ListUsersTests(unittest.TestCase):
    def test_page_size_capped_at_100(self):
        with mock.patch.object(repository, "find_users", return_value=([], 0)) as find_users:
            service.list_users(page=1, limit=9999)
        _query, _sort_field, _sort_dir, _skip, limit = find_users.call_args[0]
        self.assertEqual(limit, 100)

    def test_user_view_never_includes_password(self):
        with mock.patch.object(repository, "find_users", return_value=([user_doc()], 1)):
            result = service.list_users()
        self.assertNotIn("password", result["items"][0])


class PatchUserTests(unittest.TestCase):
    def test_admin_cannot_change_own_role(self):
        admin = user_doc(_id="u1")
        with self.assertRaises(ConflictError):
            service.patch_user(admin, "u1", PatchUserBody(role="user"), ip="1.1.1.1")

    def test_admin_cannot_disable_self(self):
        admin = user_doc(_id="u1")
        with self.assertRaises(ConflictError):
            service.patch_user(admin, "u1", PatchUserBody(isActive=False), ip="1.1.1.1")

    def test_cannot_demote_last_active_admin(self):
        admin = user_doc(_id="admin-self")
        target = user_doc(_id="last-admin", role="admin", isActive=True)
        with mock.patch.object(repository, "find_user_by_id", return_value=target), mock.patch.object(repository, "count_admins", return_value=1):
            with self.assertRaises(ConflictError):
                service.patch_user(admin, "last-admin", PatchUserBody(role="user"), ip="1.1.1.1")

    def test_can_demote_when_another_admin_remains(self):
        admin = user_doc(_id="admin-self")
        target = user_doc(_id="other-admin", role="admin", isActive=True)
        with mock.patch.object(repository, "find_user_by_id", return_value=target), \
             mock.patch.object(repository, "count_admins", return_value=2), \
             mock.patch.object(repository, "update_user", return_value={**target, "role": "user"}) as update_user, \
             mock.patch.object(repository, "write_audit_log") as write_audit_log:
            service.patch_user(admin, "other-admin", PatchUserBody(role="user"), ip="1.1.1.1")
        update_user.assert_called_once()
        write_audit_log.assert_called_once()

    def test_no_changes_is_bad_request(self):
        admin = user_doc(_id="admin-self")
        target = user_doc(_id="someone-else")
        with mock.patch.object(repository, "find_user_by_id", return_value=target):
            with self.assertRaises(BadRequestError):
                service.patch_user(admin, "someone-else", PatchUserBody(), ip="1.1.1.1")

    def test_target_not_found(self):
        admin = user_doc(_id="admin-self")
        with mock.patch.object(repository, "find_user_by_id", return_value=None):
            with self.assertRaises(NotFoundError):
                service.patch_user(admin, "missing", PatchUserBody(isActive=False), ip="1.1.1.1")


class DeleteUserTests(unittest.TestCase):
    def test_cannot_delete_self(self):
        admin = user_doc(_id="u1")
        with self.assertRaises(ConflictError):
            service.delete_user(admin, "u1", hard=False, ip="1.1.1.1")

    def test_cannot_delete_last_active_admin(self):
        admin = user_doc(_id="admin-self")
        target = user_doc(_id="last-admin", role="admin", isActive=True)
        with mock.patch.object(repository, "find_user_by_id", return_value=target), mock.patch.object(repository, "count_admins", return_value=1):
            with self.assertRaises(ConflictError):
                service.delete_user(admin, "last-admin", hard=False, ip="1.1.1.1")

    def test_soft_delete_writes_audit_log(self):
        admin = user_doc(_id="admin-self")
        target = user_doc(_id="someone-else", role="user")
        with mock.patch.object(repository, "find_user_by_id", return_value=target), \
             mock.patch.object(repository, "soft_delete_user") as soft_delete, \
             mock.patch.object(repository, "write_audit_log") as write_audit_log:
            result = service.delete_user(admin, "someone-else", hard=False, ip="1.1.1.1")
        self.assertEqual(result, {"success": True})
        soft_delete.assert_called_once()
        write_audit_log.assert_called_once()
        self.assertEqual(write_audit_log.call_args[0][0]["action"], "user.delete_soft")


# ---- questions: audit logging on mutation ----------------------------------


class PatchQuestionTests(unittest.TestCase):
    def test_not_found(self):
        with mock.patch.object(repository, "find_question_by_id", return_value=None):
            with self.assertRaises(NotFoundError):
                service.patch_question(user_doc(), "qid", PatchQuestionBody(flagged=True), ip="1.1.1.1")

    def test_mutation_writes_audit_log(self):
        question = {"_id": "qid", "sessionId": "sid", "order": 1, "questionText": "Q?"}
        with mock.patch.object(repository, "find_question_by_id", return_value=question), \
             mock.patch.object(repository, "update_question", return_value={**question, "flagged": True}) as update_question, \
             mock.patch.object(repository, "write_audit_log") as write_audit_log:
            service.patch_question(user_doc(), "qid", PatchQuestionBody(flagged=True), ip="1.1.1.1")
        update_question.assert_called_once_with("qid", {"flagged": True})
        write_audit_log.assert_called_once()

    def test_no_changes_is_bad_request(self):
        question = {"_id": "qid", "sessionId": "sid", "order": 1, "questionText": "Q?"}
        with mock.patch.object(repository, "find_question_by_id", return_value=question):
            with self.assertRaises(BadRequestError):
                service.patch_question(user_doc(), "qid", PatchQuestionBody(), ip="1.1.1.1")


# ---- scoring config / system: read-only, never duplicate numbers -----------


class ScoringConfigTests(unittest.TestCase):
    def test_reads_from_shared_scoring_constants(self):
        from app.shared import scoring_constants as K

        config = service.get_scoring_config()
        self.assertEqual(config["contentWeights"], dict(K.CONTENT_WEIGHTS))
        self.assertEqual(config["overallWeights"], dict(K.OVERALL_WEIGHTS))
        self.assertEqual(config["paceRange"], {"low": K.PACE_WPM_LOW, "high": K.PACE_WPM_HIGH})


class SystemStatusTests(unittest.TestCase):
    def test_never_exposes_keys(self):
        with mock.patch.object(service, "get_db") as get_db:
            get_db.return_value.command.return_value = {"ok": 1}
            status = service.get_system_status()
        dumped = str(status)
        self.assertNotIn("GROQ_API_KEY", dumped)
        self.assertEqual(status["database"]["status"], "ok")
        self.assertIn("configured", status["llm"])


if __name__ == "__main__":
    unittest.main()
