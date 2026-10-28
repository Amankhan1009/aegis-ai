# AegisAI (Enterprise AI Operations Platform) — Complete Architecture, Workflow & Technical Guide

---

## 1. Executive Summary & Project Purpose

### What is AegisAI?
**AegisAI** is a production-grade **Enterprise AI Operations (AIOps) Platform** engineered to bridge the critical divide between brittle generative AI prototypes and resilient, enterprise-ready mission-critical systems. 

Most AI applications in the industry today are simple wrappers around external Large Language Model (LLM) APIs (like OpenAI, Anthropic, or Groq). While simple wrappers work in demos, they collapse in production when faced with:
- Upstream provider downtime or HTTP 500 errors.
- Unpredictable upstream latency and provider timeouts.
- Aggressive API rate-limiting (HTTP 429).
- LLM hallucinations producing malformed or non-compliant JSON outputs.
- Skyrocketing token costs with zero visibility or control.
- Duplicate billing and duplicate AI processing caused by network retries.
- Zero auditability or security controls for enterprise governance.

**AegisAI solves these exact production challenges.** It wraps LLM inference in an industrial-strength operational harness built with **FastAPI**, **Groq** (`openai/gpt-oss-120b`), **PostgreSQL**, **Redis**, **Prometheus**, **OpenTelemetry**, and **Streamlit**.

### The 6 Core Engineering Pillars of AegisAI
1. **Security & Governance:** JWT-based stateless authentication, strict Role-Based Access Control (RBAC), and immutable audit event logging with zero sensitive-data leakage.
2. **Reliability & Fault Tolerance:** Hand-crafted Circuit Breakers, Exponential Backoff with randomized jitter, upstream timeout enforcement, and deterministic graceful fallbacks.
3. **Observability & Telemetry:** 100% structured JSON logging (`structlog`), 12+ Prometheus operational metrics (`aiops_*`), OpenTelemetry distributed tracing across endpoints and LLM calls, and real-time operational dashboards.
4. **Cost & Rate Control:** Content-addressable semantic response caching, atomic per-user rate limiting with graceful fail-open degradation, and real-time per-million token cost estimation.
5. **Idempotency & Data Integrity:** Database-anchored execution states ensuring duplicate requests never execute duplicate LLM calls or consume extra quota.
6. **Self-Healing AI Guardrails:** Strict JSON schema validation, allowed enum checks, size limits, and an automated self-healing retry loop using feedback-driven correction prompts.

---

## 2. Real-World Problem & Business Value

### The "Day 2" Problem of Generative AI in the Enterprise
When enterprises deploy Generative AI to customers or internal teams, the challenges shift from *prompt engineering* to *operational engineering*:

| Toy AI Prototype / Script | The Production Reality | How AegisAI Solves It |
|---|---|---|
| Direct API call to OpenAI/Groq | Provider encounters 503 or latency spikes; user gets blank screen or 500. | **Circuit Breaker + Exponential Retry + Controlled Fallback** keeps the UI responsive. |
| User double-clicks "Submit" or network drops | LLM executes twice, charging double tokens and creating duplicate database side-effects. | **Idempotency Key Engine** locks the request and replays stored results instantly. |
| Model returns invalid JSON or hallucinated fields | Downstream SQL database or microservice crashes when parsing the JSON. | **Guardrail Engine** intercepts output, auto-prompts model to correct itself, or gracefully falls back. |
| Thousands of identical customer questions asked daily | Provider is paid for every identical call, exhausting monthly API budgets. | **SHA-256 Redis Cache** returns cached results in <5ms at $0.00 cost. |
| Malicious user floods the AI endpoint | API key quota exhausted, shutting down the platform for all enterprise users. | **Atomic Sliding-Window Rate Limiting** caps abuse per user before touching the LLM. |
| Regulators or internal auditors ask "Who ran this AI workflow and what happened?" | No records, or logs full of plain-text passwords and confidential prompts. | **Audit Trail Engine** records actor, outcome, latency, and tokens with zero PII/secret exposure. |

### Real-World Industry Use Cases

1. **Financial Services & Banking (Fraud & Incident Analysis):**
   - *Scenario:* Analysts query the AI system to summarize high-volume transaction anomalies.
   - *Impact:* AegisAI guarantees that duplicate analyst clicks do not trigger double-billing, audit logs record every query for financial compliance (SOC2/FINRA), and transient provider outages never block analysts from critical incident views.
2. **Healthcare & Life Sciences (Clinical Document Extraction):**
   - *Scenario:* Extracting structured lab values or clinical diagnoses into fixed schemas.
   - *Impact:* AegisAI enforces strict JSON structure and allowed medical categories. If the model hallucinates an invalid category, AegisAI self-heals by issuing an automatic correction prompt before human review.
3. **Enterprise Customer Support SaaS:**
   - *Scenario:* Automated support agent answering customer inquiries.
   - *Impact:* Thousands of users asking "How do I reset my password?" hit the Redis cache instantly at zero marginal cost. Rate limiting stops bot scraping, and circuit breakers protect the company if the AI provider goes down.
4. **DevOps & Infrastructure Alert Triage:**
   - *Scenario:* Autonomous root-cause analysis bot triggered by alert managers (PagerDuty/Datadog).
   - *Impact:* When an incident occurs, hundreds of automated alerts might trigger simultaneously. Idempotency guarantees each alert is analyzed only once, OpenTelemetry traces the exact execution path, and Prometheus alerts the team if token spend exceeds thresholds.

---

## 3. High-Level System Architecture

AegisAI is structured as a modular monolithic service with clear boundary separations:

