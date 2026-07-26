# PDF Chat API Reference

This project exposes its HTTP and WebSocket API under the `/api/v1` prefix.

## Base Notes

- Base URL: `http://<host>:<port>/api/v1`
- WebSocket URL: `ws://<host>:<port>/api/v1`
- JSON is returned for all HTTP endpoints.
- No auth layer is implemented in the current codebase.
- Uploads are stored locally in `local_uploads/<batch_id>/`.
- Batch processing output is stored in `outputs/<batch_id>/`.

## 1. Health Check

`GET /health`

Returns a simple server health payload.

### Response

`200 OK`

```json
{
  "status": "OK",
  "message": "Server is healthy",
  "data": {
    "status": "HEALTHY",
    "message": "Server is healthy"
  }
}
```

Source: [`app/api/health.py`](../app/api/health.py)

## 2. Upload PDFs

`POST /upload-docs`

Accepts multipart form data with a `files` field containing one or more uploaded files.

### Request

- Content type: `multipart/form-data`
- Field name: `files`
- Value: one or more `UploadFile` entries

Only files with a `.pdf` extension are processed. Non-PDF files are skipped. If no valid PDF remains after filtering, the endpoint returns an error.

### Response

`200 OK`

```json
{
  "status": "OK",
  "message": "Successfully saved and queue for processing",
  "data": {
    "total_no_of_files": 2,
    "only_pdf_files": 2,
    "batch_id": "b2c6f2f6-3b1a-4d6f-9ed8-6b0b2a1f8d2e",
    "saved_file_info": [
      {
        "id": "b5a08b1c-bb8a-4ef1-9c8e-1b41a11a3a4a",
        "filename": "statement-july.pdf",
        "filepath": "local_uploads/b2c6f2f6-3b1a-4d6f-9ed8-6b0b2a1f8d2e/9c4f..._statement-july.pdf",
        "batch_id": "b2c6f2f6-3b1a-4d6f-9ed8-6b0b2a1f8d2e"
      }
    ]
  }
}
```

### Error responses

`400 Bad Request`

- `No files provided`
- `No valid PDF file found`

### Frontend usage

- Use the returned `batch_id` to poll batch status or open the query websocket.
- `saved_file_info` is the list of accepted PDFs only.
- `filepath` is a server-local path string, not a public download URL.

Source: [`app/api/document.py`](../app/api/document.py)

## 3. Batch Status

`GET /batches/{batch_id}`

Returns processing status for the uploaded batch.

### Response

`200 OK`

```json
{
  "status": "OK",
  "data": {
    "batch_id": "b2c6f2f6-3b1a-4d6f-9ed8-6b0b2a1f8d2e",
    "status": "processing",
    "total_documents": 2,
    "document_counts": {
      "pending": 0,
      "processing": 1,
      "completed": 1,
      "failed": 0
    },
    "failures": [
      {
        "document_id": "doc-id",
        "filename": "bad.pdf",
        "error": "..."
      }
    ],
    "created_at": "2026-07-25 12:34:56",
    "updated_at": "2026-07-25 12:35:10"
  }
}
```

### Response fields

- `status` is the batch lifecycle status. The code currently writes `processing`, `completed`, `partially_completed`, or `failed`.
- `document_counts` is a computed summary from the document rows.
- `failures` includes one entry per failed document.

### Error responses

`404 Not Found`

- `Batch not found`

Source: [`app/api/document.py`](../app/api/document.py), [`app/models/documents.py`](../app/models/documents.py)

## 4. Batch Result

`GET /batches/{batch_id}/result`

Returns the fully aggregated batch result after background processing finishes.

### Response

`200 OK`

```json
{
  "status": "OK",
  "data": {
    "batch_id": "b2c6f2f6-3b1a-4d6f-9ed8-6b0b2a1f8d2e",
    "status": "completed",
    "total_accounts": 1,
    "covered_weeks": ["2026-W27", "2026-W28"],
    "summary_by_currency": {
      "USD": {
        "total_inflow": "1000.00",
        "total_outflow": "45.20",
        "transaction_count": 2
      }
    },
    "warnings": [],
    "accounts": [
      {
        "account_id": "acct_1234567890abcdef",
        "name": "Aakrit",
        "account_number": "••••4321",
        "bank_name": "Chase",
        "currency": "USD",
        "statement_period": {
          "from": "2026-07-01",
          "to": "2026-07-31"
        },
        "opening_balance": "954.80",
        "closing_balance": "1954.80",
        "total_inflow": "1000.00",
        "total_outflow": "45.20",
        "transaction_count": 2,
        "covered_weeks": ["2026-W27", "2026-W28"],
        "source_documents": ["doc-id-1", "doc-id-2"],
        "warnings": [],
        "weekly_index": {
          "2026-W27": {
            "total_inflow": "0.00",
            "total_outflow": "45.20",
            "transaction_count": 1,
            "transactions": [
              {
                "transaction_date": "2026-07-03",
                "description": "Grocery Store",
                "amount_out": "45.20",
                "amount_in": "-",
                "running_balance": "954.80"
              }
            ]
          }
        }
      }
    ],
    "weekly_index": {
      "2026-W27": {
        "accounts": [
          {
            "account_id": "acct_1234567890abcdef",
            "total_inflow": "0.00",
            "total_outflow": "45.20",
            "transaction_count": 1,
            "transactions": [
              {
                "transaction_date": "2026-07-03",
                "description": "Grocery Store",
                "amount_out": "45.20",
                "amount_in": "-",
                "running_balance": "954.80"
              }
            ]
          }
        ],
        "summary_by_currency": {
          "USD": {
            "total_inflow": "0.00",
            "total_outflow": "45.20",
            "transaction_count": 1
          }
        }
      }
    }
  }
}
```

