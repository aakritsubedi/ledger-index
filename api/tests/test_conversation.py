import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db import run_migrations
from app.models.documents import (
    get_conversation_messages,
    insert_batch,
    save_conversation_message,
)


class ConversationPersistenceTests(unittest.TestCase):
    def test_saves_and_loads_batch_messages_in_order(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = str(Path(temp_dir) / "conversation.db")
            with patch("app.db.DB_PATH", database):
                run_migrations()
                insert_batch("batch-1", 1)
                save_conversation_message("batch-1", "request-1", "user", "Show inflow")
                save_conversation_message(
                    "batch-1",
                    "request-1",
                    "assistant",
                    "Total inflow is 100.",
                    {"computed": {"total_inflow": "100.00"}},
                )

                messages = get_conversation_messages("batch-1")

        self.assertEqual(["user", "assistant"], [message["role"] for message in messages])
        self.assertEqual("Show inflow", messages[0]["content"])
        self.assertEqual("100.00", messages[1]["metadata"]["computed"]["total_inflow"])

    def test_repeated_request_role_updates_instead_of_duplicating(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = str(Path(temp_dir) / "conversation.db")
            with patch("app.db.DB_PATH", database):
                run_migrations()
                insert_batch("batch-1", 1)
                save_conversation_message("batch-1", "request-1", "assistant", "Draft")
                save_conversation_message("batch-1", "request-1", "assistant", "Final")
                messages = get_conversation_messages("batch-1")

        self.assertEqual(1, len(messages))
        self.assertEqual("Final", messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