```text
                                 ┌──────────────────────────────────────────────┐
                                 │         Client Application / Browser         │
                                 │    (Streamlit Dashboard or External API)    │
                                 └──────────────────────┬───────────────────────┘
                                                        │ HTTPS + Bearer JWT
                                                        ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ FASTAPI APPLICATION GATEWAY (app/main.py, app/api/)                                                              │
│                                                                                                                  │
│  [Middleware Pipeline]                                                                                           │
│    1. RequestIDMiddleware  ──► Assigns/propagates X-Request-ID, binds structlog contextvars                      │
│    2. OpenTelemetry Tracing ──► Initializes parent root span for HTTP request                                    │
│    3. Global Exception Handler ──► Traps AppError, ValidationErrors, 500s into standardized ErrorResponse        │
│                                                                                                                  │
│  [API Endpoints]                                                                                                 │
│    • /health, /ready            • /api/v1/auth/login        • /api/v1/me, /api/v1/admin-only                     │
│    • /api/v1/ai/process         • /api/v1/audit/events      • /metrics                                           │
└───────────────────────────────────────┬──────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ENTERPRISE AI ORCHESTRATION PIPELINE (app/services/ai_service.py)                                                │
│                                                                                                                  │
│  Step 1: Rate Limiting       ──► Redis INCR/EXPIRE (10 req/min/user; fails open if Redis is down)               │
│  Step 2: Pre-audit Log       ──► DB AuditEvent (actor, action="ai.process.attempt", outcome="allowed")           │
│  Step 3: Idempotency Claim   ──► DB WorkflowExecution (idempotency_key status="started" or replay)              │
│  Step 4: Cache Evaluation    ──► Redis SHA-256 (provider|model|prompt|system_prompt|temp) -> 15m TTL             │
│  Step 5: Fault Injection     ──► X-Fail-Mode evaluation (timeout, error_500, rate_limit, invalid, db_timeout)    │
│  Step 6: Reliability Wrapper ──► Circuit Breaker (CLOSED/OPEN/HALF_OPEN)                                         │
│                                      └── Retry Engine (max 3 attempts, exponential backoff, ±25% jitter)         │
│                                            └── Per-attempt 30s Timeout Enforcement                               │
│  Step 7: Model Provider Call ──► Provider Factory (GroqProvider -> openai/gpt-oss-120b)                          │
│  Step 8: Output Validation   ──► Guardrails: Regex JSON extraction, required fields, allowed values              │
│                                      └── On error: 1 self-healing retry with correction prompt                       │
│  Step 9: Cost & Metrics      ──► Calculate cost per 1M tokens, update Prometheus counters/histograms             │
│  Step 10: State Persistence  ──► Update WorkflowExecution, write AIUsage, write Failure if applicable          │
│  Step 11: Post-audit Log     ──► DB AuditEvent (action="ai.process", outcome="success", safe metadata)           │
└──────────────┬────────────────────────┬───────────────────────┬─────────────────────────────────┬────────────────┘
               │                        │                       │                                 │
               ▼                        ▼                       ▼                                 ▼
┌────────────────────────┐  ┌───────────────────────┐  ┌─────────────────────────┐  ┌──────────────────────────────┐
│  AI Provider Interface │  │  PostgreSQL Database  │  │  In-Memory Redis Cache  │  │ Observability Infrastructure │
│                        │  │  (Neon / Local)       │  │                         │  │                              │
│  • GroqProvider        │  │  • request_logs       │  │  • Fixed Window Rate    │  │  • Prometheus Metrics        │
│    (openai/gpt-oss-    │  │  • ai_usage           │  │    Limiting             │  │    (/metrics endpoint)       │
│     120b model)        │  │  • workflow_execs     │  │  • Semantic Response    │  │  • Structlog JSON Logging    │
│  • Extensible Base     │  │  • failures           │  │    Caching (15m TTL)    │  │  • OpenTelemetry Tracing     │
│    ModelProvider class │  │  • audit_events       │  │  • Graceful fail-open   │  │    (Console / OTLP exporter) │
└────────────────────────┘  └───────────────────────┘  └─────────────────────────┘  └──────────────────────────────┘
```

---

## 4. End-to-End Request Workflow (Step-by-Step Walkthrough)

To understand exactly how AegisAI processes every request, here is the complete trace from the moment a user clicks **"Run AI Request"** on the dashboard or sends a `POST /api/v1/ai/process` call:

### Phase 1: Ingestion & Request Correlation
1. **Network Arrival:** The HTTP request arrives at Uvicorn/FastAPI.
2. **Correlation ID (`RequestIDMiddleware`):**
   - The middleware checks for an incoming `X-Request-ID` HTTP header.
   - If not provided by the client, it generates a fresh UUIDv4 (e.g. `05f22ad8-c297-494f-bca0-0fbf2df19b87`).
   - It attaches `request.state.request_id` and binds it to Python's `contextvars` via `bind_request_context()`.
   - **Result:** Every subsequent log message written during this thread/coroutine automatically includes `"request_id": "05f22ad8..."` without manually passing loggers.
3. **Response Guarantee:** The middleware guarantees that `X-Request-ID` is returned in the response headers.

### Phase 2: Authentication & Authorization (RBAC)
1. **Token Extraction:** FastAPI's `OAuth2PasswordBearer` extracts the token from `Authorization: Bearer <token>`.
2. **Cryptographic Validation:** `decode_access_token()` verifies the JWT signature against `JWT_SECRET_KEY` using HS256 and checks expiration (`exp`).
3. **Principal Identity:** A `CurrentUser(username=..., role=...)` object is constructed.
4. **Least-Privilege Enforcement:** If the route requires a specific role (e.g. `ADMIN` for `/api/v1/audit/events`), `require_roles("ADMIN")` checks the role. If unauthorized, it immediately raises a clean `403 Forbidden` response.

### Phase 3: Rate Limiting (Abuse Prevention)
1. **Redis Client Resolution:** The application requests the Redis client via `get_redis()`.
2. **Sliding/Fixed Window Check:** Key `rl:ai.process:<username>` is incremented using Redis `INCR`.
3. **TTL Initialization:** If the count is 1 (first request in window), a TTL of 60 seconds is set.
4. **Threshold Evaluation:** If count > 10 requests, a `429 Too Many Requests` HTTPException is raised, and the Prometheus counter `aiops_rate_limit_hits_total` increments.
5. **Graceful Degradation (Fail-Open):** If Redis is offline or unreachable, the check catches `RedisError`, logs a warning, and **allows the request to proceed**. A temporary cache outage never takes down the entire AI platform.

### Phase 4: Pre-Execution Audit Logging
1. Before attempting any expensive or stateful operation, the service invokes `audit.record()`:
   - `actor`: `<username>`
   - `action`: `"ai.process.attempt"`
   - `outcome`: `"allowed"`
   - `request_id`: `<current_request_id>`
   - `metadata`: `{"idempotency_key": "...", "fail_mode": "..."}`
