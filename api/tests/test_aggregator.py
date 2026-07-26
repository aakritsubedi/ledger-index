import unittest

from app.core.aggregator import build_batch_result, summarize_transactions
from app.core.indexer import group_by_week, normalize_transaction_date


class DateNormalizationTests(unittest.TestCase):
    def test_himb_month_first_date_is_normalized(self):
        normalized = normalize_transaction_date(
            "07/06/2026",
            bank_name="Himalayan Bank Limited",
            statement_from="2026-07-01",
            statement_to="2026-07-25",
        )
        self.assertEqual("2026-07-06", normalized)
        self.assertEqual(
            ["2026-W28"],
            list(group_by_week([{"transaction_date": normalized}])),
        )


class BalanceFallbackTests(unittest.TestCase):
    @staticmethod
    def _document(opening_balance=None, closing_balance=None):
        return {
            "id": "doc-1",
            "status": "completed",
            "metadata": {
                "bank_name": "Himalayan Bank Limited",
                "account_number": "123456789",
                "opening_balance": opening_balance,
                "closing_balance": closing_balance,
            },
            "transactions": [
                {
                    "transaction_date": "09/06/2026",
                    "description": "Later transaction",
                    "amount_out": "0",
                    "amount_in": "100",
                    "running_balance": "1200.00",
                },
                {
                    "transaction_date": "07/06/2026",
                    "description": "Earlier transaction",
                    "amount_out": "50",
                    "amount_in": "0",
                    "running_balance": "1100.00",
                },
            ],
        }

    def test_missing_balances_use_earliest_and_latest_dated_rows(self):
        result = build_batch_result("batch-1", [self._document()], "completed")
        account = result["accounts"][0]

        self.assertEqual("2026-06-07", account["statement_period"]["from"])
        self.assertEqual("2026-06-09", account["statement_period"]["to"])
        self.assertEqual("1100.00", account["opening_balance"])
        self.assertEqual("1200.00", account["closing_balance"])

    def test_explicit_balances_are_not_replaced(self):
        result = build_batch_result(
            "batch-1",
            [self._document(opening_balance="999.00", closing_balance="1300.00")],
            "completed",
        )
        account = result["accounts"][0]

        self.assertEqual("999.00", account["opening_balance"])
        self.assertEqual("1300.00", account["closing_balance"])

    def test_negative_debit_is_summed_as_outflow_magnitude(self):
        summary = summarize_transactions(
            [{"amount_out": "-51,008.00", "amount_in": ""}]
        )

        self.assertEqual("51008.00", summary["total_outflow"])


if __name__ == "__main__":
    unittest.main()
