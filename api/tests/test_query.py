import unittest
from datetime import date
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import query as query_api
from app.core.query import (
    QueryIntent,
    build_tree_structure,
    compute_facts,
    extract_query_intent,
    generate_query_answer,
    identify_scope,
    match_accounts,
    retrieve_knowledge,
    scope_from_intent,
)


ACCOUNT = {
    "account_id": "acct_one",
    "name": "Aakrit",
    "account_number": "••••4321",
    "bank_name": "Chase",
    "currency": "USD",
    "statement_period": {"from": "2026-07-01", "to": "2026-07-31"},
    "covered_weeks": ["2026-W27", "2026-W28"],
    "weekly_index": {
        "2026-W27": {
            "transactions": [
                {
                    "transaction_date": "2026-07-03",
                    "description": "Grocery Store",
                    "amount_out": "45.20",
                    "amount_in": "-",
                    "running_balance": "954.80",
                }
            ]
        },
        "2026-W28": {
            "transactions": [
                {
                    "transaction_date": "2026-07-08",
                    "description": "Salary",
                    "amount_out": "-",
                    "amount_in": "1000.00",
                    "running_balance": "1954.80",
                }
            ]
        },
    },
}


class QueryPipelineTests(unittest.TestCase):
    @patch("app.core.query.generate_chat_completion")
    def test_extracts_structured_intent_with_small_model_call(self, completion):
        completion.return_value = QueryIntent(
            operation="max",
            direction="outflow",
            description_terms=[],
            limit=1,
        )

        tree_structure = build_tree_structure([ACCOUNT])
        intent = extract_query_intent("What was my highest spending?", tree_structure)

        self.assertEqual("max", intent.operation)
        self.assertEqual([], intent.description_terms)
        self.assertIs(QueryIntent, completion.call_args.kwargs["response_format"])
        self.assertEqual(2, completion.call_args.kwargs["max_retries"])
        system_prompt = completion.call_args.kwargs["messages"][0]["content"]
        self.assertIn('"node_id": "acct_one"', system_prompt)
        self.assertIn('"node_id": "acct_one:2026-W27"', system_prompt)

    def test_builds_pageindex_tree_from_account_weeks(self):
        tree = build_tree_structure([ACCOUNT])

        self.assertEqual("acct_one", tree[0]["node_id"])
        self.assertEqual(
            ["acct_one:2026-W27", "acct_one:2026-W28"],
            [node["node_id"] for node in tree[0]["nodes"]],
        )
        self.assertIn("2026-07-03 through 2026-07-03", tree[0]["nodes"][0]["summary"])

    def test_identifies_date_week_and_named_month(self):
        self.assertEqual(["2026-W27"], identify_scope("Show 2026-W27")["weeks"])
        self.assertEqual(
            {"from": "2026-07-01", "to": "2026-07-31"},
            identify_scope("What happened in July 2026?")["date_range"],
        )

    def test_retrieves_description_match_and_computes_currency_totals(self):
        scope = identify_scope("How much on Grocery in July 2026?")
        knowledge = retrieve_knowledge("How much on Grocery in July 2026?", [ACCOUNT], scope)
        facts = compute_facts(knowledge["transactions"], [ACCOUNT])
        self.assertEqual("description_match", knowledge["retrieval_mode"])
        self.assertEqual(1, facts["transaction_count"])
        self.assertEqual("45.20", facts["summary_by_currency"]["USD"]["total_outflow"])

    def test_matches_bank_alias_without_exact_name(self):
        himb = {**ACCOUNT, "account_id": "acct_himb", "bank_name": "Himalayan Bank Limited"}
        nabil = {**ACCOUNT, "account_id": "acct_nabil", "bank_name": "Nabil Bank Limited"}

        self.assertEqual([himb], match_accounts("spending from HIMB", [himb, nabil]))
        self.assertEqual([nabil], match_accounts("show my Nabil transactions", [himb, nabil]))

    def test_matches_plural_and_pdf_split_description(self):
        account = {
            **ACCOUNT,
            "weekly_index": {
                "2026-W28": {
                    "transactions": [
                        {
                            "transaction_date": "2026-07-07",
                            "description": "MPAY FPQR,SU<br>MIT KUMAR,Groceries",
                            "amount_out": "80.00",
                            "amount_in": "-",
                        }
                    ]
                }
            },
        }
        scope = identify_scope("How much did I pay Sumit for grocery in July 2026?")
        knowledge = retrieve_knowledge(
            "How much did I pay Sumit for grocery in July 2026?", [account], scope
        )

        self.assertEqual("description_match", knowledge["retrieval_mode"])
        self.assertEqual(1, len(knowledge["transactions"]))

    def test_multi_term_query_drops_partial_description_matches(self):
        account = {
            **ACCOUNT,
            "weekly_index": {
                "2026-W28": {
                    "transactions": [
                        {
                            "transaction_date": "2026-07-07",
                            "description": "SUMIT KUMAR Groceries",
                            "amount_out": "80.00",
                            "amount_in": "-",
                        },
                        {
                            "transaction_date": "2026-07-08",
                            "description": "SUMIT KUMAR Parts",
                            "amount_out": "500.00",
                            "amount_in": "-",
                        },
                    ]
                }
            },
        }
        query = "How much did I pay Sumit for groceries in July 2026?"
        knowledge = retrieve_knowledge(query, [account], identify_scope(query))

        self.assertEqual(
            ["SUMIT KUMAR Groceries"],
            [row["description"] for row in knowledge["transactions"]],
        )

    def test_direction_filters_transactions_before_computing(self):
        scope = identify_scope("How much did I spend in July 2026?")
        knowledge = retrieve_knowledge("How much did I spend in July 2026?", [ACCOUNT], scope)

        self.assertEqual("outflow", knowledge["direction"])
        self.assertEqual(["Grocery Store"], [row["description"] for row in knowledge["transactions"]])

    def test_both_direction_intent_retrieves_income_and_expenses(self):
        query = "Show both my income and expenses in July 2026"
        intent = QueryIntent(
            operation="list",
            direction="both",
            date_from="2026-07-01",
            date_to="2026-07-31",
        )

        knowledge = retrieve_knowledge(
            query,
            [ACCOUNT],
            scope_from_intent(intent),
            intent,
        )
        facts = compute_facts(knowledge["transactions"], [ACCOUNT])

        self.assertIsNone(knowledge["direction"])
        self.assertEqual(
            ["Grocery Store", "Salary"],
            [row["description"] for row in knowledge["transactions"]],
        )
        self.assertEqual("45.20", facts["summary_by_currency"]["USD"]["total_outflow"])
        self.assertEqual("1000.00", facts["summary_by_currency"]["USD"]["total_inflow"])

    def test_unknown_merchant_does_not_fall_back_to_every_transaction(self):
        scope = identify_scope("Payments to nonexistent merchant in July 2026")
        knowledge = retrieve_knowledge(
            "Payments to nonexistent merchant in July 2026", [ACCOUNT], scope
        )

        self.assertEqual("no_description_match", knowledge["retrieval_mode"])
        self.assertEqual([], knowledge["transactions"])

    def test_filters_by_direction_and_amount(self):
        scope = identify_scope("spending over 100 in July 2026")
        knowledge = retrieve_knowledge("spending over 100 in July 2026", [ACCOUNT], scope)

        self.assertEqual({"operator": "gt", "amount": "100"}, knowledge["amount_filter"])
        self.assertEqual([], knowledge["transactions"])

    def test_unknown_named_bank_does_not_select_every_account(self):
        self.assertEqual([], match_accounts("spending at Standard Chartered Bank", [ACCOUNT]))

    def test_tabulate_is_presentation_intent_not_description_filter(self):
        for query in (
            "Tabulate all transactions in July 2026",
            "Show a table of all tabulated transactions in July 2026",
        ):
            knowledge = retrieve_knowledge(query, [ACCOUNT], identify_scope(query))

            self.assertEqual([], knowledge["query_terms"])
            self.assertEqual("date_and_account_scope", knowledge["retrieval_mode"])
            self.assertEqual(2, len(knowledge["transactions"]))

    def test_general_spending_analysis_does_not_filter_descriptions(self):
        query = "How does my spending pattern look like?"
        knowledge = retrieve_knowledge(query, [ACCOUNT], identify_scope(query))

        self.assertEqual([], knowledge["query_terms"])
        self.assertEqual("outflow", knowledge["direction"])
        self.assertEqual("date_account_and_direction_scope", knowledge["retrieval_mode"])
        self.assertEqual(
            ["Grocery Store"],
            [row["description"] for row in knowledge["transactions"]],
        )

    def test_highest_is_operation_not_description_term(self):
        account = {
            **ACCOUNT,
            "weekly_index": {
                "2026-W27": {
                    "transactions": [
                        {"transaction_date": "2026-07-03", "description": "Groceries", "amount_out": "45.20", "amount_in": "-"},
                        {"transaction_date": "2026-07-04", "description": "Rent", "amount_out": "800.00", "amount_in": "-"},
                    ]
                }
            },
        }
        query = "What was my highest spending?"
        intent = QueryIntent(operation="max", direction="outflow", limit=1)
        knowledge = retrieve_knowledge(
            query,
            [account],
            scope_from_intent(intent),
            intent,
        )

        self.assertEqual("max", intent.operation)
        self.assertEqual([], knowledge["query_terms"])
        self.assertEqual("operation_max", knowledge["retrieval_mode"])
        self.assertEqual(["Rent"], [row["description"] for row in knowledge["transactions"]])

    def test_understands_natural_and_relative_dates(self):
        self.assertEqual(
            {"from": "2026-07-07", "to": "2026-07-07"},
            identify_scope("transactions on 7 July 2026")["date_range"],
        )
        self.assertEqual(
            {"from": "2026-07-13", "to": "2026-07-19"},
            identify_scope("spending last week", today=date(2026, 7, 25))["date_range"],
        )

    @patch("app.core.query.generate_chat_completion", return_value="answer")
    def test_answer_prompt_includes_todays_date(self, completion):
        generate_query_answer("{}")
        system_prompt = completion.call_args.kwargs["messages"][0]["content"]
        self.assertIn(f"Today's date is {date.today().isoformat()}", system_prompt)
        self.assertIn("Markdown table", system_prompt)


class QueryWebSocketTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(query_api.router, prefix="/api/v1")
        self.client = TestClient(app)
        intent_patcher = patch.object(
            query_api,
            "extract_query_intent",
            side_effect=lambda query, tree_structure: QueryIntent(
                operation="list",
                direction="any",
                description_terms=["grocery"] if "grocery" in query.casefold() else [],
                date_from="2026-07-01" if "july 2026" in query.casefold() else None,
                date_to="2026-07-31" if "july 2026" in query.casefold() else None,
            ),
        )
        intent_patcher.start()
        self.addCleanup(intent_patcher.stop)

    def test_streams_steps_then_answer(self):
        result = {"accounts": [ACCOUNT]}
        with (
            patch.object(query_api, "get_batch_result", return_value=({"status": "completed"}, result)),
            patch.object(query_api, "generate_query_answer", return_value="You spent USD 45.20."),
        ):
            with self.client.websocket_connect("/api/v1/batches/batch-1/query") as socket:
                socket.send_json({"request_id": "request-1", "query": "Grocery in July 2026"})
                events = []
                while True:
                    event = socket.receive_json()
                    events.append(event)
                    if event["type"] == "answer":
                        break

        stages = [event.get("stage") for event in events if event["type"] == "step.completed"]
        self.assertEqual(
            ["intent_identification", "date_identification", "metadata_lookup", "knowledge_retrieval", "computation", "answer_generation"],
            stages,
        )
        self.assertEqual("You spent USD 45.20.", events[-1]["answer"])
        self.assertEqual("request-1", events[-1]["request_id"])

    def test_accepts_plain_text_query(self):
        result = {"accounts": [ACCOUNT]}
        with (
            patch.object(query_api, "get_batch_result", return_value=({"status": "completed"}, result)),
            patch.object(query_api, "generate_query_answer", return_value="You spent USD 45.20."),
        ):
            with self.client.websocket_connect("/api/v1/batches/batch-1/query") as socket:
                socket.send_text("Grocery in July 2026")
                first = socket.receive_json()
                while first["type"] != "answer":
                    first = socket.receive_json()
        self.assertEqual("You spent USD 45.20.", first["answer"])

    def test_rejects_empty_query_without_closing_connection(self):
        with patch.object(
            query_api,
            "get_batch_result",
            return_value=({"status": "completed"}, {"accounts": [ACCOUNT]}),
        ):
            with self.client.websocket_connect("/api/v1/batches/batch-1/query") as socket:
                socket.send_json({"query": ""})
                event = socket.receive_json()
        self.assertEqual("invalid_query", event["code"])

    def test_intent_model_failure_does_not_use_local_keyword_fallback(self):
        with (
            patch.object(
                query_api,
                "get_batch_result",
                return_value=({"status": "completed"}, {"accounts": [ACCOUNT]}),
            ),
            patch.object(
                query_api,
                "extract_query_intent",
                side_effect=RuntimeError("intent model unavailable"),
            ),
        ):
            with self.client.websocket_connect("/api/v1/batches/batch-1/query") as socket:
                socket.send_json({"query": "What was my highest spending?"})
                events = []
                while True:
                    event = socket.receive_json()
                    events.append(event)
                    if event["type"] == "error":
                        break

        self.assertEqual("intent_identification_failed", events[-1]["code"])
        self.assertTrue(
            any(
                event["type"] == "step.failed"
                and event.get("stage") == "intent_identification"
                for event in events
            )
        )

    def test_uses_computed_fallback_when_answer_model_fails(self):
        result = {"accounts": [ACCOUNT]}
        with (
            patch.object(query_api, "get_batch_result", return_value=({"status": "completed"}, result)),
            patch.object(query_api, "generate_query_answer", side_effect=RuntimeError("offline")),
        ):
            with self.client.websocket_connect("/api/v1/batches/batch-1/query") as socket:
                socket.send_json({"query": "Grocery in July 2026"})
                events = []
                while True:
                    event = socket.receive_json()
                    events.append(event)
                    if event["type"] == "answer":
                        break
        self.assertTrue(any(event["type"] == "step.failed" for event in events))
        self.assertIn("USD: 0.00 in, 45.20 out", events[-1]["answer"])


if __name__ == "__main__":
    unittest.main()
