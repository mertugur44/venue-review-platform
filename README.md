# Tadimetre – AI-Powered Venue Review & Recommendation Platform

**Tadimetre** is a full-stack venue review and recommendation platform that combines structured venue ratings with an AI-powered recommendation assistant.

The platform allows users to evaluate places based on **taste, price, atmosphere, and location**. The AI assistant uses Semantic Search, Retrieval-Augmented Generation (RAG), and controlled tool execution to recommend and compare venues based on actual review content.

## Key Features

- Personal venue reviews with structured scoring
- Taste, price, atmosphere, and location ratings
- Venue search and filtering
- Public venue cards and detailed review pages
- Photo galleries with focal-point positioning
- AI-powered venue recommendations
- Semantic Search with vector embeddings
- Retrieval-Augmented Generation (RAG)
- Tool Calling / Function Calling
- Multi-step Agentic Workflow
- Multi-user admin and editor system
- Role-Based Access Control (RBAC)
- Draft, review, and publication workflow
- Multiple independent reviews for the same venue
- Duplicate venue detection
- Reviewer attribution
- Redis-based assistant rate limiting
- Automated migrations and CI checks
- Production deployment with hosted AI services

---

## Venue Rating Model

Each evaluation is based on four dimensions:

| Dimension | Description |
| --- | --- |
| Taste | Food and beverage quality |
| Price | Perceived value for money |
| Atmosphere | Comfort, environment, and overall experience |
| Location | Accessibility and location quality |

The final **Tadimetre Score** is calculated from these dimensions.

Each reviewer maintains an independent evaluation, allowing users to compare different perspectives on the same venue.

---

## Multi-User Review System

Tadimetre separates a **physical venue** from an individual **user evaluation**.

This allows multiple users to review the same venue without creating duplicate public venue cards.

For example:

```text
Venue: Bronzo Pizza
├── Reviewer A's evaluation
└── Reviewer B's evaluation
```

On the public interface:

- The venue appears once.
- Available reviewers can be selected directly from the venue card.
- Switching reviewers updates the score, review text, visit date, cover image, and detail page.
- Each reviewer retains an independent score.

The backend enforces one evaluation per user per venue.

---

## Duplicate Venue Detection

When a user creates a new evaluation, the system checks whether the physical venue already exists.

Venue matching normalizes:

- Case differences
- Punctuation
- Whitespace
- Turkish characters
- Address formatting
- `Mahallesi`, `Mah.` and similar address variants

Potential matches are presented to the user for confirmation, preventing unrelated branches or venues with similar names from being incorrectly combined.

---

## Authentication, RBAC, and Editorial Workflow

Tadimetre includes a multi-user administration system with two primary roles:

| Role | Permissions |
| --- | --- |
| Admin | Full venue management, editor management, moderation, approval, publishing |
| Editor | Creates and edits own evaluations and submits them for review |

The moderation workflow follows:

```text
Draft
  ↓
Pending Review
  ↓
Published
```

An editor can:

- Create an evaluation
- Save it as a draft
- Edit their own draft
- Submit it for review

An admin can:

- Review submitted evaluations
- Approve and publish evaluations
- Return evaluations to draft
- Manage editor accounts
- Deactivate or reactivate editors

The system stores creator, updater, submitter, and approver metadata to maintain an audit trail.

---

## AI Recommendation Assistant

The AI assistant recommends venues based on actual review content stored in Tadimetre.

The assistant combines:

- Vector embeddings
- pgvector similarity search
- Evidence validation
- Structured tools
- LLM-based grounded response generation

The main assistant endpoint is:

```text
POST /api/v1/assistant/chat
```

### Semantic Search

Review text is converted into embeddings and stored in PostgreSQL with **pgvector**.

The retrieval layer searches for semantically relevant review evidence rather than relying exclusively on keyword matching.

For example:

```text
"pizza yemek istiyorum"
```

can retrieve a relevant pizza venue even when the exact wording does not appear in the stored review.

### RAG Safeguards

Recommendation results are filtered using confidence rules before being passed to the language model.

The retrieval safeguards include:

- Maximum cosine-distance threshold
- Minimum separation between the top candidates
- Evidence validation
- Private and unpublished review filtering
- Venue-level result grouping

If the available evidence is insufficient, the assistant returns an insufficient-evidence response instead of generating an unsupported recommendation.

---

## Tool Calling and Agentic Workflow

The assistant can execute structured tools:

| Tool | Purpose |
| --- | --- |
| `search_places` | Finds suitable venues |
| `get_place_details` | Retrieves detailed venue information |
| `get_review_evidence` | Retrieves grounded review evidence |
| `compare_places` | Compares distinct venues |

The assistant supports bounded multi-step tool execution.

Example request:

```text
Find two pizza places and compare them.
```

The workflow can:

1. Search for suitable venues.
2. Retrieve supporting review evidence.
3. Compare the selected venues.
4. Generate a grounded answer.

Tool execution is bounded to prevent uncontrolled agent loops.

---

## Local and Production AI Architecture

Tadimetre supports separate local and production AI configurations.

### Local Development

Local AI uses:

- `ytu-ce-cosmos/modernbert-tr-embed`
- Sentence Transformers
- Qwen2.5-0.5B-Instruct GGUF
- llama.cpp / llama-server

The local Docker environment runs the backend, PostgreSQL, pgvector, embedding indexer, frontend, and optional LLM services.

