import unittest
from router import choose


def budget(minutes, **overrides):
    return dict(remaining_minutes=minutes, verified=True, paid_overage_disabled=True, **overrides)


class RouterTest(unittest.TestCase):
    def test_primary(self):
        self.assertEqual(choose({"codemagic": budget(100), "circleci": budget(150)}, 90), "codemagic")

    def test_fallback(self):
        self.assertEqual(choose({"codemagic": budget(20), "circleci": budget(150)}, 90), "circleci")

    def test_unknown_or_paid(self):
        self.assertEqual(choose({}, 90), "none")
        self.assertEqual(choose({"codemagic": {"remaining_minutes": 250, "verified": True}}, 90), "none")

    def test_invalid_reservation(self):
        with self.assertRaises(ValueError):
            choose({}, 0)

    def test_boolean_not_a_balance(self):
        self.assertEqual(choose({"codemagic": budget(True)}, 1), "none")


if __name__ == "__main__":
    unittest.main()
