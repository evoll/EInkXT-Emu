import unittest
import request_plan as m

SHA = "a" * 40
CONFIG = {"codemagic_app_id": "test-app", "circleci_project_slug": "gh/evoll/EInkXT-Emu"}


def budget(minutes):
    return {"remaining_minutes": minutes, "verified": True, "paid_overage_disabled": True}


class RequestPlanTests(unittest.TestCase):
    def test_primary_release_only(self):
        plan = m.plan({"codemagic": budget(120), "circleci": budget(150)}, 120, "0.9.9", SHA, CONFIG)
        self.assertEqual(plan["provider"], "codemagic")
        self.assertEqual(plan["url"], "https://codemagic.io/api/v3/apps/test-app/builds")
        self.assertEqual(plan["body"]["tag"], "0.9.9")
        self.assertEqual(plan["body"]["workflow_id"], "eink-macos")
        self.assertNotIn("workflowId", plan["body"])
        self.assertEqual(plan["body"]["environment"]["variables"]["EXPECTED_SHA"], SHA)
        self.assertNotIn("branch", plan["body"])

    def test_fallback_release_tag(self):
        plan = m.plan({"codemagic": budget(20), "circleci": budget(150)}, 120, "0.9.9", SHA, CONFIG)
        body = plan["body"]
        self.assertEqual(plan["provider"], "circleci")
        self.assertEqual(plan["url"], "https://circleci.com/api/v2/project/gh/evoll/EInkXT-Emu/pipeline")
        self.assertEqual(body["tag"], "0.9.9")
        self.assertNotIn("branch", body)
        self.assertEqual(body["parameters"]["expected_sha"], SHA)
        self.assertTrue(body["parameters"]["external_macos"])

    def test_oauth_release_tag(self):
        plan = m.plan({"circleci": budget(150)}, 120, "0.9.9", SHA, CONFIG)
        self.assertEqual(plan["body"]["tag"], "0.9.9")
        self.assertNotIn("branch", plan["body"])
        self.assertEqual(plan["body"]["parameters"]["build_ref"], "0.9.9")

    def test_circleci_only_verified_project(self):
        for config in ({}, {"circleci_project_slug": "gh/other/repo"}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                m.plan({"circleci": budget(150)}, 120, "0.9.9", SHA, config)

    def test_insufficient_reservation(self):
        with self.assertRaises(ValueError):
            m.plan({"codemagic": budget(250)}, 119, "0.9.9", SHA, CONFIG)

    def test_no_capacity(self):
        self.assertEqual(m.plan({}, 120, "0.9.9", SHA, CONFIG)["provider"], "none")

    def test_no_regular_branch_or_bad_id(self):
        for ref in ("main", "ci/runner-modernization"):
            with self.assertRaises(ValueError):
                m.plan({"codemagic": budget(120)}, 120, ref, SHA, CONFIG)
        with self.assertRaises(ValueError):
            m.plan({"codemagic": budget(120)}, 120, "0.9.9", SHA, {"codemagic_app_id": "../bad"})


if __name__ == "__main__":
    unittest.main()