### Error responses

`404 Not Found`

- `Batch not found`

`409 Conflict`

- `Batch result is not ready`

### Important response shape notes

- `accounts[*].account_number` is masked before it reaches the response.
- `weekly_index` is keyed by ISO week strings such as `2026-W27`.
- `transactions` are the normalized transaction rows generated during PDF processing.
- The exact transaction columns depend on the PDF statement mapping, but the core pipeline uses fields such as `transaction_date`, `description`, `amount_in`, `amount_out`, and `running_balance`.

Source: [`app/api/document.py`](../app/api/document.py), [`app/models/documents.py`](../app/models/documents.py), [`app/core/aggregator.py`](../app/core/aggregator.py), [`app/core/tasks/process_pdf.py`](../app/core/tasks/process_pdf.py)

## 5. Query Batch WebSocket

`WS /batches/{batch_id}/query`

Use this after the batch has been fully processed and has a saved batch result.

### Connection behavior

- If the batch does not exist, the server sends an error event and closes the socket with code `4404`.
- If the batch exists but the result is not ready, the server sends an error event and closes the socket with code `4409`.

### Client message format

The server accepts either:

```json
{"request_id":"optional-client-id","query":"How much did I spend on groceries in July 2026?"}
```

or plain text:

```text
How much did I spend on groceries in July 2026?
```

If `request_id` is omitted, the server generates one.

### Event format

Every server event has at least:

```json
{
  "type": "event-name",
  "request_id": "..."
}
```

### Event sequence

For a successful query, the usual event flow is:

1. `query.accepted`
2. `step.started` for `date_identification`
3. `step.completed` for `date_identification`
4. `step.started` for `metadata_lookup`
5. `step.completed` for `metadata_lookup`
6. `step.started` for `knowledge_retrieval`
7. `step.completed` for `knowledge_retrieval`
8. `step.started` for `computation`
9. `step.completed` for `computation`
10. `step.started` for `answer_generation`
11. `step.completed` or `step.failed` for `answer_generation`
12. `answer`

### Event payloads

#### `query.accepted`

```json
{
  "type": "query.accepted",
  "request_id": "request-1",
  "query": "Grocery in July 2026"
}
```

#### `step.started`

```json
{
  "type": "step.started",
  "request_id": "request-1",
  "stage": "metadata_lookup",
  "message": "Pulling matching account metadata"
}
```

#### `step.completed`

The `data` field varies by stage:

- `date_identification`

```json
{
  "dates": ["2026-07-03"],
  "weeks": ["2026-W27"],
  "date_range": { "from": "2026-07-01", "to": "2026-07-31" }
}
```

- `metadata_lookup`

```json
{
  "accounts": [
    {
      "account_id": "acct_1234567890abcdef",
      "name": "Aakrit",
      "account_number": "••••4321",
      "bank_name": "Chase",
      "currency": "USD",
      "statement_period": {
        "from": "2026-07-01",
        "to": "2026-07-31"
      },
      "covered_weeks": ["2026-W27", "2026-W28"]
    }
  ]
}
```

- `knowledge_retrieval`

```json
{
  "retrieval_mode": "description_match",
  "candidate_transaction_count": 4,
  "retrieved_transaction_count": 1,
  "weeks": ["2026-W27"],
  "query_terms": ["grocery", "july"]
}
```

- `computation`

```json
{
  "summary_by_currency": {
    "USD": {
      "total_inflow": "1000.00",
      "total_outflow": "45.20",
      "transaction_count": 2
    }
  },
  "transaction_count": 2
}
```

#### `step.failed`

Emitted only if answer generation falls back to deterministic totals.

```json
{
  "type": "step.failed",
  "request_id": "request-1",
  "stage": "answer_generation",
  "message": "Language model unavailable; using deterministic computed answer"
}
```

#### `answer`

```json
{
  "type": "answer",
  "request_id": "request-1",
  "answer": "You spent USD 45.20.",
  "computed": {
    "summary_by_currency": {
      "USD": {
        "total_inflow": "1000.00",
        "total_outflow": "45.20",
        "transaction_count": 2
      }
    },
    "transaction_count": 2
  },
  "sources": {
    "account_ids": ["acct_1234567890abcdef"],
    "weeks": ["2026-W27"],
    "transaction_count": 1
  }
}
```

### Error events

#### Invalid message

```json
{
  "type": "error",
  "request_id": "unknown",
  "code": "invalid_message",
  "message": "Message must be a JSON object"
}
```

#### Empty query

```json
{
  "type": "error",
  "request_id": "request-1",
  "code": "invalid_query",
  "message": "query is required"
}
```

#### Query processing failure

```json
{
  "type": "error",
  "request_id": "request-1",
  "code": "query_failed",
  "message": "Unable to process query"
}
```

### Frontend usage

- Keep the socket open if you want to send multiple queries over the same connection.
- Use `request_id` to correlate progress events and final answers.
- Render `step.started` and `step.completed` as a progress timeline.
- Fall back to the `answer` event as the terminal result.

Source: [`app/api/query.py`](../app/api/query.py), [`app/core/query.py`](../app/core/query.py), [`tests/test_query.py`](../tests/test_query.py)

## 6. Batch Lifecycle Summary

The background processor updates batch state as follows:

- Upload creates a batch in `processing`.
- Each document starts as `PENDING`.
- Documents transition to `processing`, then `completed` or `failed`.
- The batch becomes:
  - `completed` when all documents succeed
  - `partially_completed` when some succeed and some fail
  - `failed` when none succeed

Source: [`app/core/tasks/process_pdf.py`](../app/core/tasks/process_pdf.py), [`app/models/documents.py`](../app/models/documents.py)

