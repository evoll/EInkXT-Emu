import unittest
import request_plan as m

SHA = "a" * 40
CONFIG = {"codemagic_app_id": "test-app", "circleci_pipeline_id": "test-pipeline",
          "circleci_project_id": "test-project"}


def budget(minutes):
    return {"remaining_minutes": minutes, "verified": True, "paid_overage_disabled": True}


class RequestPlanTests(unittest.TestCase):
    def test_primary_release_only(self):
        plan = m.plan({"codemagic": budget(120), "circleci": budget(150)}, 120, "0.9.9", SHA, CONFIG)
        self.assertEqual(plan["provider"], "codemagic")
        self.assertEqual(plan["body"]["tag"], "0.9.9")
        self.assertEqual(plan["body"]["environment"]["variables"]["EXPECTED_SHA"], SHA)
        self.assertNotIn("branch", plan["body"])

    def test_fallback_test_branch(self):
        plan = m.plan({"codemagic": budget(20), "circleci": budget(150)}, 120, "ci/runner-modernization", SHA, CONFIG)
        body = plan["body"]["data"]["attributes"]
        self.assertEqual(plan["provider"], "circleci")
        self.assertEqual(body["checkout"], {"branch": "ci/runner-modernization"})
        self.assertEqual(body["parameters"]["expected_sha"], SHA)
        self.assertTrue(body["parameters"]["external_macos"])

    def test_insufficient_reservation(self):
        with self.assertRaises(ValueError):
            m.plan({"codemagic": budget(250)}, 119, "0.9.9", SHA, CONFIG)

    def test_no_capacity(self):
        self.assertEqual(m.plan({}, 120, "0.9.9", SHA, CONFIG)["provider"], "none")

    def test_no_regular_branch_or_bad_id(self):
        with self.assertRaises(ValueError):
            m.plan({"codemagic": budget(120)}, 120, "main", SHA, CONFIG)
        with self.assertRaises(ValueError):
            m.plan({"codemagic": budget(120)}, 120, "0.9.9", SHA, {"codemagic_app_id": "../bad"})


if __name__ == "__main__":
    unittest.main()
