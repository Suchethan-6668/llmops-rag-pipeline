# Spring AI Backend — Deep Architectural Guide

> A mentor-style walkthrough of every moving part in `spring-ai-backend/`.
> This service is a production-minded port of the FastAPI LLMOps Advanced RAG API, built on **Spring Boot 3.5.16**, **Java 21**, and **Spring AI 1.1.8**.

---

## How to read this guide

Each major subsystem follows the same four-part lesson:

1. **THE "WHY" (THE CONCEPT)** — intuition and real-world analogy
2. **THE ARCHITECTURAL COMPONENT** — libraries chosen and why they beat naive alternatives
3. **THE STEP-BY-STEP DATA LIFE CYCLE** — exact request/data flow through classes
4. **CODEBASE MAPPING** — files and line ranges you can open and study

**Project root for this backend:** `spring-ai-backend/`

**Big-picture request journey:**

```
Browser / Frontend
        │
        ▼
┌───────────────────┐
│  Security Wall    │  JwtAuthFilter → UserService → SupabaseJwtValidator
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  Rate Limiter     │  30/min chat · 5/min upload
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  Controllers      │  Threads · Documents · Account · Health
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  RAG Engine       │  Ingest OR Query (10-step pipeline)
└─────────┬─────────┘
          ▼
   ┌──────┴──────┐
   ▼             ▼
PostgreSQL    ChromaDB / SimpleVectorStore
(app data)    (embeddings + chunks)
          │
          ▼
   Phoenix (OTLP traces)
```

---

# Table of Contents

