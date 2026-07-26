import asyncio
import json
import uuid

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.core.query import (
    build_tree_structure,
    build_answer_context,
    compute_facts,
    extract_query_intent,
    fallback_answer,
    generate_query_answer,
    match_accounts_from_intent,
    retrieve_knowledge,
    scope_from_intent,
)
from app.models.documents import (
    get_batch_result,
    get_conversation_messages,
    save_conversation_message,
)


router = APIRouter()


@router.get("/batches/{batch_id}/messages")
def batch_messages(batch_id: str):
    batch, _ = get_batch_result(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    return {"status": "OK", "data": {"messages": get_conversation_messages(batch_id)}}


async def _event(websocket: WebSocket, event_type: str, request_id: str, **payload) -> None:
    await websocket.send_json({"type": event_type, "request_id": request_id, **payload})


async def _receive_query_message(websocket: WebSocket):
    """Accept either a JSON request object or a plain-text question."""
    frame = await websocket.receive()
    if frame["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(frame.get("code", 1000), frame.get("reason"))

    text = frame.get("text")
    if text is None and frame.get("bytes") is not None:
        try:
            text = frame["bytes"].decode("utf-8")
        except UnicodeDecodeError:
            return None
    if text is None:
        return None

    try:
        message = json.loads(text)
    except json.JSONDecodeError:
        return {"query": text}
    if isinstance(message, str):
        return {"query": message}
    return message


@router.websocket("/batches/{batch_id}/query")
async def query_batch(websocket: WebSocket, batch_id: str):
    await websocket.accept()
    batch, result = get_batch_result(batch_id)
    if batch is None:
        await _event(websocket, "error", "connection", code="batch_not_found", message="Batch not found")
        await websocket.close(code=4404)
        return
    if result is None:
        await _event(websocket, "error", "connection", code="batch_not_ready", message="Batch result is not ready")
        await websocket.close(code=4409)
        return

    try:
        while True:
            message = await _receive_query_message(websocket)
            if not isinstance(message, dict):
                await _event(websocket, "error", "unknown", code="invalid_message", message="Message must be a JSON object")
                continue
            request_id = str(message.get("request_id") or uuid.uuid4())
            question = str(message.get("query") or "").strip()
            if not question:
                await _event(websocket, "error", request_id, code="invalid_query", message="query is required")
                continue

            save_conversation_message(batch_id, request_id, "user", question)
            await _event(websocket, "query.accepted", request_id, query=question)
            try:
                await _event(websocket, "step.started", request_id, stage="intent_identification", message="Understanding retrieval intent")
                try:
                    tree_structure = build_tree_structure(result.get("accounts", []))
                    intent = await asyncio.to_thread(
                        extract_query_intent,
                        question,
                        tree_structure,
                    )
                except Exception:
                    await _event(
                        websocket,
                        "step.failed",
                        request_id,
                        stage="intent_identification",
                        message="Unable to identify query intent with the language model",
                    )
                    await _event(
                        websocket,
                        "error",
                        request_id,
                        code="intent_identification_failed",
                        message="Unable to understand the query right now; please try again",
                    )
                    continue
                await _event(
                    websocket,
                    "step.completed",
                    request_id,
                    stage="intent_identification",
                    message="Retrieval intent identified",
                    data={"source": "llm", "intent": intent.model_dump()},
                )

                await _event(websocket, "step.started", request_id, stage="date_identification", message="Identifying date and week scope")
                scope = scope_from_intent(intent)
                await _event(websocket, "step.completed", request_id, stage="date_identification", message="Date scope identified", data=scope)

                await _event(websocket, "step.started", request_id, stage="metadata_lookup", message="Pulling matching account metadata")
                accounts = match_accounts_from_intent(intent, result.get("accounts", []))
                account_metadata = [
                    {
                        key: account.get(key)
                        for key in ("account_id", "name", "account_number", "bank_name", "currency", "statement_period", "covered_weeks")
                    }
                    for account in accounts
                ]
                await _event(websocket, "step.completed", request_id, stage="metadata_lookup", message=f"Matched {len(accounts)} account(s)", data={"accounts": account_metadata})

                await _event(websocket, "step.started", request_id, stage="knowledge_retrieval", message="Extracting transactions from the batch knowledge base")
                knowledge = retrieve_knowledge(question, accounts, scope, intent)
                source_weeks = sorted({row["week"] for row in knowledge["transactions"]})
                await _event(
                    websocket,
                    "step.completed",
                    request_id,
                    stage="knowledge_retrieval",
                    message=f"Retrieved {len(knowledge['transactions'])} relevant transaction(s)",
                    data={
                        "retrieval_mode": knowledge["retrieval_mode"],
                        "candidate_transaction_count": knowledge["candidate_transaction_count"],
                        "filtered_transaction_count": knowledge["filtered_transaction_count"],
                        "retrieved_transaction_count": len(knowledge["transactions"]),
                        "direction": knowledge["direction"],
                        "amount_filter": knowledge["amount_filter"],
                        "operation": knowledge["operation"],
                        "weeks": source_weeks,
                        "query_terms": knowledge["query_terms"],
                    },
                )

                await _event(websocket, "step.started", request_id, stage="computation", message="Computing deterministic totals")
                facts = compute_facts(knowledge["transactions"], accounts)
                await _event(websocket, "step.completed", request_id, stage="computation", message="Totals computed", data=facts)

                context = build_answer_context(question, scope, accounts, knowledge, facts, intent)
                await _event(websocket, "step.started", request_id, stage="answer_generation", message="Generating answer from retrieved evidence")
                try:
                    answer = await asyncio.to_thread(generate_query_answer, context)
                    await _event(websocket, "step.completed", request_id, stage="answer_generation", message="Answer generated")
                except Exception:
                    answer = fallback_answer(facts)
                    await _event(
                        websocket,
                        "step.failed",
                        request_id,
                        stage="answer_generation",
                        message="Language model unavailable; using deterministic computed answer",
                    )
                answer_metadata = {
                    "computed": facts,
                    "sources": {
                        "account_ids": [account["account_id"] for account in accounts],
                        "weeks": source_weeks,
                        "transaction_count": len(knowledge["transactions"]),
                    },
                }
                save_conversation_message(
                    batch_id,
                    request_id,
                    "assistant",
                    answer,
                    answer_metadata,
                )
                await _event(
                    websocket,
                    "answer",
                    request_id,
                    answer=answer,
                    **answer_metadata,
                )
            except Exception:
                await _event(websocket, "error", request_id, code="query_failed", message="Unable to process query")
    except WebSocketDisconnect:
        return