The same embedding model is used for indexing and chat retrieval.

### Production

Production uses hosted AI providers while preserving the retrieval and evidence-validation pipeline.

The production AI stack includes:

- Cloudflare Workers AI
- BGE-M3 embeddings
- Hosted Qwen-based LLM generation
- PostgreSQL + pgvector
- Redis / Valkey rate limiting

The production environment uses the same chat endpoint, pgvector retrieval, score filtering, and evidence verification as the local pipeline.

---

## Assistant Rate Limiting

The AI assistant uses Redis-compatible infrastructure for distributed rate limiting.

Default production limits:

| Limit | Value |
| --- | --- |
| Per-client request limit | 10 requests per 60 seconds |
| Global request limit | 1,000 requests per 24 hours |

When the limit is exceeded, the assistant returns HTTP `429` with `Retry-After`.

If Redis becomes unavailable, the assistant endpoint fails closed with HTTP `503`. This prevents uncontrolled requests to paid AI providers while keeping the rest of the application available.

---

## Architecture

```text
                    ┌─────────────────────┐
                    │   React Frontend    │
                    └──────────┬──────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │   FastAPI Backend   │
                    └──────────┬──────────┘
                               │
          ┌────────────────────┼────────────────────┐
          │                    │                    │
          ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│ PostgreSQL      │  │ RAG / AI Layer  │  │ Redis / Valkey  │
│ + pgvector      │  │ Embeddings + LLM│  │ Rate Limiting   │
└─────────────────┘  └─────────────────┘  └─────────────────┘
          │
          ▼
┌─────────────────┐
│ Venue / Review  │
│ Data Model      │
└─────────────────┘
```

The backend exposes public venue APIs, admin and editor APIs, moderation workflows, review management, and AI assistant endpoints.

---

## Technology Stack

| Area | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| Vector Search | pgvector |
| ORM & Migrations | SQLAlchemy, Alembic |
| AI / RAG | Embeddings, Semantic Search, RAG, LLM |
| Local Embeddings | Sentence Transformers, ModernBERT |
| Local LLM | Qwen2.5, llama.cpp |
| Production AI | Cloudflare Workers AI |
| Rate Limiting | Redis / Valkey |
| Containerization | Docker, Docker Compose |
| Testing | Pytest, browser-based validation |
| CI | GitHub Actions |
| Deployment | Render |
| Production Database | Supabase PostgreSQL |
| Photo Storage | Supabase Storage |

---

## Testing and Quality Assurance

Tadimetre includes automated backend, integration, migration, RAG, assistant, authentication, moderation, and regression tests.

Testing covers:

- Venue CRUD operations
- Authentication and authorization
- RBAC behavior
- Editor isolation
- Moderation workflow
- Duplicate venue detection
- Multi-review behavior
- Public reviewer selection
- Semantic retrieval
- Grounded AI responses
- Comparison workflows
- Rate limiting
- Redis failure behavior
- PostgreSQL migrations
- API contracts

---

## Continuous Integration

GitHub Actions validates application changes before deployment.

The CI process includes:

- Backend test execution
- PostgreSQL and pgvector integration tests
- Alembic migration validation
- Schema consistency checks

Production deployments are triggered from the `main` branch.

---

## Production Deployment

The production environment uses:

```text
GitHub
   ↓
Render
   ├── FastAPI Backend
   └── React Frontend
        ↓
Supabase PostgreSQL + pgvector
Supabase Storage
Cloudflare Workers AI
Render Key Value / Valkey
```

Production startup applies Alembic migrations before starting Uvicorn.

Database connectivity and migration execution use startup deadlines to handle infrastructure failures and maintain predictable application startup behavior.

---

## Local Development

### Requirements

- Docker Engine
- Docker Compose v2
- Git

Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Start the development environment:

```powershell
docker compose up -d --build
docker compose ps -a
```

The default local configuration uses `RAG_MODE=local`.

### Local Services

| Service | Address |
| --- | --- |
| Frontend | `http://localhost:5173` |
| Backend Health | `http://localhost:8000/health` |
| OpenAPI / Swagger | `http://localhost:8000/docs` |

---

## Running Tests

With the Docker environment running:

```powershell
docker compose exec backend python -m pytest
docker compose exec backend python -m alembic check
```

For isolated PostgreSQL integration testing:

```powershell
docker compose --env-file .env.example -p venue-mvp-check up -d --wait db
docker compose --env-file .env.example -p venue-mvp-check run --rm --no-deps --build -e RUN_POSTGRES_TESTS=1 migrate sh -ec 'python -m alembic upgrade head && python -m pytest && python -m alembic check'
docker compose --env-file .env.example -p venue-mvp-check down
```

---

## Repository Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── assistant/
│   │   ├── rag/
│   │   ├── models.py
│   │   ├── places.py
│   │   └── main.py
│   └── tests/
│
├── frontend/
│   └── src/
│
├── docs/
│   ├── architecture.md
│   ├── data-model.md
│   ├── api-contract.md
│   └── assistant-api-contract.md
│
├── compose.yaml
├── compose.dev.yaml
├── compose.production.yaml
└── .github/workflows/
```

---

## Documentation

Additional technical documentation is available in the repository:

- [Architecture and Git Workflow](docs/architecture.md)
- [Data Model](docs/data-model.md)
- [API Contract](docs/api-contract.md)
- [Assistant API Contract](docs/assistant-api-contract.md)