- [Chapter 1: The Request Lifecycle & API Layer](#chapter-1-the-request-lifecycle--api-layer)
- [Chapter 2: The Security Wall](#chapter-2-the-security-wall)
- [Chapter 3: Enterprise Data Discipline](#chapter-3-enterprise-data-discipline)
- [Chapter 4: The Ingestion & Chunking Pipeline](#chapter-4-the-ingestion--chunking-pipeline)
- [Chapter 5: Advanced RAG Search & Math](#chapter-5-advanced-rag-search--math)
- [Chapter 6: Production Observability & Infra](#chapter-6-production-observability--infra)
- [Appendix: Dependency Inventory](#appendix-dependency-inventory)
- [Appendix: Config Knobs Cheat Sheet](#appendix-config-knobs-cheat-sheet)

---

# Chapter 1: The Request Lifecycle & API Layer

This chapter is about the **front door** of the backend: how HTTP requests arrive, how they are shaped into typed Java objects, how bad input is rejected, and how every success or failure becomes a clear HTTP status + JSON body.

---

## 1.1 Controllers — the reception desk

### 1. THE "WHY" (THE CONCEPT)

Imagine a busy hospital. Patients do not walk straight into the operating room. They first meet a **reception desk** that:

- Checks which department they need (routing by URL path)
- Collects forms (request body / query params / multipart files)
- Hands work to specialists (services)
- Returns a clear outcome to the visitor (HTTP response)

In Spring Boot, **controllers** are that reception desk. They should stay thin: parse input, call services, map results to DTOs, and throw typed errors. Business logic (RAG math, JWT crypto, SQL) lives elsewhere.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Role |
|---------|------|
| **`spring-boot-starter-web`** | Embedded Tomcat + Spring MVC (`@RestController`, `@GetMapping`, etc.) |
| **Jackson** (bundled with Web) | JSON ↔ Java; configured for **snake_case** to match the FastAPI frontend contract |
| **`springdoc-openapi-starter-webmvc-ui` 2.8.17** | Auto-generates OpenAPI + Swagger UI at `/swagger-ui.html` |

**Why not raw `HttpServlet`?** Controllers give you dependency injection, content negotiation, validation hooks, and consistent exception mapping — the difference between a weekend script and an API other engineers can trust.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
HTTP Request hits Tomcat
        │
        ▼
DispatcherServlet picks a handler method by path + HTTP verb
        │
        ▼
Controller method runs
  ├─ CurrentUser.require()          → UserEntity from SecurityContext
  ├─ @Valid / manual checks         → reject bad payloads early
  ├─ Call service / repository
  └─ Return DTO record              → Jackson serializes to snake_case JSON
```

**Controllers in this project:**

| Controller | Base path | Job |
|------------|-----------|-----|
| `HealthController` | `/`, `/health` | Public liveness + dependency status |
| `DocsRedirectController` | `/docs` | Redirect to Swagger UI |
| `AccountController` | `/account` | Delete the authenticated account |
| `DocumentController` | `/documents` | List / upload / delete documents |
| `ThreadController` | `/threads` | Chat threads + send message (RAG query) |

**Example — sending a chat message (`ThreadController.sendMessage`):**

1. Client `POST /threads/{id}/messages` with JSON body (`content`, optional `top_k`, `use_history`, `document_ids`).
2. `CurrentUser.require()` pulls the `UserEntity` principal.
3. `ownedThread(...)` ensures the thread belongs to that user (else **404**).
4. Optional history is loaded and folded into the prompt via `buildHistoryPrompt`.
5. Optional `documentIds` are resolved to filenames (must all belong to the user).
6. `ragEngine.query(...)` runs the full RAG pipeline.
7. User + assistant `MessageEntity` rows are saved; thread `updatedAt` is bumped.
8. Response is a `MessageCreateResponse` (messages, answer, contexts, trace, validation).

### 4. CODEBASE MAPPING

| File | What to read |
|------|----------------|
| `spring-ai-backend/src/main/java/com/llmops/controller/HealthController.java` | `root()` ~L29–36, `health()` ~L38–53, `databaseHealth()` ~L55–69 |
| `spring-ai-backend/src/main/java/com/llmops/controller/DocsRedirectController.java` | `redirectDocs()` ~L9–12 |
| `spring-ai-backend/src/main/java/com/llmops/controller/AccountController.java` | `deleteAccount()` ~L19–23 |
| `spring-ai-backend/src/main/java/com/llmops/controller/DocumentController.java` | `listDocuments` ~L46–53, `upload` ~L55–136, `deleteDocument` ~L138–157 |
| `spring-ai-backend/src/main/java/com/llmops/controller/ThreadController.java` | CRUD ~L53–94, `sendMessage` ~L96–166, helpers ~L168–203 |
| `spring-ai-backend/src/main/resources/application.properties` | Port ~L1–2, Jackson snake_case ~L8–10 |

---

## 1.2 DTOs — the shared language with the frontend

### 1. THE "WHY" (THE CONCEPT)

If controllers spoke in raw `Map<String, Object>`, every endpoint would invent its own field names. A **DTO** (Data Transfer Object) is a **contract form**: both sides agree on shape, types, and constraints.

Analogy: airport boarding passes. The airline and the gate agent share one standardized ticket layout — not a free-form essay about your travel plans.

### 2. THE ARCHITECTURAL COMPONENT

This project uses **Java `record` types** inside `ApiDtos` (immutable, concise, Jackson-friendly) plus:

- **`@JsonInclude(NON_NULL)`** on some responses so optional fields disappear when empty
- **Bean Validation annotations** on inbound records (`@NotBlank`, `@Size`, `@Min`, `@Max`)

**Why records over mutable POJOs?** Less boilerplate, accidental mutation is harder, and they map cleanly to JSON for request/response boundaries.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
JSON body  ──Jackson──►  ApiDtos.* record  ──@Valid──►  Controller
                                                              │
Entity / RagQueryResult  ──mapper methods──►  ApiDtos.* response  ──Jackson──► JSON
```

Important DTOs:

| Record | Direction | Purpose |
|--------|-----------|---------|
| `ThreadCreate` / `ThreadUpdate` | In | Create/rename chats |
| `ThreadResponse` | Out | Thread list/detail |
| `MessageCreate` | In | User question + RAG options |
| `MessageCreateResponse` | Out | Persisted messages + answer + contexts + traces |
| `DocumentResponse` / `DocumentsListResponse` | Out | Upload registry |
| `UploadResponse` | Out | Ingest status (`indexed`, `duplicate`, …) |
| `HealthResponse` | Out | Aggregate health |

`MessageCreate` is the most important inbound contract for RAG:

- `content` — required question text
- `topK` — retrieval depth (1–50)
- `useHistory` — whether prior messages are prepended
- `documentIds` — optional filter to specific uploaded docs (max 50)

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/dto/ApiDtos.java` | `ThreadCreate` ~L15–21, `ThreadUpdate` ~L23, `MessageCreate` ~L30–34, `MessageCreateResponse` ~L36–43, `Document*` ~L45–60, `UploadResponse` ~L66–72, `HealthResponse` ~L62–64 |

---

## 1.3 Request validation — rejecting bad input at the door

### 1. THE "WHY" (THE CONCEPT)

Validation is a **bouncer**. You do not want a 10,000-character thread title or a negative `top_k` to reach the RAG engine and waste Gemini tokens / DB writes.

Analogy: a restaurant kitchen will not cook an order that says “−3 steaks.” The waiter (controller + validation) catches it before the chef (service) starts work.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Role |
|---------|------|
| **`spring-boot-starter-validation`** | Brings Hibernate Validator (Jakarta Bean Validation) |
| Annotations | `@Valid`, `@NotBlank`, `@Size`, `@Min`, `@Max` |

**Why this over hand-rolled `if` statements everywhere?** Declarative rules live next to the DTO fields, stay consistent across endpoints, and produce a single exception type (`MethodArgumentNotValidException`) that the global handler can format.

Manual validation still exists where Bean Validation does not fit naturally (multipart filename/extension checks in `DocumentController.validateUpload`).

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
POST /threads  with body { "title": "" }
        │
        ▼
@Valid ThreadCreate  →  @Size / blank handling
        │
        ├─ OK  → controller continues
        └─ FAIL → MethodArgumentNotValidException
                      │
                      ▼
              GlobalExceptionHandler.handleValidation
                      │
                      ▼
              HTTP 400  {"detail":"title: must not be blank"}
```

Two validation tracks:

1. **Declarative** — `@Valid` on `ThreadCreate`, `ThreadUpdate`, `MessageCreate`
2. **Imperative** — `DocumentController.validateUpload` (extension allow-list from `AppProperties`), file empty/oversize checks, ownership checks

### 4. CODEBASE MAPPING

| File | What |
|------|------|
| `ApiDtos.java` | Constraints on inbound records (~L15–34) |
| `ThreadController.java` | `@Valid` on create/update/message methods |
| `DocumentController.java` | `validateUpload` ~L159–176 |
| `pom.xml` | `spring-boot-starter-validation` dependency |
| `application.properties` | Multipart size limits ~L12–14 |

---

## 1.4 Errors & HTTP status codes — speaking a clear protocol

### 1. THE "WHY" (THE CONCEPT)

HTTP status codes are a **shared traffic-light language**:

- **2xx** — success (green)
- **4xx** — *your* request is wrong (yellow: fix client)
- **5xx** — *our* server failed (red: ops / bug)

Analogy: a vending machine that always says “OK” even when it eats your coin is useless. Precise codes let the frontend show “sign in again” vs “try later” vs “file too big.”

### 2. THE ARCHITECTURAL COMPONENT

| Piece | Role |
|-------|------|
| **`ApiException`** | Domain exception carrying an `HttpStatus` + message |
| **`GlobalExceptionHandler`** (`@RestControllerAdvice`) | Central mapper → `{"detail": "..."}` (FastAPI parity) |
| **`JwtAuthFilter`** | Auth failures write JSON **directly** (bypass advice) |

Uniform error body (matches the Python backend):

```json
{"detail": "human-readable message"}
```

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
Service / Controller throws ApiException(status, message)
        │
        ▼
GlobalExceptionHandler.handleApi
        │
        ▼
ResponseEntity.status(status).body({"detail": message})
```

**Status map used in this codebase:**

| Status | Meaning in this API | Typical source |
|--------|---------------------|----------------|
| **200** | OK | Lists, message send, successful upload response body |
| **201** | Created | `POST /threads` |
| **204** | No Content | Deletes (thread, document, account) |
| **400** | Bad Request | Validation, bad upload, illegal RAG args |
| **401** | Unauthorized | Missing/invalid JWT |
| **403** | Forbidden | Account delete when auth is disabled |
| **404** | Not Found | Thread/document not owned by caller |
| **429** | Too Many Requests | Rate limiter |
| **500** | Internal Error | Unexpected failures |
| **503** | Service Unavailable | DB down; missing Supabase config during JWT verify |

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/exception/ApiException.java` | L5–15 |
| `spring-ai-backend/src/main/java/com/llmops/exception/GlobalExceptionHandler.java` | `handleApi` ~L17–20, `handleValidation` ~L22–29, DB ~L31–40, generic ~L42–46 |
| Controllers | Throw `new ApiException(HttpStatus.…, "…")` throughout |

---

## 1.5 `CurrentUser` — reading who is calling

### 1. THE "WHY" (THE CONCEPT)

After security succeeds, every protected controller needs the **same** authenticated user object. Passing `UserEntity` through method parameters from the filter is messy. Instead, the filter stores the user in a **thread-local security context**, and controllers pull it on demand.

Analogy: after showing your badge at the lobby, every floor’s door reader already knows who you are — you do not re-present your passport at each desk.

### 2. THE ARCHITECTURAL COMPONENT

- **`SecurityContextHolder`** (Spring Security) — thread-bound authentication
- **`CurrentUser.require()`** — tiny util that unwraps `UserEntity` or fails loudly

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
JwtAuthFilter sets Authentication(principal=UserEntity)
        │
        ▼
Controller calls CurrentUser.require()
        │
        ▼
Returns UserEntity  →  user.getId() used for ownership + RAG collection name
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/util/CurrentUser.java` | `require()` ~L10–16 |

---

## 1.6 Rate limiting — protecting expensive endpoints

### 1. THE "WHY" (THE CONCEPT)

Chat and upload endpoints burn real money (Gemini embeddings/LLM) and CPU (PDF parsing, ONNX rerank). Without limits, one buggy client or abuse script can exhaust quotas.

Analogy: a theme-park ride that only lets 30 people per minute through the gate — not because it hates guests, but because the roller coaster cannot safely launch faster.

### 2. THE ARCHITECTURAL COMPONENT

Custom **`RateLimitConfig`** implementing `WebMvcConfigurer` + `HandlerInterceptor` (mirrors FastAPI **slowapi** limits):

- **30 requests / minute** — `POST …/threads/{id}/messages`
- **5 requests / minute** — `POST …/documents/upload`

Keyed by client IP (`X-Forwarded-For` first hop, else remote address). In-memory sliding 60-second windows (`ConcurrentHashMap` + `Deque`).

**Why not Redis-backed limits yet?** Fine for a single-instance resume/demo API. Multi-instance production would share counters in Redis; the *interface* (interceptor throwing `429`) would stay the same.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
POST /documents/upload
        │
        ▼
RateLimitConfig interceptor preHandle
        │
        ├─ prune timestamps older than 60s
        ├─ if size >= limit → ApiException(429)
        └─ else record now → continue to DocumentController
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/config/RateLimitConfig.java` | Interceptor ~L23–45, `allow` ~L47–61, `clientKey` ~L63–70 |

---

# Chapter 2: The Security Wall

This chapter explains how unauthenticated traffic is stopped, how Supabase JWTs are verified with **Nimbus JOSE**, and how a verified token becomes a real `UserEntity` in PostgreSQL.

---

## 2.1 Spring Security filter chain — the castle gate

### 1. THE "WHY" (THE CONCEPT)

A REST API is a castle. You do not want every room to invent its own lock. You want **one gate** that every visitor must pass: some doors are public (health), most require credentials, and sessions should not be sticky cookies for a SPA + JWT design.

Analogy: airport security. Everyone walks the same checkpoint. After that, boarding passes decide which gate — but the checkpoint itself is centralized.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Why chosen |
|---------|------------|
| **`spring-boot-starter-security`** | Industry-standard filter chain, CSRF/session/CORS hooks |
| **Stateless sessions** | SPA + Bearer JWT; no server session cookie store |
| **CSRF disabled** | Correct for pure Bearer-token APIs (CSRF targets cookie sessions) |

**Why not “check Authorization in every controller”?** One missed endpoint = a security hole. The filter chain is fail-closed: `anyRequest().authenticated()`.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
HTTP Request
        │
        ▼
SecurityFilterChain
  ├─ CSRF off
  ├─ CORS (* patterns, credentials true)
  ├─ SessionCreationPolicy.STATELESS
  ├─ authorizeHttpRequests:
  │     permit: /, /health, /actuator/**, /v3/api-docs/**, /swagger-ui/**, OPTIONS /**
  │     else: authenticated
  └─ JwtAuthFilter BEFORE UsernamePasswordAuthenticationFilter
```

Public paths are intentionally small. Note: `/docs` redirect is **not** in `permitAll` (Swagger UI paths are). Health remains public so load balancers and Docker healthchecks work without a token.

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/security/SecurityConfig.java` | Filter chain ~L25–38, CORS ~L41–51 |
| `pom.xml` | `spring-boot-starter-security` |

---

## 2.2 `JwtAuthFilter` — intercepting every protected request

### 1. THE "WHY" (THE CONCEPT)

A **filter** runs *before* the controller. That is where you establish identity so controllers can assume “someone is logged in.”

Analogy: the hotel front desk issues a room key (SecurityContext) before elevators will move. Controllers are the elevators — they only check that you *have* a key (`CurrentUser.require()`), not how it was minted.

### 2. THE ARCHITECTURAL COMPONENT

- Extends **`OncePerRequestFilter`** (guarantees single execution per request)
- Registered with **`addFilterBefore(..., UsernamePasswordAuthenticationFilter.class)`**
- On auth failure: writes JSON itself (status from `ApiException`) and **does not** call `filterChain.doFilter`

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
doFilterInternal(request, response, chain)
        │
        ├─ isPublic(path)?  → chain.doFilter (no auth)
        │
        └─ else:
              authorization = request.getHeader("Authorization")
              user = userService.resolveCurrentUser(authorization)
              SecurityContext ← UsernamePasswordAuthenticationToken(user, null, ROLE_USER)
              chain.doFilter(...)
           catch ApiException:
              response.status = ex.status
              body = {"detail":"..."}
```

When `AUTH_REQUIRED` is effectively off, `resolveCurrentUser` returns a **local default user** — the filter still installs an Authentication so `.authenticated()` succeeds.

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/security/JwtAuthFilter.java` | `doFilterInternal` ~L27–48, `isPublic` ~L51–57 |

---

## 2.3 `UserService` — turning a token into an app user

### 1. THE "WHY" (THE CONCEPT)

Supabase knows a user as a UUID `sub` claim. Your RAG system knows a user as a row in `users` with documents and Chroma collection `user_{appUuid}`. **`UserService` is the bridge** between identity providers and your domain model.

Analogy: a university accepts national ID cards at enrollment, then issues a student ID used for library cards, dorm keys, and LMS logins. Internally everything keys off the student ID.

### 2. THE ARCHITECTURAL COMPONENT

- **`AppProperties.authEnabled()`** — auth is on only if `AUTH_REQUIRED=true` **and** at least one of `SUPABASE_URL` / `SUPABASE_JWT_SECRET` is set
- **`UserRepository`** — find-or-create by email / Supabase id
- Placeholder password hash for users created via Supabase (password login is not this API’s job)

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
resolveCurrentUser(Authorization header)
        │
        ├─ !authEnabled()
        │     → getOrCreateDefaultUser()  (DEFAULT_USER_EMAIL / first user / create)
        │
        └─ authEnabled()
              ├─ missing Bearer → 401
              ├─ jwtValidator.verify(token) → claims
              ├─ sub must be UUID
              └─ getOrCreateSupabaseUser(sub, email, displayName)
                    ├─ find by supabase_user_id → sync profile
                    ├─ else find by email → link supabase_user_id
                    └─ else insert new UserEntity
```

Downstream RAG always uses **`user.getId().toString()`** (app UUID), not the raw Supabase `sub`, for collection names and upload paths.

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/service/UserService.java` | `resolveCurrentUser` ~L29–48, default user ~L51–63, Supabase user ~L66–94 |
| `spring-ai-backend/src/main/java/com/llmops/config/AppProperties.java` | `authEnabled()` ~L106–112 |
| `application.properties` | `llmops.auth-required` ~L76, Supabase props ~L79–81 |

---

## 2.4 Nimbus JOSE + Supabase JWT validation

### 1. THE "WHY" (THE CONCEPT)

A JWT is a **tamper-evident passport**: header + claims + signature. Anyone can *read* the claims; only someone with the right key can *forge* a valid signature. Validation means:

1. Parse the token
2. Verify the signature (HMAC secret **or** public keys from JWKS)
3. Enforce claims: not expired, audience, subject, email present

Analogy: checking a concert wristband under UV light. Looking like a wristband is not enough — the UV mark proves the venue issued it.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Why |
|---------|-----|
| **Nimbus JOSE JWT 10.9.1** (`nimbus-jose-jwt`) | Battle-tested JWT/JWS/JWK stack used widely in production IdPs |
| **JWKS remote fetch** | Supports modern Supabase signing (RS256/ES256/EdDSA) via `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` |
| **HS256 fallback** | Older Supabase projects signed with the JWT secret |

**Why not `jjwt` or manual Base64 decode?** Manual decode without signature verify is a classic security footgun. Nimbus handles algorithms, key rotation via JWKS, and clock skew carefully.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
SupabaseJwtValidator.verify(token)
        │
        ▼
SignedJWT.parse(token) → read alg
        │
        ├─ HS256 → MACVerifier(SUPABASE_JWT_SECRET)
        ├─ ES256/RS256/EdDSA → JWKS processor
        └─ unknown → try JWKS, then HS256
        │
        ▼
validateCommon(claims)
  ├─ exp not past
  ├─ sub present
  ├─ aud ≈ "authenticated"
  └─ email present
        │
        ▼
JWTClaimsSet returned to UserService
```

Missing secret/URL configuration yields **503** (misconfigured server). Bad/expired tokens yield **401**.

Display name is taken from `user_metadata.display_name` or `full_name` when present.

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/java/com/llmops/security/SupabaseJwtValidator.java` | `verify` ~L35–57, HS256 ~L59–80, JWKS ~L82–125, `validateCommon` ~L127–149, display name ~L152–164 |
| `pom.xml` | Nimbus version property + dependency |

---

## 2.5 Account deletion — security-aware cleanup

### 1. THE "WHY"

Deleting an account is irreversible and must only work when real Supabase identity is in play (not the shared local default user).

### 2–4. Component, lifecycle, mapping

`AccountController` → `AccountService.deleteAccount`:

- Rejects if auth disabled (**403**)
- Rejects if user has no `supabaseUserId` (**400**)
- Purges vector store, deletes uploaded files, removes DB rows

| File | Role |
|------|------|
| `controller/AccountController.java` | HTTP entry |
| `service/AccountService.java` | Orchestrates purge |

---

# Chapter 3: Enterprise Data Discipline

This chapter covers PostgreSQL as the **system of record** for users, chats, and document registry — and why schema changes go through Flyway, not Hibernate auto-magic.

---

## 3.1 PostgreSQL as the application database

### 1. THE "WHY" (THE CONCEPT)

RAG needs two kinds of memory:

1. **Structured facts** — “User A owns Thread X with messages Y” → relational DB
2. **Semantic memory** — “which paragraphs mean something like this question?” → vector store

Analogy: a library keeps a **membership & checkout database** (who borrowed what) separate from the **shelving system** that organizes books by topic. Mixing them poorly creates chaos.

This project stores:

| In PostgreSQL | In Chroma / SimpleVectorStore |
|---------------|-------------------------------|
| Users, threads, messages | Chunk text + embeddings |
| Document registry (filename, path, chunk_count, metadata JSON) | Per-chunk retrieval metadata |
| Message `contexts` JSONB (citations returned to UI) | — |

**Not used:** pgvector. Vectors are intentionally outside Postgres (Chroma HTTP or file-backed SimpleVectorStore), matching the Python backend’s Chroma design.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Role |
|---------|------|
| **`postgresql` JDBC driver** | Talk to Postgres |
| **`spring-boot-starter-data-jpa`** | Hibernate ORM + Spring Data repositories |
| **`DatabaseConfig`** | Auto-inject `sslmode` for Neon/Supabase hosts |
| **`DotenvLoader` + `normalizeDatabaseUrlEnv`** | Accept Python-style `postgresql+asyncpg://` URLs from shared `.env` |

**Why Postgres over SQLite for this project?** Concurrent multi-user chats, JSONB for flexible metadata, and parity with the FastAPI deployment (often Neon/Supabase Postgres).

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
.env DATABASE_URL=postgresql+asyncpg://user:pass@host/db
        │
DotenvLoader.load()  (before Spring starts)
        │
SpringAiBackendApplication.normalizeDatabaseUrlEnv()
  → jdbc:postgresql://host/db + username/password system properties
        │
DatabaseConfig.dataSource()
  → if host looks like neon.tech / supabase.* → append sslmode
        │
HikariCP pool → Hibernate Session → Repositories
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `SpringAiBackendApplication.java` | `main` ~L22–26, `normalizeDatabaseUrlEnv` ~L32–96 |
| `config/DatabaseConfig.java` | DataSource bean ~L18–28, SSL ~L31–58 |
| `util/DotenvLoader.java` | Loads repo `.env` |
| `application.properties` | Datasource ~L16–19 |

---

## 3.2 Flyway — version control for database blueprints

### 1. THE "WHY" (THE CONCEPT)

**Flyway is Git for your database schema.**

Without migrations, every developer’s database drifts: one machine has an extra column, staging is missing an index, production explodes on deploy. Flyway stores ordered SQL scripts (`V1__…`, `V2__…`) and applies only what has not yet run, recording history in `flyway_schema_history`.

Analogy: renovating a house. You do not let each contractor redraw the blueprint from scratch (`ddl-auto=update`). You keep numbered renovation permits (migrations) so every house ends up identical.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Why |
|---------|-----|
| **`flyway-core`** + **`flyway-database-postgresql`** | First-class Postgres migrations integrated with Spring Boot |
| **`spring.jpa.hibernate.ddl-auto=validate`** | Hibernate **checks** entities match the DB; it never invents tables |
| **`baseline-on-migrate=true`** | Existing FastAPI/Alembic databases can be adopted without replaying history blindly |

**Why not `ddl-auto=update`?** Convenient for demos, dangerous for production: silent column renames, no reviewable SQL, no rollback story. Validate + Flyway is the enterprise default.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
App starts
        │
Flyway scans classpath:db/migration
        │
Compares scripts vs flyway_schema_history
        │
Applies pending (here: V1__init_schema.sql if needed)
        │
Hibernate validate mode
        │
Entity mappings must match live tables or startup FAILS FAST
```

**V1 schema tables:**

1. **`users`** — id, email, hashed_password, display_name, supabase_user_id, …
2. **`threads`** — chat sessions owned by a user
3. **`messages`** — roles + content + contexts JSONB
4. **`documents`** — upload registry + `chroma_collection` name + metadata JSONB

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `spring-ai-backend/src/main/resources/db/migration/V1__init_schema.sql` | Full schema L1–48 |
| `application.properties` | Flyway + JPA ~L21–28 |
| `pom.xml` | Flyway dependencies |

---

## 3.3 JPA entities & repositories — objects over SQL

### 1. THE "WHY" (THE CONCEPT)

Writing raw SQL for every CRUD path is error-prone. **JPA entities** map tables to classes; **Spring Data repositories** generate query methods from method names (`findByOwnerIdAndFilename`).

Analogy: a bilingual translator. You speak Java; Hibernate speaks SQL. Repositories are phrasebooks for common sentences.

### 2. THE ARCHITECTURAL COMPONENT

- **`@Entity` / `@Table` / `@ManyToOne` / `@OneToMany`**
- **`@JdbcTypeCode(SqlTypes.JSON)`** for JSONB (`contexts`, `document_metadata`)
- **`@EntityGraph`** on `DocumentRepository.findAll()` so backfill loads owners without N+1 queries
- **`spring.jpa.open-in-view=false`** — prevents lazy-loading surprises during JSON serialization (forces explicit fetching)

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
Controller
  → repository.findByIdAndOwnerId(id, userId)
  → Optional<Entity>
  → mutate fields
  → repository.save(entity)
  → Hibernate flush → SQL INSERT/UPDATE
```

Ownership pattern used everywhere:

```java
findByIdAndOwnerId(...)  // 404 if wrong user — IDOR protection
```

### 4. CODEBASE MAPPING

| Entity / Repo | Path |
|---------------|------|
| `UserEntity` | `entity/UserEntity.java` |
| `ThreadEntity` | `entity/ThreadEntity.java` |
| `MessageEntity` | `entity/MessageEntity.java` (`contexts` JSON ~L42–44) |
| `DocumentEntity` | `entity/DocumentEntity.java` (`documentMetadata` JSON ~L44–46) |
| `UserRepository` | `repository/UserRepository.java` |
| `ThreadRepository` | `repository/ThreadRepository.java` |
| `MessageRepository` | `repository/MessageRepository.java` |
| `DocumentRepository` | `repository/DocumentRepository.java` |

---

# Chapter 4: The Ingestion & Chunking Pipeline

This chapter follows a file from multipart upload all the way to embedded chunks in Chroma (or SimpleVectorStore), plus the Postgres registry row.

---

## 4.1 Upload endpoint — accepting files safely

### 1. THE "WHY" (THE CONCEPT)

Uploads are dangerous: huge files, wrong types, path traversal filenames, duplicate content. The upload controller is a **customs checkpoint** before the expensive indexing pipeline.

Analogy: airport luggage screening — size limits, prohibited items list, then the bag is tagged and sent to the correct conveyor (user upload directory).

### 2. THE ARCHITECTURAL COMPONENT

- **Spring Multipart** (`spring.servlet.multipart.*`) — max ~20MB by default (`MAX_UPLOAD_BYTES`)
- **Allow-list extensions** — `.pdf`, `.txt`, `.md` from `AppProperties`
- **Rate limit** — 5 uploads / minute / IP
- **Per-user directories** — `uploadDir/{userId}/filename`

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
POST /documents/upload  (multipart: file, optional force)
        │
JwtAuthFilter → CurrentUser.require()
        │
RateLimitConfig (5/min)
        │
DocumentController.upload
  1. validateUpload (extension / blank name)
  2. transferTo(userUploadPath)
  3. size checks (empty / max)
  4. ragEngine.ingestFile(path, userId, force)
  5. if duplicate → delete saved file, return UploadResponse
  6. else upsert DocumentEntity (Postgres) with metadata + chunk_count
        │
JSON UploadResponse { status, id, filename, chunks_added, ... }
```

Statuses you will see: `indexed`, `reindexed`, `unchanged`, `duplicate`.

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `DocumentController.java` | `upload` ~L55–136, `validateUpload` ~L159–176 |
| `RateLimitConfig.java` | Upload branch ~L38–39 |
| `application.properties` | Multipart + `llmops.max-upload-bytes` / extensions |

---

## 4.2 Content hashing & deduplication

### 1. THE "WHY" (THE CONCEPT)

Re-uploading the same PDF should not double your embedding bill. A **content hash** (SHA-256 of file bytes) is a fingerprint of the bytes, independent of filename.

Analogy: two photocopies of the same passport photo — different paper titles, same image fingerprint.

### 2. THE ARCHITECTURAL COMPONENT

`DocumentLoader.computeContentHash` + catalog signature maps inside `RagEngineService.indexSignature` (built from the in-memory/on-disk chunk catalog).

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
ingestFile
  hash = SHA-256(file)
  signature = { filename → hash, hash → filenames } from catalog
        │
        ├─ same filename + same hash → status "unchanged" (skip)
        ├─ same hash under other name → status "duplicate" (unless force)
        └─ else proceed to IngestionPipeline
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `DocumentLoader.java` | `computeContentHash` ~L31–43 |
| `RagEngineService.java` | `ingestFile` ~L71–138, `indexSignature` ~L373–391 |
| `IngestResult.java` | Result record fields |

---

## 4.3 Document loading — PDF, TXT, Markdown

### 1. THE "WHY" (THE CONCEPT)

Raw files are not RAG-ready. You must extract **text pages** with enough structure (page numbers, markdown headings) so citations can say “page 3, section Hiring.”

Analogy: scanning a book into a searchable e-reader — preserving page breaks matters for “go to page 12.”

### 2. THE ARCHITECTURAL COMPONENT

| Tool | Role |
|------|------|
| **Apache PDFBox** (via Spring AI PDF stack) | Primary PDF text extraction, sorted by position |
| **`spring-ai-pdf-document-reader`** (`PagePdfDocumentReader`) | Fallback PDF reader |
| Custom markdown splitter | Split on `# ` headings into sections |

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
DocumentLoader.load(path, contentHash)
        │
switch extension
  .pdf → loadPdf (PDFBox → else Spring reader) → List<LoadedPage>
  .txt → single LoadedPage
  .md  → pages per heading
        │
LoadedDocument(pages, rawText, fileName, contentHash, ...)
        │
toSpringDocuments → List<Spring AI Document> with page_label / section_title metadata
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `ingestion/DocumentLoader.java` | `load` ~L45–83, PDF ~L101–141, text/md ~L148–193 |
| `ingestion/LoadedDocument.java` | Aggregate + counts |
| `ingestion/LoadedPage.java` | Page record |

---

## 4.4 Validation, metadata, sentence chunking, enrichment

### 1. THE "WHY" (THE CONCEPT)

Four consecutive quality gates turn raw pages into retrieval-ready chunks:

1. **Validate** — reject garbage OCR / encrypted nonsense
2. **Metadata** — title, keywords, summary for routing & UI
3. **Chunk** — split into ~512-character sentence-aware windows with overlap
4. **Enrich** — stamp every chunk with `file_name`, `user_id`, `chunk_index`, keywords, …

Analogy: preparing sushi.

1. Inspect fish freshness (validate)
2. Write the menu card (metadata)
3. Slice into bite-sized pieces with slight overlap so no bite loses context (chunk)
4. Label each plate for the waiter (enrich)

Why overlap? If a sentence starts at the end of chunk 4 and finishes in chunk 5, overlap keeps meaning intact for embedding.

### 2. THE ARCHITECTURAL COMPONENT

| Class | Technique |
|-------|-----------|
| `DocumentValidator` | Heuristics: length, space ratio, ASCII letter ratio, non-ASCII ratio |
| `DocumentMetadataExtractor` | Extractive title/summary + keyword frequency (stopwords removed) |
| `SentenceTextSplitter` | Port of LlamaIndex-style sentence splitter; regex `(?<=[.!?])\s+` |
| `ChunkEnricher` | Copies parent metadata + document-level fields onto each chunk |
| Defaults | `CHUNK_SIZE=512`, `CHUNK_OVERLAP=50` |

**Why sentence boundaries over fixed every-N-characters?** Character cuts mid-sentence create embedding noise and worse citations.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
IngestionPipeline.run(path, userId, contentHash)
        │
  LoadedDocument ← loader.load
        │
  validator.validate(loaded)          // may throw
        │
  DocumentMetadata ← metadataExtractor.extract
        │
  rawDocs ← loader.toSpringDocuments
        │
  splitChunks ← SentenceTextSplitter.apply(rawDocs)
        │
  chunks ← ChunkEnricher.enrich(splitChunks, docMeta, userId)
        │
  return IngestionResult(chunks, loaded, docMeta)
```

**Still no embeddings here.** Embedding happens next in `RagEngineService.addInBatches`.

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `ingestion/IngestionPipeline.java` | `run` ~L24–46 |
| `ingestion/DocumentValidator.java` | `validate` / `looksLikeGarbage` ~L9–48 |
| `ingestion/DocumentMetadataExtractor.java` | `extract` ~L31–49 and helpers |
| `ingestion/DocumentMetadata.java` | `toMap()` for JSONB |
| `ingestion/SentenceTextSplitter.java` | `apply` ~L29–44, `splitText` ~L46–89 |
| `ingestion/ChunkEnricher.java` | `enrich` ~L15–42 |

---

## 4.5 Embedding batches & vector store write

### 1. THE "WHY" (THE CONCEPT)

Embedding APIs rate-limit. Dumping 2,000 chunks at once fails. **Batching + delay + exponential backoff** is how production systems stay polite to Gemini.

Analogy: a post office that accepts packages in trays of 16, waits a second between trays, and retries if the counter is busy — instead of dumping a truck on the counter.

### 2. THE ARCHITECTURAL COMPONENT

| Piece | Role |
|-------|------|
| **Spring AI `EmbeddingModel`** (Google GenAI embedding starter) | `gemini-embedding-001` by default |
| **`UserVectorStoreRegistry.HeldStore.add`** | `vectorStore.add(docs)` + append to local catalog |
| **Chroma** (default) | HTTP vector DB, collection `user_{uuid}` |
| **SimpleVectorStore** | File JSON fallback when Chroma down / `VECTOR_STORE_TYPE=simple` |
| Config | `EMBED_BATCH_SIZE`, retry base/max delays |

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
RagEngineService.ingestFile (after pipeline)
        │
  maybe held.deleteByFileName (re-index)
        │
  addInBatches(chunks)
        │  for each batch of N:
        │     retryWithBackoff(() -> held.add(batch))
        │     sleep embedBatchDelay
        │
  storeRegistry.save(userId)
        │  writes user_{id}.catalog.json
        │  if SimpleVectorStore → also user_{id}.json
        │
  RetrievalPipeline.invalidateUser(userId)  // BM25 cache stale
        │
DocumentController saves DocumentEntity in Postgres
```

**Persistence split reminder:**

- Disk: original file bytes
- Postgres: registry row
- Chroma/Simple: vectors + chunk text
- Catalog JSON: fast local mirror for BM25, routing, dedup

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `RagEngineService.java` | `addInBatches` ~L284–301, `retryWithBackoff` ~L307–326 |
| `UserVectorStoreRegistry.java` | `loadOrCreate` ~L130–164, `save` ~L96–110, `HeldStore.add` ~L301–304 |
| `config/VectorStoreConfig.java` | `ChromaApi` bean |
| `VectorStoreBackfill.java` | On startup, re-ingest Postgres docs missing from catalog ~L27–81 |

---

# Chapter 5: Advanced RAG Search & Math

This is the heart of the product: answering a question using **only** the user’s documents, via a multi-stage retrieval and generation pipeline.

**Mental model of a query:**

```
Question
  → Understand intent/keywords
  → Transform into multiple search queries (+ optional HyDE)
  → Route to likely documents/sections
  → Hybrid retrieve (dense vectors ⊕ sparse BM25) → RRF fuse
  → Rerank (ONNX FlashRank or lexical)
  → Compress context
  → Prompt Gemini
  → Validate faithfulness/relevance
  → Answer + citations + traces
```

---

## 5.1 Query orchestration — `RagEngineService`

### 1. THE "WHY" (THE CONCEPT)

Without an orchestrator, every controller would wire 12 services by hand. `RagEngineService` is the **conductor** of the orchestra: it does not play every instrument, but it cues them in order and packages the final recording.

### 2. THE ARCHITECTURAL COMPONENT

- Spring `@Service` with `synchronized` query/ingest methods (per-JVM safety for shared in-memory caches)
- Wraps work in **`RagTracingService.traceRagQuery`** for Phoenix
- Uses Spring AI **`ChatClient`** for final synthesis against Gemini

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
ThreadController.sendMessage
        │
RagEngineService.query(question, topK, userId, threadId, filenames)
        │
tracingService.traceRagQuery → runQuery
        │
  1. storeRegistry.get(userId)
  2. empty index → friendly empty answer
  3. queryPipeline.run → understanding, queries, routing
  4. apply filename/section filters
  5. retrievalPipeline.retrieve → scored chunks + traces
  6. generationPipeline.prepare → compressed contexts + system prompt pieces
  7. synthesizeWithRetry (ChatClient / Gemini)
  8. generationPipeline.finalize → validation + policy
  9. return RagQueryResult(answer, contexts, traces...)
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `RagEngineService.java` | `query` ~L140–159, `runQuery` ~L161–246, `synthesizeWithRetry` ~L328–351 |
| `ThreadController.java` | `sendMessage` ~L96–166 |

---

## 5.2 Query understanding, transformation, and routing

### 1. THE "WHY" (THE CONCEPT)

Users type messy natural language. Before searching, good systems:

1. **Understand** — what kind of question is this? (definition vs comparison vs summary)
2. **Transform** — rewrite into several search queries (multi-query) so one awkward phrasing does not miss relevant chunks
3. **Route** — which of *this user’s* documents are even relevant? Avoid searching the entire corpus when three PDFs dominate

Analogy: a research librarian.

1. Clarifies your intent (“you want a comparison, not a definition”)
2. Writes several catalog search phrases
3. Walks you to the right shelves first

**HyDE (Hypothetical Document Embeddings):** optionally ask the LLM to *imagine* an answer passage, then search with that passage. Sometimes semantic search matches “ideal answer language” better than the raw question. Disabled by default (`QUERY_USE_HYDE=false`) to save latency/cost.

### 2. THE ARCHITECTURAL COMPONENT

| Class | Role |
|-------|------|
| `QueryPipeline` | Feature-flagged orchestration |
| `QueryUnderstandingService` | Keywords, entities, rule-based (or optional LLM) intent |
| `QueryTransformationService` | Multi-query + optional HyDE |
| `DocumentCatalogBuilder` | Aggregate per-file metadata from chunk catalog |
| `QueryRoutingService` | Score docs; pick top N above threshold |

**Document routing score (weighted):**

\[
0.35\cdot title + 0.30\cdot keywords + 0.20\cdot filename + 0.15\cdot sections + entity\ bonuses
\]

Capped at 1.0. Defaults: min score `0.15`, max documents `3`.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
QueryPipeline.run
        │
  understanding = understand(question)
        │
  transformation = transform(question, understanding)
        │  queries = [original, keywordQuery, intentRephrase, ...(+ hyde)]
        │
  catalog = catalogBuilder.buildFromCatalog(held.catalog)
        │
  routing = route(understanding, catalog, userSelectedFilenames)
        │  → targetFilenames / targetSections / searchAll
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `query/QueryPipeline.java` | `run` ~L26–50 |
| `query/QueryUnderstandingService.java` | `understand` ~L37–55, intent rules ~L145–171 |
| `query/QueryTransformationService.java` | `transform` ~L25–60, HyDE ~L92–114 |
| `query/DocumentCatalogBuilder.java` | `buildFromCatalog` ~L21–63 |
| `query/QueryRoutingService.java` | `route` ~L27–75, `scoreDocument` ~L77–109 |
| `types/QueryIntent.java` | Intent enum |
| `types/RagTypes.java` | Trace-friendly result records |

---

## 5.3 Dense retrieval — ChromaDB vector search

### 1. THE "WHY" (THE CONCEPT)

A **vector store** is a library organized by *meaning*, not alphabetical title.

When you embed “How do I reset my password?”, the vector lands near chunks about “account recovery” even if the exact words differ. Similarity search returns nearest neighbors in that high-dimensional space.

Analogy: a perfume shop organized by scent family. You bring a sample; the clerk finds bottles with the closest aroma — not bottles whose names share letters.

**ChromaDB** (default) stores embeddings over HTTP. Each user gets collection `user_{uuid}` so User A never retrieves User B’s chunks.

**SimpleVectorStore** is the “USB drive backup”: embeddings in a local JSON file when Docker Chroma is unavailable.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Why |
|---------|-----|
| **`spring-ai-starter-vector-store-chroma`** / **`spring-ai-chroma-store`** | First-party Spring AI Chroma client (v2 HTTP API) |
| **`ChromaVectorStore.builder(...).initializeImmediately(true)`** | Resolve collection UUID before upsert (avoids racey first writes) |
| **Excluded auto-config** | Global single-collection auto-config disabled; `UserVectorStoreRegistry` owns per-user stores |
| **Google GenAI embeddings** | Same embedding model at ingest and query time (critical!) |

**Why not pgvector here?** Parity with the Python Chroma path, independent scaling of the vector service, and avoiding mixing OLTP transactions with large vector indexes in the same Postgres instance for this architecture.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
HybridRetriever.vectorRetrieve(store, query, topK, filenameFilter)
        │
  EmbeddingModel embeds the query string (inside VectorStore)
        │
  Chroma similarity search (optional filter: file_name IN (...))
        │
  Results converted to ScoredChunk with rank score 1/(i+1)
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `UserVectorStoreRegistry.java` | Chroma vs Simple ~L130–164, hydrate ~L166–203 |
| `VectorStoreConfig.java` | `ChromaApi` bean |
| `HybridRetriever.java` | `vectorRetrieve` ~L101–122 |
| `SpringAiBackendApplication.java` | Excludes Chroma auto-configuration |
| `application.properties` | Chroma host/port ~L50–54, `llmops.vector-store-type` ~L65–69 |
| `config/ChromaStartupValidator.java` | Warns if Chroma unreachable at boot |

---

## 5.4 Sparse retrieval — BM25 (not Postgres full-text)

### 1. THE "WHY" (THE CONCEPT)

Dense vectors are great at paraphrase. They can miss **exact tokens** (error codes, product SKUs, rare proper nouns). **BM25** is a classic information-retrieval formula that scores documents by term frequency, discounted by how common the term is across the corpus, and normalized by document length.

Analogy: Ctrl+F with a PhD. “Exception 0x80070005” should rank high if those tokens appear, even if embeddings drift.

**Important:** In this Spring backend, BM25 runs **in-memory over the chunk catalog**, not as PostgreSQL `tsvector` queries. Postgres stores the document *registry*; the catalog JSON / in-memory docs feed BM25.

### 2. THE ARCHITECTURAL COMPONENT

| Class | Role |
|-------|------|
| `Bm25Okapi` | Pure math (port of Python `rank-bm25`) |
| `Bm25Index` | Tokenize corpus, score, filter by metadata, top-K |
| `Bm25Cache` | Per-user cached index; invalidate on ingest/delete |

Parameters: \(k_1 = 1.5\), \(b = 0.75\).

**IDF:**

\[
\mathrm{IDF}(t)=\log\Big(1+\frac{N-df(t)+0.5}{df(t)+0.5}\Big)
\]

**Document score for query terms:**

\[
\sum_{t\in q}\mathrm{IDF}(t)\cdot\frac{tf\cdot(k_1+1)}{tf+k_1\big(1-b+b\cdot\frac{|d|}{\mathrm{avgdl}}\big)}
\]

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
HybridRetriever (hybrid enabled)
        │
  bm25Cache.getOrBuild(userId, catalogDocuments)
        │  rebuild if empty or size mismatch
        │
  bm25Index.retrieve(query, topK, filenameFilter, sectionFilter)
        │
  List<ScoredChunk> sparseHits
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `retrieval/Bm25Okapi.java` | Full class L1–65 (math at L34–49, IDF L52–64) |
| `retrieval/Bm25Index.java` | `rebuild` ~L25–37, `retrieve` ~L39–62 |
| `retrieval/Bm25Cache.java` | `getOrBuild` ~L15–26, `invalidate` ~L28–30 |
| `util/RagTextUtils.java` | Tokenization helpers |

---

## 5.5 Reciprocal Rank Fusion (RRF) — marrying two ranked lists

### 1. THE "WHY" (THE CONCEPT)

Vector scores and BM25 scores live on **different scales**. You cannot naively add “0.82 cosine” to “12.4 BM25.” **RRF ignores raw scores** and only looks at **ranks**.

Analogy: two sports judges rank athletes 1st, 2nd, 3rd… Instead of averaging incompatible scoring systems, you award points from placement: being #1 on either list is valuable; being #1 on *both* is gold.

**Formula used in code** (0-based rank `rank`, constant `k`, default 60):

\[
\mathrm{RRF}(d)=\sum_{\text{lists}}\frac{1}{k+\mathrm{rank}(d)+1}
\]

This matches the classic Cormack et al. form with **1-based** ranks: \(1/(k+r)\).

RRF is applied twice:

1. Fuse **vector list ⊕ BM25 list** for one query
2. Fuse **per-query hybrid lists** for multi-query search

### 2. THE ARCHITECTURAL COMPONENT

Pure Java utility `ReciprocalRankFusion` — no external dependency. Tunable via `HYBRID_RRF_K` (default 60) and `HYBRID_CANDIDATE_MULTIPLIER` (default 3) to expand the candidate pool before cutting to `topK`.

**Why RRF over learned score mixing?** Zero training data required, robust across corpora, standard in production hybrid search (Elasticsearch, OpenSearch, many RAG stacks).

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
vectorHits = [A, B, C]      // ranks 0,1,2
bm25Hits   = [B, D, A]      // ranks 0,1,2
        │
fuse(k=60)
  A: 1/(60+0+1) + 1/(60+2+1) = …
  B: 1/(60+1+1) + 1/(60+0+1) = …
  C: 1/(60+2+1)
  D: 1/(60+1+1)
        │
sort by fused score descending → hybrid ranking
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `retrieval/ReciprocalRankFusion.java` | `fuse` L15–32, `mergeQueryResults` L34–42 |
| `retrieval/HybridRetriever.java` | Uses RRF in `retrieve` ~L31–62 and `retrieveMultiQuery` ~L64–99 |
| `application.properties` | `llmops.hybrid-*` ~L100–102 |

---

## 5.6 Cross-encoder reranking — inference4j + ONNX FlashRank

### 1. THE "WHY" (THE CONCEPT)

Bi-encoder retrieval (embed query once, embed docs once, compare) is **fast but shallow**. A **cross-encoder** looks at *(query, passage)* **together** and scores relevance more carefully — like a human reading both side by side instead of comparing summaries.

Analogy: first a search engine returns 30 candidates in milliseconds (hybrid RRF). Then a careful editor re-reads the top candidates and reorders them (reranker).

### 2. THE ARCHITECTURAL COMPONENT

| Library | Why |
|---------|-----|
| **`inference4j-core` 0.10.0** | Run ONNX models in-process on the JVM — no Python sidecar |
| **`MiniLMSearchReranker`** | FlashRank-style ms-marco MiniLM cross-encoder |
| **Lexical fallback** | If ONNX fails to load, token-overlap heuristic keeps the pipeline alive |

Config: `RERANK_ENABLED`, `RERANK_MODEL` (logged name), `RERANK_MAX_LENGTH=512`.

**Why local ONNX over another LLM call?** Lower latency, no extra token cost, deterministic scoring, works offline once the model is cached.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
RetrievalPipeline.retrieve
        │
  candidates = hybridRetriever.retrieveMultiQuery(...)
        │
  take top rerankInputK candidates
        │
PassageReranker.rerank(query, candidates, topK)
        │
  ├─ FlashRankOnnxReranker available?
  │     lazy-load MiniLMSearchReranker.builder().build()
  │     scoreBatch(query, truncatedPassages)
  │     sort by score → topK
  └─ else lexicalRerank (overlap heuristic)
        │
  RetrievalResult(chunks, hybridTrace, rerankTrace)
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `retrieval/RetrievalPipeline.java` | `retrieve` ~L30–63 |
| `retrieval/PassageReranker.java` | `rerank` ~L25–61, lexical ~L63–77 |
| `retrieval/FlashRankOnnxReranker.java` | `rerank` ~L36–59, `getRanker` ONNX load ~L61–82, `@PreDestroy close` ~L84–96 |
| `pom.xml` | `inference4j-core` dependency |

---

## 5.7 Generation, compression, prompting, validation

### 1. THE "WHY" (THE CONCEPT)

Retrieval finds evidence. Generation must:

1. **Fit the context window** — compress/dedupe chunks
2. **Stay grounded** — prompt that forbids inventing outside documents
3. **Match intent** — summarization prompts ≠ definition prompts
4. **Self-check** — faithfulness/relevance heuristics (optional LLM judge)

Analogy: a trial lawyer (generation) only argues from admitted exhibits (retrieved chunks). A clerk (compression) removes duplicate exhibits. A second lawyer (validation) checks the closing argument actually cites the record.

### 2. THE ARCHITECTURAL COMPONENT

| Class | Role |
|-------|------|
| `ContextCompressionService` | Jaccard dedupe + extractive sentence keep within `CONTEXT_MAX_CHARS` |
| `PromptBuilder` | Base grounded template + intent-specific instructions + numbered context block |
| `GenerationPipeline` | prepare → buildPrompt → finalize |
| `ResponseValidationService` | Heuristic faithfulness/relevance; optional LLM score; `disclaimer` or `reject` policy |
| **Spring AI Google GenAI chat** | `gemini-2.5-flash` by default |

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
generationPipeline.prepare(chunks, understanding, ...)
  → compress contexts
  → choose intent instruction
        │
buildPrompt(question, contexts, instruction)
        │
ChatClient / Gemini synthesis (with retry on rate limits)
        │
generationPipeline.finalize(answer, ...)
  → validate faithfulness & relevance
  → maybe append disclaimer or replace answer
        │
RagQueryResult → ThreadController persists messages + returns JSON
```

### 4. CODEBASE MAPPING

| File | Lines |
|------|-------|
| `generation/GenerationPipeline.java` | `prepare` ~L28–50, `finalize` ~L56–80 |
| `generation/ContextCompressionService.java` | `compress` ~L23–76, `dedupe` ~L78–99 |
| `generation/PromptBuilder.java` | Template ~L14–41, `buildPrompt` ~L71–73 |
| `generation/ResponseValidationService.java` | `validate` ~L23–72, heuristics ~L90–116 |
| `application.properties` | Generation/validation knobs ~L107–114 |

---

# Chapter 6: Production Observability & Infra

This chapter covers packaging the app, wiring environment variables, and exporting traces to **Phoenix** via OpenTelemetry.

---

## 6.1 Multi-stage Docker build

### 1. THE "WHY" (THE CONCEPT)

Shipping a JDK + Maven + source code into production is like moving into an apartment with the entire construction crew still living there. A **multi-stage Docker build**:

1. **Stage A (builder):** heavy JDK image compiles the JAR
2. **Stage B (runtime):** slim JRE image copies only the JAR

Analogy: bake a cake in a full kitchen, then serve only the cake on a small plate — not the oven.

### 2. THE ARCHITECTURAL COMPONENT

| Piece | Detail |
|-------|--------|
| Base build image | `eclipse-temurin:21-jdk-alpine` |
| Base runtime image | `eclipse-temurin:21-jre-alpine` |
| Build command | `./mvnw -DskipTests package` |
| Security | Non-root user `spring` |
| Port | `8081` |
| Entrypoint | `java -jar /app/app.jar` |

**Not in the image:** Postgres, Chroma, Phoenix — those are sibling services.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
docker build
  COPY mvnw, pom, src
  RUN ./mvnw package → target/*.jar
  COPY jar into JRE image
        │
docker run -p 8081:8081  (+ env for DB, Gemini, Chroma, Supabase)
        │
JVM starts SpringAiBackendApplication
```

### 4. CODEBASE MAPPING

| File | Notes |
|------|-------|
| `spring-ai-backend/Dockerfile` | Full multi-stage definition |
| `spring-ai-backend/README.md` | Local run + Chroma `docker run` instructions |

---

## 6.2 Environment wiring (no docker-compose in-repo)

### 1. THE "WHY" (THE CONCEPT)

This monorepo shares one **`.env`** between Python FastAPI and Spring. Spring must understand Python’s URL dialects and directory layouts without forcing two conflicting config files.

Analogy: two roommates using the same bulletin board (`.env`) for Wi-Fi password and grocery list — each reads the notes in their own language.

### 2. THE ARCHITECTURAL COMPONENT

| Mechanism | Role |
|-----------|------|
| **`DotenvLoader`** | Loads `.env` from cwd / parent / repo root **before** Spring Boot starts |
| **`application.properties`** | Maps env vars → Spring / `llmops.*` properties with defaults |
| **`.env.example`** | Documented template at repo root |
| **Manual Chroma container** | Documented `docker run` (there is **no** `docker-compose.yml` in this repository) |
| **`run.sh` / `stop.sh`** | Helper scripts (Phoenix port checks, etc.) |

**Chroma (documented):**

```bash
docker run -d --name llmops-chroma -p 8100:8000 \
  -v "$(pwd)/data/chroma:/chroma/chroma" \
  ghcr.io/chroma-core/chroma:latest
```

Port **8100** on the host avoids colliding with FastAPI on **8000**. Spring listens on **8081**.

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
Repo root .env
        │
DotenvLoader.load()
  ├─ parse KEY=VALUE
  ├─ sync GEMINI_API_KEY ↔ GOOGLE_API_KEY
  └─ resolve relative DATA_DIR paths
        │
normalizeDatabaseUrlEnv()  (asyncpg → JDBC)
        │
Spring Boot binds application.properties placeholders
        │
Beans read AppProperties / DataSource / Spring AI keys
```

### 4. CODEBASE MAPPING

| File | Role |
|------|------|
| `util/DotenvLoader.java` | Env bootstrap |
| `SpringAiBackendApplication.java` | Calls loader + DB URL normalize |
| `src/main/resources/application.properties` | Full property map |
| `config/AppProperties.java` | Typed `llmops.*` record |
| `.env.example` | Human-facing template |
| `spring-ai-backend/README.md` | Chroma + run instructions |
| `run.sh` | Local process helpers |

---

## 6.3 OpenTelemetry, Micrometer Tracing, and Phoenix

### 1. THE "WHY" (THE CONCEPT)

When a RAG answer is wrong, you need a **flight recorder**: which queries were generated, which chunks were retrieved, what prompt was sent, how validation scored.

**OpenTelemetry (OTLP)** is the standard shipping protocol for traces. **Micrometer Tracing** bridges Spring’s observation API to OpenTelemetry. **Phoenix** is the UI/collector that receives those traces and displays LLM-oriented spans (via OpenInference semantic conventions).

Analogy: airport radar (collector) + air-traffic control screens (Phoenix UI). Every plane (request) broadcasts position updates (spans) over a standard radio protocol (OTLP).

### 2. THE ARCHITECTURAL COMPONENT

| Dependency | Role |
|------------|------|
| **`spring-boot-starter-actuator`** | Health + management endpoints |
| **`micrometer-tracing-bridge-otel`** | Micrometer → OpenTelemetry |
| **`opentelemetry-exporter-otlp`** | Export traces to Phoenix HTTP `/v1/traces` |
| **`PhoenixTracingConfig`** | Adds `x-project-name` header; drops noisy security/health spans |
| **`PhoenixInstrumentation`** | Optionally launches local `phoenix serve` if port closed |
| **`RagTracingService`** | Custom `rag.query` CHAIN span with OpenInference attributes |
| **`OpenInference*SpanEnricher`** | Maps Spring AI chat/embedding/vector observations → LLM/EMBEDDING/RETRIEVER kinds |

Defaults:

- Collector: `http://localhost:6006/v1/traces`
- Project: `llmops-rag-pipeline`
- Sampling probability: `1.0` (trace everything — fine for demos; tune down in huge prod)

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
App start
  RagEngineWarmup → PhoenixInstrumentation.ensureTracing
    maybeLaunchLocalPhoenix (phoenix serve on 6006)
        │
User sends chat message
        │
RagTracingService.traceRagQuery opens span kind=CHAIN
        │
Spring AI Chat/Embedding/VectorStore operations emit Observations
        │
OpenInference enrichers attach prompts, embeddings, retrieved docs
        │
Micrometer Tracing → OTel SDK → OTLP exporter
        │
POST {PHOENIX_COLLECTOR_ENDPOINT}/v1/traces
        │
Phoenix UI at http://localhost:6006  (project llmops-rag-pipeline)
```

### 4. CODEBASE MAPPING

| File | Lines / notes |
|------|----------------|
| `config/PhoenixTracingConfig.java` | Header customizer ~L18–22, skip noisy spans ~L25–45 |
| `instrumentation/PhoenixInstrumentation.java` | `ensureTracing` ~L28–53, local launch ~L67–99 |
| `instrumentation/RagTracingService.java` | `traceRagQuery` ~L50–80, validation span ~L114–127 |
| `instrumentation/openinference/OpenInferenceChatSpanEnricher.java` | Chat → LLM |
| `instrumentation/openinference/OpenInferenceEmbeddingSpanEnricher.java` | Embedding spans |
| `instrumentation/openinference/OpenInferenceVectorStoreSpanEnricher.java` | Retriever spans |
| `instrumentation/openinference/OpenInferenceAttributes.java` | Shared attribute helpers |
| `config/RagEngineWarmup.java` | Startup hook calling Phoenix ensure |
| `application.properties` | Tracing block ~L36–48, `llmops.phoenix-*` ~L57–61 |
| `pom.xml` | Actuator + micrometer-otel + otlp exporter |
| `HealthController.java` | Surfaces Phoenix status in `/health` |

---

## 6.4 What “production-shaped” means in this repo

Even as a resume/portfolio backend, the design choices deliberately mirror production discipline:

| Concern | Choice |
|---------|--------|
| Schema changes | Flyway + `ddl-auto=validate` |
| Auth | Stateless JWT via Spring Security + Nimbus |
| Secrets | Env / `.env`, not hardcoded |
| Multi-tenant data | Per-user Chroma collections + ownership queries |
| Cost control | Rate limits + embed batching + retries |
| Debuggability | Full-trace Phoenix + query traces in API responses |
| Packaging | Multi-stage Docker, non-root user |
| Graceful degradation | SimpleVectorStore + lexical rerank fallbacks |

---

# Appendix: Dependency Inventory

From `spring-ai-backend/pom.xml`:

### Platform

- Java **21**
- Spring Boot **3.5.16**
- Spring AI BOM **1.1.8**

### Spring Boot starters

- `spring-boot-starter-web`
- `spring-boot-starter-data-jpa`
- `spring-boot-starter-security`
- `spring-boot-starter-validation`
- `spring-boot-starter-actuator`
- `spring-boot-starter-test` / `spring-security-test`
- `spring-boot-devtools` (optional runtime)

### Spring AI

- `spring-ai-starter-model-google-genai`
- `spring-ai-starter-model-google-genai-embedding`
- `spring-ai-starter-vector-store-chroma`
- `spring-ai-chroma-store`
- `spring-ai-autoconfigure-vector-store-chroma`
- `spring-ai-vector-store`
- `spring-ai-advisors-vector-store`
- `spring-ai-pdf-document-reader`

### Data & migrations

- `flyway-core`
- `flyway-database-postgresql`
- `postgresql` (runtime)

### Auth, docs, ML, telemetry

- `nimbus-jose-jwt` **10.9.1**
- `springdoc-openapi-starter-webmvc-ui` **2.8.17**
- `inference4j-core` **0.10.0**
- `micrometer-tracing-bridge-otel`
- `opentelemetry-exporter-otlp`
- Lombok + configuration-processor

### External runtime services

1. **Google Gemini** — chat + embeddings  
2. **PostgreSQL** — relational system of record  
3. **ChromaDB** — vector index (or SimpleVectorStore files)  
4. **Supabase Auth** — JWT issuer (optional locally)  
5. **Phoenix** — OTLP trace UI/collector  

---

# Appendix: Config Knobs Cheat Sheet

| Env / property | Default | Effect |
|----------------|---------|--------|
| `SPRING_BACKEND_PORT` | `8081` | HTTP port |
| `AUTH_REQUIRED` | `true` | Gate JWT requirement (also needs Supabase config) |
| `VECTOR_STORE_TYPE` | `chroma` | `chroma` or `simple` |
| `CHROMA_HOST` / `CHROMA_PORT` | `localhost` / `8100` | Chroma HTTP |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `512` / `50` | Sentence splitter |
| `QUERY_PIPELINE_ENABLED` | `true` | Understand/transform/route |
| `QUERY_USE_LLM_UNDERSTANDING` | `false` | LLM JSON understanding |
| `QUERY_USE_HYDE` | `false` | HyDE extra query |
| `QUERY_MULTI_QUERY_COUNT` | `3` | Cap on expanded queries |
| `HYBRID_RETRIEVAL_ENABLED` | `true` | BM25 + RRF |
| `HYBRID_RRF_K` | `60` | RRF constant \(k\) |
| `HYBRID_CANDIDATE_MULTIPLIER` | `3` | Candidate pool expansion |
| `RERANK_ENABLED` | `true` | FlashRank / lexical |
| `GENERATION_PIPELINE_ENABLED` | `true` | Compression + intent prompts |
| `CONTEXT_COMPRESSION_ENABLED` | `true` | Dedupe + extractive shrink |
| `VALIDATION_ENABLED` | `true` | Faithfulness/relevance gates |
| `PHOENIX_TRACING_ENABLED` | `true` | OTLP export on/off |
| `PHOENIX_COLLECTOR_ENDPOINT` | `http://localhost:6006` | Trace destination |
| `PHOENIX_LAUNCH_LOCAL` | `true` | Auto `phoenix serve` if needed |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | — | LLM + embeddings |
| `DATABASE_URL` | local JDBC default | Postgres (asyncpg URLs normalized) |

---

# Suggested study path (if you are a beginner)

1. Read **Chapter 1** while clicking through Swagger at `http://localhost:8081/swagger-ui.html`.
2. Set `AUTH_REQUIRED=false`, send a request, and put a breakpoint in `JwtAuthFilter` + `CurrentUser` (**Chapter 2**).
3. Open `V1__init_schema.sql` and the four entities side-by-side (**Chapter 3**).
4. Upload a tiny `.txt` file and step through `IngestionPipeline` (**Chapter 4**).
5. Ask a question and inspect `query_trace` in the JSON response while reading RRF + BM25 (**Chapter 5**).
6. Open Phoenix and find the `rag.query` span tree (**Chapter 6**).

When something feels magical, find the **CODEBASE MAPPING** table for that section — open the file, read the method, and re-run the request. That loop is how backend intuition is built.

---

*Generated as an architectural teaching companion for the `spring-ai-backend` module in the LLMOps repository. For runtime setup commands, also see `spring-ai-backend/README.md`.*
