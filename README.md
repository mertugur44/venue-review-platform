# Tadimetre

**Tadimetre** is a full-stack venue review and recommendation platform that combines personal venue ratings with an AI-powered recommendation assistant.

The platform allows users to evaluate places based on **taste, price, atmosphere, and location**, while an AI assistant uses semantic search, Retrieval-Augmented Generation (RAG), and controlled tool execution to recommend and compare venues based on real review evidence.

The project was designed as both a practical personal product and a technical portfolio project, with a strong focus on **AI integration, backend architecture, multi-user workflows, testing, deployment, and production reliability**.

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
- Multiple independent reviews for the same physical venue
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

The platform intentionally keeps reviews personal instead of averaging different reviewers into a single score. When multiple users review the same venue, each evaluation remains independent.

---

## Multi-User Review System

Tadimetre separates a **physical venue** from an individual **user evaluation**.

This allows multiple users to review the same venue without creating duplicate public venue cards.

For example:

```text
Venue: Bronzo Pizza
├── Mert's evaluation
└── Another editor's evaluation
```

On the public interface:

- the venue appears once,
- available reviewers can be selected directly from the venue card,
- switching reviewer updates the score, review text, visit date, cover image, and detail page,
- individual scores are never averaged.

The backend enforces one evaluation per user per venue.

---

## Duplicate Venue Detection

When a user creates a new evaluation, the system checks whether the physical venue may already exist.

Venue matching normalizes:

- case differences,
- punctuation,
- whitespace,
- Turkish characters,
- address formatting,
- `Mahallesi`, `Mah.` and similar address variants.

Potential matches are shown to the user instead of being automatically merged.

This prevents unrelated branches or venues with similar names from being incorrectly combined.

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

Editors cannot directly publish content.

An editor can:

- create an evaluation,
- save it as a draft,
- edit their own draft,
- submit it for review.

An admin can:

- review submitted evaluations,
- approve and publish them,
- return them to draft,
- manage editor accounts,
- deactivate or reactivate editors.

The system also stores creator, updater, submitter, and approver metadata to support an audit trail.

---

## AI Recommendation Assistant

The AI assistant recommends venues only from actual review content stored in Tadimetre.

The assistant combines:

- vector embeddings,
- pgvector similarity search,
- evidence validation,
- structured tools,
- LLM-based grounded response generation.

The main assistant endpoint is:

```text
POST /api/v1/assistant/chat
```

### Semantic Search

Review text is converted into embeddings and stored in PostgreSQL with **pgvector**.

The retrieval layer searches for semantically relevant review evidence rather than relying only on keyword matching.

Example:

```text
"pizza yemek istiyorum"
```

can retrieve a relevant pizza venue even when the exact wording does not appear in the stored review.

### RAG Safeguards

Recommendation results are filtered using confidence rules before being passed to the language model.

The current retrieval safeguards include:

- maximum cosine-distance threshold,
- minimum separation between the top candidates,
- evidence validation,
- private and unpublished review filtering,
- venue-level result grouping.

If the available evidence is insufficient, the assistant returns an insufficient-evidence response instead of inventing a recommendation.

---

## Tool Calling and Agentic Workflow

The assistant can execute structured tools such as:

| Tool | Purpose |
| --- | --- |
| `search_places` | Finds suitable venues |
| `get_place_details` | Retrieves detailed venue information |
| `get_review_evidence` | Retrieves grounded review evidence |
| `compare_places` | Compares distinct venues |

The assistant supports bounded multi-step tool execution.

Example:

```text
Find two pizza places and compare them.
```

The workflow can:

1. search for suitable venues,
2. retrieve supporting review evidence,
3. compare the selected venues,
4. generate a grounded answer.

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

The local Docker environment runs the backend, PostgreSQL, pgvector, embedding indexer, frontend, and optional LLM services. The current development setup uses the same embedding model for indexing and chat retrieval.

### Production

Production uses hosted AI providers while preserving the same retrieval and evidence-validation pipeline.

Current production AI includes:

- Cloudflare Workers AI
- BGE-M3 embeddings
- hosted Qwen-based LLM generation
- PostgreSQL + pgvector
- Redis / Valkey rate limiting

The production mode uses the same chat endpoint, pgvector retrieval, score filtering, and evidence verification as the local pipeline.

---

## Assistant Rate Limiting

The AI assistant uses Redis-compatible infrastructure for distributed rate limiting.

Default production limits:

- 10 requests per client per 60 seconds
- 1,000 total requests per 24 hours

When the limit is exceeded, the assistant returns HTTP `429` with `Retry-After`.

If Redis is configured but unavailable, only the assistant endpoint fails closed with HTTP `503`, preventing requests from reaching paid AI providers while keeping the rest of the application available.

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

The backend exposes public venue APIs, admin/editor APIs, moderation workflows, review management, and AI assistant endpoints.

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

Test coverage includes:

- venue CRUD operations,
- authentication and authorization,
- RBAC behavior,
- editor isolation,
- moderation workflow,
- duplicate venue detection,
- multi-review behavior,
- public reviewer selection,
- semantic retrieval,
- grounded AI responses,
- comparison workflows,
- rate limiting,
- Redis failure behavior,
- PostgreSQL migrations,
- API contracts.

The repository also uses GitHub Actions to run integration tests against PostgreSQL and pgvector and verify schema consistency.

---

## Continuous Integration

GitHub Actions is used to validate application changes before deployment.

The CI process includes:

- backend test execution,
- PostgreSQL integration tests,
- Alembic migration validation,
- schema consistency checks.

Production deployments are triggered from the `main` branch.

---

## Production Deployment

The production environment currently uses:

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

Database connectivity and migration execution use startup deadlines so infrastructure failures do not leave the service indefinitely waiting for a port bind.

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

These endpoints are also documented in the existing development setup.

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

---

## Project Goals

Tadimetre was developed to explore how a modern full-stack application can combine:

- structured domain modeling,
- multi-user authorization,
- approval workflows,
- vector databases,
- semantic retrieval,
- LLM integration,
- controlled agent workflows,
- production deployment,
- and automated testing

within a single real-world application.

The project continues to evolve as both a personal venue recommendation platform and a software engineering portfolio project.