2. **Fail-Safe Design:** If the database write fails, the error is caught, logged, and rolled back; it **never crashes the business workflow**.

### Phase 5: Idempotency Claim (Deduplication)
1. If the client provided an `Idempotency-Key` header (e.g., from an automated retry or multi-stage workflow):
   - The engine attempts to insert a record into the `workflow_executions` table with `status="started"`.
2. **Duplicate Detection:**
   - If an `IntegrityError` (unique constraint violation) occurs, another request with this key was already submitted.
   - The engine queries the existing row:
     - If `status == "started"`, the original request is still actively running. The engine returns **`409 Conflict`** ("A request with this Idempotency-Key is still in progress").
     - If `status == "completed"`, the original request succeeded. The engine decodes the stored `result` JSON and **returns it immediately without calling the AI provider**.
     - An audit record `action="ai.process.replay"` is recorded.

### Phase 6: Semantic Response Caching
1. If no idempotency replay was performed, the cache engine checks Redis.
2. **Cache Key Formula:**
   $$\text{Key} = \text{"ai:cache:"} + \text{SHA256}(\text{provider} + "|" + \text{model} + "|" + \text{prompt} + "|" + \text{system\_prompt} + "|" + \text{temp})$$
3. **Cache Hit:** If found in Redis:
   - `aiops_cache_hits_total` increments.
   - Idempotency record (if present) is marked completed.
   - Audit record `action="ai.process"`, `outcome="success"`, `metadata={"cached": True}` is saved.
   - Cached response is returned to the client in <5ms.
4. **Cache Miss:** `aiops_cache_misses_total` increments; execution proceeds to the model provider.

### Phase 7: Model Provider Gateway & Failure Injection Check
1. The platform resolves the configured AI provider via `app/providers/factory.py` (instantiating `GroqProvider`).
2. **Fault Injection Hook:** If the request includes the `X-Fail-Mode` header (used for testing and demos):
   - The provider is wrapped in `FailingProvider(provider, mode)` to simulate outages (`timeout`, `error_500`, `rate_limit`, `invalid`, `db_timeout`) without contacting the real Groq API.

### Phase 8: Reliability Pipeline Execution (`resilient_call`)
The provider call is wrapped in three nested reliability primitives:
$$\text{resilient\_call} = \text{CircuitBreaker} \circ \text{RetryWithBackoff} \circ \text{Timeout}$$

1. **Circuit Breaker Check:**
   - If 3 consecutive failures recently occurred, state is **`OPEN`**.
   - Immediate **`CircuitOpenError`** is thrown without touching network or spending tokens.
   - After 20 seconds cooldown, state becomes **`HALF_OPEN`** to allow a single trial probe.
2. **Timeout Enforcement:**
   - Groq/HTTPX client is set to a strict 30-second timeout per attempt.
3. **Retry with Exponential Backoff + Jitter:**
   - If a call fails, `is_retryable(exc)` classifies the error:
     - **Retryable:** Upstream 429 (rate limit), 500/502/503/504 (server error), network disconnects, timeouts.
     - **Non-Retryable:** 400 Bad Request, 401 Unauthorized, 403 Forbidden, 422 Validation Error. Fails fast immediately.
   - For retryable errors, attempt counter increments, Prometheus metric `aiops_retries_total` is bumped, and backoff delay is calculated:
     $$\text{delay} = \min(0.5 \times 2^{(\text{attempt}-1)}, 8.0) + \text{Uniform}(0, \text{delay} \times 0.25)$$
   - Up to 3 total attempts are made.
4. **Controlled Fallback:**
   - If all retries are exhausted or breaker is OPEN, the exception is caught.
   - The failure is logged and written to the `failures` table.
   - A deterministic, safe fallback response is returned:
     - `output`: `"The AI model is temporarily unavailable or produced invalid output. Your request was received (request_id logged) — please retry shortly."`
     - `input_tokens = 0`, `output_tokens = 0` (marker for fallbacks).
     - HTTP Status remains `200 OK` so upstream clients can parse the response gracefully.

### Phase 9: AI Output Validation & Self-Healing Guardrails
If the model succeeds and the client requested structured output (`StructuredOutputSpec`):
1. **JSON Extraction:** Tolerates markdown fences (` ```json { ... } ``` `) by using regular expression matching to isolate the JSON object.
2. **Schema & Constraint Checks:**
   - Output length is verified against `MAX_OUTPUT_CHARS = 8000`.
   - Checks that all `required_fields` exist in the parsed JSON.
   - If `allowed_values` are specified (e.g. `severity` must be one of `["low", "medium", "high"]`), validates the enum.
3. **Self-Healing Correction Loop:**
   - If validation fails, `aiops_llm_invalid_output_total` increments.
   - The service builds a targeted **correction prompt**:
     ```text
     [Original Prompt]
     Your previous reply failed validation: missing required fields: ['severity'].
     Reply with ONLY a JSON object containing these fields: ['summary', 'severity'].
     ```
   - It executes **one targeted retry** against the AI model with the correction prompt.
   - If the retry succeeds, `invalid_output_recovered` is logged.
   - If the retry also fails, `validation_failed=True`, `aiops_llm_invalid_output_total` increments again, and a safe fallback response is returned with `validation_failed=True`.

### Phase 10: Cost Accounting & Observability Telemetry
1. **Cost Calculation:** Input and output tokens are measured against the platform's price table:
   $$\text{Estimated Cost} = \left(\frac{\text{input\_tokens}}{1,000,000} \times P_{\text{in}}\right) + \left(\frac{\text{output\_tokens}}{1,000,000} \times P_{\text{out}}\right)$$
2. **Prometheus Metrics Updates:**
   - `aiops_llm_requests_total{provider, model, outcome="success"}.inc()`
   - `aiops_llm_tokens_total{provider, model, kind="input"}.inc(tokens)`
   - `aiops_llm_tokens_total{provider, model, kind="output"}.inc(tokens)`
   - `aiops_llm_latency_seconds.observe(latency)`
   - `aiops_estimated_cost_usd_total.inc(cost)`
   - `aiops_requests_total{endpoint="ai.process", status="200"}.inc()`
   - `aiops_request_latency_seconds.observe(total_latency)`
