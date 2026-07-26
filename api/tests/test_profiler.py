import unittest
from unittest.mock import patch

from app.core.profiler import BankProfile, generate_bank_profile


class BankProfileTests(unittest.TestCase):
    @patch("app.core.profiler.generate_chat_completion")
    def test_filename_replaces_generic_statement_title(self, completion):
        completion.return_value = BankProfile(
            bank_name="Electronic Account Statement",
            table_headers=[],
            column_mappings=[],
            headers_and_footers=[],
        )

        profile = generate_bank_profile("statement markdown", "statement_nimb.pdf")

        self.assertEqual("Nepal Investment Mega Bank", profile.bank_name)
        self.assertIn("statement_nimb.pdf", completion.call_args.kwargs["messages"][1]["content"])

    @patch("app.core.profiler.generate_chat_completion")
    def test_filename_does_not_override_real_bank_name(self, completion):
        completion.return_value = BankProfile(
            bank_name="A Different Bank",
            table_headers=[],
            column_mappings=[],
            headers_and_footers=[],
        )

        profile = generate_bank_profile("statement markdown", "statement_nimb.pdf")

        self.assertEqual("A Different Bank", profile.bank_name)


if __name__ == "__main__":
    unittest.main()
