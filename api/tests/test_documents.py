import unittest

from app.models.documents import _with_ledger_balance_fallbacks


class MetadataBalanceFallbackTests(unittest.TestCase):
    def setUp(self):
        self.transactions = [
            {
                "transaction_date": "2026-07-09",
                "running_balance": "1,200.00",
            },
            {
                "transaction_date": "2026-07-07",
                "running_balance": "1,100.00",
            },
        ]

    def test_missing_balances_come_from_earliest_and_latest_ledger_dates(self):
        metadata = _with_ledger_balance_fallbacks({}, self.transactions)

        self.assertEqual("1,100.00", metadata["opening_balance"])
        self.assertEqual("1,200.00", metadata["closing_balance"])

    def test_directly_provided_balances_are_preserved(self):
        metadata = _with_ledger_balance_fallbacks(
            {"opening_balance": "999.00", "closing_balance": "1,300.00"},
            self.transactions,
        )

        self.assertEqual("999.00", metadata["opening_balance"])
        self.assertEqual("1,300.00", metadata["closing_balance"])

    def test_each_missing_balance_is_filled_independently(self):
        metadata = _with_ledger_balance_fallbacks(
            {"opening_balance": "999.00", "closing_balance": None},
            self.transactions,
        )

        self.assertEqual("999.00", metadata["opening_balance"])
        self.assertEqual("1,200.00", metadata["closing_balance"])


if __name__ == "__main__":
    unittest.main()