3. **OpenTelemetry Span Attributes:** The `ai.model_call` and `ai.process_endpoint` spans record model name, provider, token counts, and execution latency.
4. **Structured Log:** `log.info("request_completed", status="success", latency_ms=..., ...)` outputs a single JSON log line.

### Phase 11: Database Persistence & Storage
1. **AI Usage Record:** A new row is inserted into `ai_usage`:
   - `request_id`, `provider`, `model`, `input_tokens`, `output_tokens`, `latency_ms`, `estimated_cost_usd`, `created_at`.
2. **Cache Storage:** If not a fallback (`output_tokens > 0`), the result is saved to Redis with a 15-minute TTL.
3. **Idempotency Completion:** If an `Idempotency-Key` was provided, the `workflow_executions` row is updated with `status="completed"` and `result=response.model_dump()`.
4. **Post-Execution Audit:** An audit event is recorded:
   - `action`: `"ai.process"`
   - `outcome`: `"success"`
   - `metadata`: `{"input_tokens": ..., "output_tokens": ..., "cached": False, "validation_failed": ...}`

### Phase 12: Response Dispatch
The API client receives an HTTP 200 with the full `AIProcessResponse` JSON body and the `X-Request-ID` header.

---

## 5. Exhaustive Module & File-by-File Breakdown

### `app/core/` (Foundational Infrastructure)
- **`config.py`**:
  - Implements `Settings` using `pydantic-settings`.
  - Reads environment variables with defaults: `APP_ENV` ("local"), `AI_PROVIDER` ("groq"), `AI_MODEL` ("openai/gpt-oss-120b"), `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES` (60).
  - Uses `@lru_cache` on `get_settings()` to avoid repeatedly re-parsing environment variables.
- **`database.py`**:
  - Configures SQLAlchemy engine with `pool_pre_ping=True` (detects stale connections).
  - Configures `SessionLocal = sessionmaker(...)`.
  - Defines `Base(DeclarativeBase)` for ORM models.
  - Implements `get_db()` generator dependency for FastAPI route injection.
- **`security.py`**:
  - Password hashing with `passlib.context.CryptContext(schemes=["bcrypt"])`.
  - `create_access_token(subject, role)`: creates HS256 signed JWTs with expiration timestamp.
  - `decode_access_token(token)`: validates token integrity and returns payload.
- **`users.py`**:
  - Implements the in-memory demo user store (per ADR-003).
  - Seeds three demo users: `admin`, `dev`, `user` with pre-hashed bcrypt passwords.
  - Exposes `get_user(username)`. Designed for drop-in replacement with a database table without modifying endpoint logic.
- **`redis_client.py`**:
  - Manages the shared Redis connection.
  - Implements graceful degradation: calls `ping()` with a 2-second timeout. If Redis is unreachable, returns `None`.
  - Guarantees the application never crashes due to an unavailable Redis instance.
- **`errors.py`**:
  - Custom `AppError(Exception)` base class.
  - `register_exception_handlers(app)`: registers handlers for `AppError`, Pydantic's `RequestValidationError` (HTTP 422), and unhandled `Exception` (HTTP 500).
  - Ensures every single error returned by the API matches the standardized `ErrorResponse` schema with correlation `request_id`.

### `app/models/` (SQLAlchemy ORM Entities)
- **`request_log.py` (`request_logs` table)**:
  - Tracks every inbound HTTP request: `id` (UUID), `request_id` (unique index), `endpoint`, `method`, `user_id`, `status_code`, `latency_ms`, `created_at`.
- **`ai_usage.py` (`ai_usage` table)**:
  - Tracks token-level consumption and financial cost: `id`, `request_id` (indexed), `provider`, `model`, `input_tokens`, `output_tokens`, `latency_ms`, `estimated_cost_usd`, `created_at`.
- **`workflow_execution.py` (`workflow_executions` table)**:
  - Core engine for request deduplication and idempotency: `id`, `idempotency_key` (unique index), `request_id`, `status` ("started" | "completed" | "failed"), `result` (JSONB), `error` (Text), `created_at`, `updated_at`.
- **`failure.py` (`failures` table)**:
  - Captures operational anomalies: `id`, `request_id`, `operation`, `error_type`, `error_message`, `retry_count`, `created_at`.
- **`audit_event.py` (`audit_events` table)**:
  - Enterprise compliance and governance log: `id`, `request_id`, `actor` (user), `action` (e.g. `ai.process`), `resource`, `outcome` ("success" | "failure" | "allowed"), `metadata_` (JSONB), `created_at`.

### `app/schemas/` (Pydantic Data Contracts)
- **`auth.py`**:
  - `Role(StrEnum)`: `ADMIN`, `DEVELOPER`, `USER`.
  - `LoginRequest`: username and password validation.
  - `TokenResponse`: `access_token`, `token_type = "bearer"`.
  - `CurrentUser`: principal extracted from validated JWT.
- **`ai.py`**:
  - `AIProcessRequest`: `prompt` (1-8000 chars), `system_prompt` (optional, <=4000 chars), `temperature` (0.0-2.0, default 0.7), `structured_output` (`StructuredOutputSpec` or None).
  - `AIProcessResponse`: `request_id`, `provider`, `model`, `output`, `input_tokens`, `output_tokens`, `latency_ms`, `structured_result`, `validation_failed`.
- **`errors.py`**:
  - `ErrorResponse`: `error` (machine code), `message` (human summary), `request_id`, `detail` (optional validation errors list).

### `app/providers/` (AI Model Abstraction Layer)
- **`base.py`**:
  - Defines the abstract contract `ModelProvider(ABC)`.
  - Defines `ChatMessage(role, content)` and `LLMResult(content, input_tokens, output_tokens, latency_ms, model, raw)`.
  - Any future AI provider (OpenAI, Anthropic, Bedrock, Ollama) can be implemented by satisfying this single interface.
- **`groq_provider.py`**:
  - Concrete implementation wrapping Groq's official Python SDK.
  - Sends messages to Groq chat completions API with strict execution timeout.
  - Measures execution latency with `time.perf_counter()`.
  - Extracts token counts from Groq API response `usage`.
- **`factory.py`**:
  - Implements the Factory Pattern: maps `AI_PROVIDER` string to the appropriate provider class.
  - Ensures business logic has zero direct dependencies on third-party SDKs.

### `app/reliability/` (Hand-Crafted Resiliency Engine)
- **`retry.py`**:
  - Implements exponential backoff with randomized jitter.
  - `is_retryable(exc)`: classifies exceptions. Duck-types `status_code` to catch HTTP 429 and 5xx without importing vendor SDKs.
  - Calculates delay: $\min(\text{base} \times 2^{\text{attempt}-1}, \text{max}) + \text{jitter}$.
  - Increments Prometheus counter `aiops_retries_total`.
- **`circuit_breaker.py`**:
  - Thread-safe Finite State Machine: `CLOSED` $\rightarrow$ `OPEN` $\rightarrow$ `HALF_OPEN`.
  - `failure_threshold`: 3 failures to trip.
  - `recovery_timeout_seconds`: 20.0 seconds cooldown before moving to `HALF_OPEN`.
  - If a trial call succeeds in `HALF_OPEN`, breaker resets to `CLOSED`. If it fails, it trips back to `OPEN`.
  - Tracks total trips in `trip_count` for metric reporting.
- **`decorators.py`**:
  - `resilient_call()`: cleanly composes the circuit breaker, retry engine, and HTTP timeout into a single unified execution wrapper.
  - Translates `httpx.TimeoutException` into standard `TimeoutError`.

### `app/services/` (Business & Operational Services)
- **`ai_service.py`**:
  - Core orchestrator coordinating messages, provider factory, resilient call, structured validation retry, token cost calculation, Prometheus metric recording, OpenTelemetry span annotation, and database persistence.
  - Implements `FALLBACK_MESSAGE` and `_fallback_response()`.
- **`audit.py`**:
  - Fail-safe audit recorder writing to `audit_events`.
  - Ensures metadata only contains safe operational telemetry (tokens, latency, error types) and never leaks raw prompts, PII, or secrets.
- **`cache.py`**:
  - Redis-backed semantic response caching with 15-minute TTL (`900s`).
  - Keyed by SHA-256 hash of prompt inputs.
  - Explicitly enforces that fallback responses (`output_tokens == 0`) are **never cached**.
- **`idempotency.py`**:
  - Manages key lifecycle in `workflow_executions`: `begin()`, `get_existing()`, `complete()`, `fail()`.
  - Handles concurrent in-flight requests by raising HTTP 409 Conflict.
- **`rate_limit.py`**:
  - Fixed-window rate limiting (10 req/min/user).
  - Uses atomic Redis `INCR` + `EXPIRE`.
  - Fails open gracefully if Redis is unavailable.
- **`validation.py`**:
  - `validate_structured_output()`: parses JSON, handles markdown code fences, checks required fields and allowed enum values.
  - `build_correction_prompt()`: constructs automated prompt to self-heal invalid model responses.
- **`failure_injection.py`**:
  - Controlled chaos testing hook listening to `X-Fail-Mode`.
  - Supports: `timeout`, `error_500`, `rate_limit`, `invalid`, `db_timeout`.
  - Wraps provider in `FailingProvider` to test the entire failure-recovery pipeline without consuming external API quota.

### `app/observability/` (Telemetry & Monitoring)
- **`logging.py`**:
  - Configures `structlog` for high-performance JSON log rendering.
  - Integrates `merge_contextvars`, ISO 8601 UTC timestamps, log level, and exception formatting.
- **`context.py`**:
  - Helper functions `bind_request_context()` and `unbind_request_context()` to ensure context isolation across asynchronous requests.
- **`metrics.py`**:
  - Defines all Prometheus metrics: request count, request latency, retries, circuit breaker trips, rate limit hits, cache hits/misses, LLM calls, LLM tokens, LLM latency, invalid outputs, and estimated cost.
  - Implements `estimate_cost_usd()` using configured per-million token pricing table.
  - Provides `metrics_response()` for the `/metrics` endpoint.
- **`tracing.py`**:
  - OpenTelemetry configuration.
  - Defaults to `ConsoleSpanExporter` for transparent local development, switches automatically to `OTLPSpanExporter` if `OTEL_EXPORTER_OTLP_ENDPOINT` is provided.
  - Configures a `NoOpTracerProvider` when running tests (`APP_ENV=test`) to keep test execution clean and fast.

### `app/middleware/` (HTTP Interceptors)
- **`request_id.py`**:
  - Starlette middleware intercepting every incoming HTTP request.
  - Extracts or creates `X-Request-ID`.
  - Binds contextvars before routing and clears them in a `finally` block.
  - Echoes `X-Request-ID` on the outgoing response.

### `app/api/` (FastAPI Routers)
- **`health.py`**: System liveness (`/health`) and readiness (`/ready`) endpoints.
- **`auth.py`**: OAuth2 password flow login (`/api/v1/auth/login`) generating JWTs; current user dependency (`get_current_user`) and role authorization factory (`require_roles`).
- **`ai.py`**: Authenticated AI execution endpoint (`POST /api/v1/ai/process`) with tracing, rate limiting, audit logging, idempotency, caching, and fallback handling.
- **`audit.py`**: Administrator-only audit inspection endpoint (`GET /api/v1/audit/events`) with pagination and filtering by actor or outcome.
- **`protected.py`**: Demonstration endpoints (`/api/v1/me`, `/api/v1/admin-only`) verifying RBAC roles.

### `streamlit/` (Operations Dashboard)
- **`app.py`**:
  - Multi-page operational UI: Overview (counters & cost), AI Operations (interactive execution & structured output testing), Failure Testing (chaos scenario simulation), Audit Events (admin-only audit log review), System Health (liveness/readiness), and Metrics (Prometheus metric inspection).
- **`api_client.py`**:
  - Resilient HTTP client using Python `requests`.
  - Connects to the FastAPI backend with normalized error handling (`APIClientError`).
  - Reads configuration from Streamlit secrets or environment variables.

---

## 6. Complete Database Schema Architecture

The database schema is managed via **Alembic** migrations (`alembic/versions/1ef9dfb826bb_create_operational_tables.py`) and executed against PostgreSQL:

```mermaid
erDiagram
    REQUEST_LOGS {
        uuid id PK
        string request_id UK "Unique index"
        string endpoint
        string method
        string user_id "Nullable"
        int status_code
        float latency_ms "Nullable"
        datetime created_at
    }

    AI_USAGE {
        uuid id PK
        string request_id "Index"
        string provider
        string model
        int input_tokens
        int output_tokens
        float latency_ms
        float estimated_cost_usd
        datetime created_at
    }

    WORKFLOW_EXECUTIONS {
        uuid id PK
        string idempotency_key UK "Unique index"
        string request_id "Index"
        string status "started | completed | failed"
        jsonb result "Nullable"
        text error "Nullable"
        datetime created_at
        datetime updated_at
    }

    FAILURES {
        uuid id PK
        string request_id "Index, Nullable"
        string operation
        string error_type
        text error_message
        int retry_count
        datetime created_at
    }

    AUDIT_EVENTS {
        uuid id PK
        string request_id "Index, Nullable"
        string actor
        string action
        string resource "Nullable"
        string outcome "success | failure | allowed"
        jsonb metadata "Safe operational fields"
        datetime created_at
    }
```

### Table Details & Indexes
1. **`request_logs`**:
   - Primary Key: `id` (UUID).
   - Index: `ix_request_logs_request_id` (`UNIQUE`).
   - Purpose: Ingestion log tracking every HTTP request, endpoint, status code, and latency.
2. **`ai_usage`**:
   - Primary Key: `id` (UUID).
   - Index: `ix_ai_usage_request_id`.
   - Purpose: Fine-grained financial and token tracking for every AI model interaction.
3. **`workflow_executions`**:
   - Primary Key: `id` (UUID).
   - Indexes: `ix_workflow_executions_idempotency_key` (`UNIQUE`), `ix_workflow_executions_request_id`.
   - Purpose: Prevents race conditions and guarantees once-and-only-once execution semantics for idempotent requests.
4. **`failures`**:
   - Primary Key: `id` (UUID).
   - Index: `ix_failures_request_id`.
   - Purpose: Permanent audit of system degradations, provider errors, and circuit trips.
5. **`audit_events`**:
   - Primary Key: `id` (UUID).
   - Index: `ix_audit_events_request_id`.
   - Purpose: Immutable audit log for SOC2/ISO enterprise compliance.

---

## 7. API Reference & Contract Specifications

### 1. Authentication: Login
- **Endpoint:** `POST /api/v1/auth/login`
- **Content-Type:** `application/x-www-form-urlencoded`
- **Body:** `username=admin&password=admin-pass-123`
- **Response (200 OK):**
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsIn...",
    "token_type": "bearer"
  }
  ```

### 2. AI Execution: Process Prompt
- **Endpoint:** `POST /api/v1/ai/process`
- **Headers:**
  - `Authorization: Bearer <token>` (Required)
  - `Idempotency-Key: <uuid>` (Optional)
  - `X-Fail-Mode: <mode>` (Optional, demo only)
  - `X-Request-ID: <uuid>` (Optional)
- **Request Body:**
  ```json
  {
    "prompt": "Analyze the incident log and extract severity.",
    "system_prompt": "You are a senior site reliability engineer.",
    "temperature": 0.5,
    "structured_output": {
      "required_fields": ["summary", "severity"],
      "allowed_values": {
        "severity": ["low", "medium", "high", "critical"]
      }
    }
  }
  ```
- **Response (200 OK):**
  ```json
  {
    "request_id": "05f22ad8-c297-494f-bca0-0fbf2df19b87",
    "provider": "groq",
    "model": "openai/gpt-oss-120b",
    "output": "{\"summary\": \"Database connection timeout\", \"severity\": \"high\"}",
    "input_tokens": 42,
    "output_tokens": 18,
    "latency_ms": 342.15,
    "structured_result": {
      "summary": "Database connection timeout",
      "severity": "high"
    },
    "validation_failed": false
  }
  ```

### 3. Governance: Audit Events (Admin Only)
- **Endpoint:** `GET /api/v1/audit/events?limit=50&outcome=success`
- **Headers:** `Authorization: Bearer <admin-token>`
- **Response (200 OK):**
  ```json
  {
    "count": 1,
    "events": [
      {
        "id": "c1f72e39-81bc-40d3-a554-9a3d4679ee32",
        "request_id": "05f22ad8-c297-494f-bca0-0fbf2df19b87",
        "actor": "admin",
        "action": "ai.process",
        "resource": null,
        "outcome": "success",
        "metadata": {
          "input_tokens": 42,
          "output_tokens": 18,
          "cached": false,
          "validation_failed": false
        },
        "created_at": "2026-10-28T11:00:00Z"
      }
    ]
  }
  ```
- **Response (403 Forbidden for Non-Admins):**
  ```json
  {
    "detail": "Insufficient permissions"
  }
  ```

### 4. Observability: Prometheus Metrics
- **Endpoint:** `GET /metrics`
- **Response (200 OK):** Standard Prometheus exposition text format:
  ```text
  aiops_requests_total{endpoint="ai.process",status="200"} 42.0
  aiops_retries_total{operation="ai.model_call"} 4.0
  aiops_circuit_breaker_trips_total{name="llm"} 0.0
  aiops_cache_hits_total 12.0
  aiops_cache_misses_total 30.0
  aiops_llm_tokens_total{kind="input",model="openai/gpt-oss-120b",provider="groq"} 12450.0
  aiops_llm_tokens_total{kind="output",model="openai/gpt-oss-120b",provider="groq"} 4810.0
  aiops_estimated_cost_usd_total{model="openai/gpt-oss-120b",provider="groq"} 0.002688
  ```

### 5. System Probes
- `GET /health` $\rightarrow$ `{"status": "ok", "service": "enterprise-ai-ops"}`
- `GET /ready` $\rightarrow$ `{"status": "ready"}`

---

## 8. Failure Demonstration & Chaos Engineering

AegisAI includes built-in chaos injection to rigorously verify recovery paths without requiring live failures from Groq:

| Mode | Simulates | Recovery Chain Triggered | Result |
|---|---|---|---|
| `timeout` | LLM latency > 30s | 30s timeout tripped $\rightarrow$ Exponential retry (attempts 1, 2, 3) $\rightarrow$ Retries exhausted $\rightarrow$ Controlled fallback response. | HTTP 200, Fallback message, tokens=0, failure persisted. |
| `error_500` | Upstream LLM internal server crash | HTTP 500 classified as retryable $\rightarrow$ 2 retries executed $\rightarrow$ Fallback response returned. | `aiops_retries_total` bumps by 2, `aiops_llm_requests_total{outcome="error"}` bumps by 1. |
| `rate_limit` | Upstream LLM HTTP 429 quota throttle | HTTP 429 classified as retryable $\rightarrow$ 2 retries executed $\rightarrow$ Fallback response returned. | Retries recorded, failure row inserted, clean response returned. |
| `invalid` | Malformed LLM JSON response | JSON parser fails $\rightarrow$ Auto-correction prompt generated $\rightarrow$ Model retried $\rightarrow$ Still invalid $\rightarrow$ Controlled fallback. | `aiops_llm_invalid_output_total` increments, `validation_failed=true`. |
| `db_timeout` | Database transaction commit failure | Engine catches exception $\rightarrow$ Rollback executed $\rightarrow$ Structured error formatted with `request_id`. | Standardized JSON error response returned. |

---

## 9. Testing Strategy & CI/CD Pipeline

### Multi-Tier Test Suite
1. **Unit Tests (Fast, Isolated, Zero Network):**
   - `test_validation.py`: JSON extraction from markdown, missing fields, schema mismatches, oversized payloads.
   - `test_circuit_breaker.py`: State transitions (`CLOSED` $\rightarrow$ `OPEN` $\rightarrow$ `HALF_OPEN`), cooldown timers, trip counters.
   - `test_retry.py`: Exponential backoff math, jitter bounds, retryable vs. non-retryable exception classification.
   - `test_decorators.py`: Composition of circuit breaker, retry, and timeout decorators.
   - `test_metrics.py`: Cost calculation formula precision and pricing table defaults.
   - `test_failure_injection.py`: Verification of all 5 injection modes.
2. **Integration Tests (PostgreSQL via Testcontainers):**
   - Uses real PostgreSQL container automatically spun up via `testcontainers[postgres]`.
   - Never pollutes development or production databases.
   - AI provider is mocked (`respx`) — **zero Groq API quota is ever consumed in tests**.
   - OpenTelemetry runs with `NoOpTracerProvider` when `APP_ENV=test`.
   - Covers authentication, RBAC authorization, audit filtering, health probes, and AI request workflows.

### CI/CD Automation (GitHub Actions)
The workflow file (`.github/workflows/ci.yml`) executes on every `push` and `pull_request`:
1. **Job 1: Lint & Test:**
   - Installs dependencies on Ubuntu 24.04 with Python 3.11.
   - Ruff format check: `ruff format --check app/ streamlit/ tests/`.
   - Ruff lint check: `ruff check app/ streamlit/ tests/`.
   - Pytest execution: `pytest -v` across all 41+ unit and integration tests.
2. **Job 2: Docker Build Validation:**
   - Runs `docker compose config` to validate compose configurations.
   - Runs `docker compose build` to ensure containers build cleanly without layer defects.
3. **Job 3: Docker Hub Publishing (On push to `main`):**
   - Authenticates to Docker Hub using repository secrets.
   - Builds and pushes multi-architecture images for both `aegis-ai-api` and `aegis-ai-dashboard`.
   - Publishes two tags per image: `latest` (rolling) and the exact Git SHA (immutable).

---

## 10. How to Explain This Project (Presentation & Interview Guide)

When speaking to an engineering leader, hiring manager, or technical architect, use this framework:

### 30-Second Elevator Pitch
> *"AegisAI is an Enterprise AI Operations platform that solves the 'Day 2' production challenges of Generative AI. While building a toy AI wrapper is easy, running AI in an enterprise requires industrial-strength reliability, security, and cost control. AegisAI implements custom Circuit Breakers, Exponential Backoff with jitter, Redis semantic caching, atomic rate limiting, database-anchored idempotency, self-healing JSON schema validation, and full OpenTelemetry and Prometheus observability."*

### 2-Minute Technical Walkthrough
> *"When designing AegisAI, we focused on failure modes. LLM APIs are inherently unpredictable—they time out, rate-limit you with 429s, or return malformed JSON.
> 
> In AegisAI, every request enters through a correlation middleware that tags it with a UUID across logs, metrics, traces, and DB records. We enforce JWT role-based access control and rate-limit users via Redis with a graceful fail-open policy.
> 
> For request execution, we built an Idempotency Engine using PostgreSQL row locking so retried requests never double-bill tokens. Our reliability layer composes a thread-safe Circuit Breaker, 30-second timeouts, and Exponential Backoff with jitter.
> 
> If the model hallucinates and produces invalid JSON, our Guardrail Engine catches the syntax or schema violation and triggers an automatic self-healing retry with a targeted correction prompt.
> 
> Finally, every token is measured against a cost model, exported to Prometheus and OpenTelemetry, and audited in PostgreSQL for regulatory compliance."*

### Top 4 Technical Architectural Questions & Answers

**Q1: Why did you write your own Circuit Breaker and Retry logic instead of using an off-the-shelf library like Tenacity?**
> *Answer:* Per Architecture Decision Record ADR-002, hand-writing our reliability primitives allowed us to implement explicit state transitions (`CLOSED`, `OPEN`, `HALF_OPEN`) with thread safety and directly bind Prometheus metrics (`aiops_circuit_breaker_trips_total`, `aiops_retries_total`) without fighting third-party library abstractions. It also keeps our failure-injection testing harness 100% deterministic and transparent.

**Q2: Why does Redis rate limiting fail open instead of failing closed?**
> *Answer:* In an enterprise service, reliability of core business function takes precedence over internal rate limiting. If Redis experiences a brief outage, failing closed would take down the entire AI platform for all legitimate users. Failing open logs a warning and allows requests through, keeping the company's business running while alerts notify the infrastructure team.

**Q3: How do you handle idempotency for long-running AI requests?**
> *Answer:* We use a stateful database pattern in PostgreSQL. When an `Idempotency-Key` arrives, we attempt to insert a record with `status='started'`. If a duplicate request arrives while the first is still processing, the database unique constraint raises an `IntegrityError`, which we convert into an `HTTP 409 Conflict`. Once the original finishes, the row updates to `completed` with the result JSON. Any future duplicate requests retrieve the stored result in 2ms without touching the LLM or incurring token costs.

**Q4: How do you protect user privacy and sensitive enterprise data in logs and audits?**
> *Answer:* We enforce a strict metadata filtering policy. Our audit records, Prometheus metrics, and OpenTelemetry spans only record operational metadata: `actor`, `outcome`, `latency_ms`, `input_tokens`, `output_tokens`, `model`, and error types. Raw prompt texts, system instructions, passwords, and API secrets are strictly forbidden from entering audit records and log lines.

---

## 11. Complete File Tree Reference

```text
enterprise-ai-ops/
├── .github/
│   └── workflows/
│       └── ci.yml                     # GitHub Actions CI/CD Pipeline
├── alembic/
│   ├── versions/
│   │   └── 1ef9dfb826bb_create_operational_tables.py  # Initial DB schema migration
│   ├── env.py                         # Alembic migration environment
│   └── script.py.mako
├── app/
│   ├── api/                           # FastAPI Router Layer
│   │   ├── __init__.py
│   │   ├── ai.py                      # POST /api/v1/ai/process
│   │   ├── audit.py                   # GET /api/v1/audit/events
│   │   ├── auth.py                    # POST /api/v1/auth/login, CurrentUser, require_roles
│   │   ├── health.py                  # GET /health, GET /ready
│   │   └── protected.py               # GET /api/v1/me, GET /api/v1/admin-only
│   ├── core/                          # Core Framework & Config
│   │   ├── __init__.py
│   │   ├── config.py                  # Pydantic Settings
│   │   ├── database.py                # SQLAlchemy Engine, SessionLocal, get_db
│   │   ├── errors.py                  # AppError & Global Exception Handlers
│   │   ├── redis_client.py            # Redis Client with Graceful Degradation
│   │   ├── security.py                # Passlib Bcrypt & PyJWT Helpers
│   │   └── users.py                   # In-memory Demo Users Store
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── request_id.py              # X-Request-ID & Contextvars Middleware
│   ├── models/                        # SQLAlchemy ORM Data Models
│   │   ├── __init__.py
│   │   ├── ai_usage.py                # ai_usage table
│   │   ├── audit_event.py             # audit_events table
│   │   ├── failure.py                 # failures table
│   │   ├── request_log.py             # request_logs table
│   │   └── workflow_execution.py      # workflow_executions table
│   ├── observability/                 # Telemetry & Monitoring Layer
│   │   ├── __init__.py
│   │   ├── context.py                 # Structlog context binding
│   │   ├── logging.py                 # Structlog JSON Logging setup
│   │   ├── metrics.py                 # Prometheus Metrics & Cost Model
│   │   └── tracing.py                 # OpenTelemetry Tracer & Exporters
│   ├── providers/                     # AI Model Provider Layer
│   │   ├── __init__.py
│   │   ├── base.py                    # ModelProvider ABC & Data Classes
│   │   ├── factory.py                 # Provider Factory Pattern
│   │   └── groq_provider.py           # Groq SDK Model Implementation
│   ├── reliability/                   # Resiliency & Fault Tolerance
│   │   ├── __init__.py
│   │   ├── circuit_breaker.py         # Thread-Safe Circuit Breaker FSM
│   │   ├── decorators.py              # Unified resilient_call Wrapper
│   │   └── retry.py                   # Exponential Backoff with Jitter
│   ├── schemas/                       # Pydantic Request/Response Schemas
│   │   ├── __init__.py
│   │   ├── ai.py                      # AIProcessRequest & AIProcessResponse
│   │   ├── auth.py                    # LoginRequest, TokenResponse, Role
│   │   └── errors.py                  # ErrorResponse schema
│   ├── services/                      # Business & Operations Services
│   │   ├── __init__.py
│   │   ├── ai_service.py              # AI Orchestrator Service
│   │   ├── audit.py                   # Fail-Safe Audit Trail Writer
│   │   ├── cache.py                   # SHA-256 Redis Response Cache
│   │   ├── failure_injection.py       # Controlled Chaos Testing Hook
│   │   ├── idempotency.py             # Workflow Execution Claim/Complete
│   │   ├── rate_limit.py              # Per-User Fixed Window Rate Limiting
│   │   └── validation.py              # Structured JSON Output & Self-Healing
│   ├── __init__.py
│   └── main.py                        # FastAPI Application Factory & Entrypoint
├── docs/                              # Project Architecture & Operational Docs
│   ├── AI_MODEL_STRATEGY.md
│   ├── API_CONTRACTS.md
│   ├── ARCHITECTURE.md
│   ├── CHANGELOG.md
│   ├── DATABASE_DESIGN.md
│   ├── DECISIONS.md                   # Architecture Decision Records (ADRs)
│   ├── DEPLOYMENT.md
│   ├── FAILURE_DEMONSTRATION.md       # Empirical Failure Evidence
│   ├── FAILURE_SCENARIOS.md
│   ├── OPERATIONS_RUNBOOK.md
│   ├── PROJECT_ROADMAP.md
│   ├── RELIABILITY.md
│   ├── REQUIREMENTS.md
│   ├── SECURITY.md
│   └── TESTING_STRATEGY.md
├── scripts/
│   └── check_config.py                # Configuration verification script
├── streamlit/                         # Operations Dashboard
│   ├── Dockerfile                     # Dashboard Containerfile
│   ├── api_client.py                  # Resilient Backend API Client
│   └── app.py                         # Streamlit Dashboard UI
├── tests/                             # Automated Test Suite
│   ├── integration/                   # Integration Tests (Testcontainers)
│   │   ├── test_ai_process.py
│   │   ├── test_audit.py
│   │   ├── test_auth.py
│   │   └── test_health.py
│   ├── unit/                          # Unit Tests
│   │   ├── test_circuit_breaker.py
│   │   ├── test_decorators.py
│   │   ├── test_failure_injection.py
│   │   ├── test_metrics.py
│   │   ├── test_retry.py
│   │   └── test_validation.py
│   └── conftest.py                    # Shared Pytest Fixtures & Testcontainer
├── Dockerfile                         # Backend Containerfile
├── alembic.ini                        # Alembic Configuration
├── docker-compose.yml                 # Multi-Container Compose Setup
├── pyproject.toml                     # Python Build & Tooling Configuration
├── requirements.txt                   # Production & Test Dependencies
└── README.md                          # Project Readme
```

