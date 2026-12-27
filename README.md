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

### Turkish voice input

In Taksi Durağı, select the microphone and allow microphone access to dictate in Turkish (`tr-TR`). Select **Dinlemeyi durdur** to finish or **İptal** to discard the current dictation. The transcript is added to the editable draft. Select **Gönder** when you are ready to send it.

Voice input requires a secure context (HTTPS or localhost), microphone permission and a browser that provides `SpeechRecognition` or `webkitSpeechRecognition`. Support varies by browser, device and recognition service. Check the [browser compatibility table](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition#browser_compatibility). You can type whenever voice input is unavailable.

The browser or operating system may send microphone audio to its speech recognition provider. Processing and retention depend on that provider, and recognition may require an internet connection. Tadimetre does not record or store microphone audio or upload it to its backend. The assistant receives the text when you send the message.

### Spoken replies

Use **Dinle** to hear a reply and **Durdur** to stop it. **Otomatik oku** controls automatic playback for manually submitted dictated messages, including edited transcripts. The setting is remembered in this browser. Typed questions use manual playback. Starting the microphone, resetting the conversation or closing the assistant stops playback.

The browser's [Web Speech API](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis) prefers an installed Turkish voice, then another Turkish voice, then the browser's default for `tr-TR`. Availability depends on the device and browser. Some browsers restrict automatic speech until a user gesture. If playback fails, use **Dinle** or continue reading the chat.

A [remote voice](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesisVoice/localService) may send the reply text to the browser or operating system's speech provider. The assistant shows a notice when a local voice is unavailable. Processing and retention depend on that provider. Tadimetre adds no audio service or recording.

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

## Hosted AI Architecture

Tadimetre uses Cloudflare Workers AI for BGE-M3 embeddings and grounded answer plans. The API and indexer must use the same hosted embedding model, revision, dimensions and prompt configuration. PostgreSQL with pgvector stores the evidence index. SQL filters, public visibility and live-review verification apply before generation.

The embedding and chat compatibility base URLs end in the Cloudflare account's `/ai/v1` path. Hosted embedding settings are required for semantic retrieval. Hosted LLM settings enable generation and tool calls. Structured catalogue requests and the rest of the application can run without AI credentials in development.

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
| Frontend | React 19, TypeScript, Vite, Node.js HTTP server |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| Vector Search | pgvector |
| ORM & Migrations | SQLAlchemy, Alembic |
| AI / RAG | Embeddings, Semantic Search, RAG, LLM |
| Production AI | Cloudflare Workers AI |
| Rate Limiting | Redis / Valkey |
| Containerization | Docker, Docker Compose |
| Testing | Pytest, Node.js HTTP integration tests, browser-based validation |
| CI | GitHub Actions |
| Deployment | Render |
| Production Database | Supabase PostgreSQL |
| Photo Storage | Supabase Storage |

---

## Public rendering and search discovery

Production uses the free Render Static Site. Vite and React 19 prerender the homepage, privacy page and 404 page. React hydrates the initial markup and handles subsequent navigation. The live catalogue and venue evaluations load through FastAPI. The optional Node.js server renders live venue data per request and was evaluated locally. Admin pages use client rendering. GA4 uses consent-based manual page views and fixed analytics labels.

The sitemap queries every published evaluation. Venue URLs retain their existing numeric IDs, and canonical links omit filter context. Search results carry indexing directives. Public photos offer responsive WebP variants and editors can add descriptions in the gallery.

The static homepage includes the heading, search form and canonical in the initial HTML. The client starts the first public API request before the main JavaScript bundle and uses one combined response for venue details and reviewer data. Venue links and detail metadata load through React. Responsive WebP, WOFF2 and code splitting reduced initial asset sizes. In the local static replay, the 480-pixel versions of seven covers totalled 431,948 bytes, down 71% from the originals.

For release `a218469`, median mobile Lighthouse performance rose from 88 to 97 on the homepage and from 77 to 99 on venue 2. Mobile LCP fell by 39.6% and 52.6% respectively. The [performance report](docs/performance-verification.md) includes the baselines, 12 post-release lab runs and regressions. Real-user Core Web Vitals data remains insufficient.

Search Console accepted the sitemap and discovered eight URLs. The homepage and venue 2 were already indexed. Indexing for the other six venues remains unverified. Invalid venue URLs can return HTTP 200 under the static wildcard, leaving a soft-404 risk. The [static release record](docs/static-release-verification.md) covers the active rewrites and manual checks. The [SEO engineering report](docs/seo-implementation.md) covers the optional Node.js SSR evaluation.

## Testing and Quality Assurance

Tadimetre includes automated backend, integration, migration, RAG, assistant, authentication, moderation, and regression tests.

Run `npm ci` and `npm test` from `frontend/` with Node.js 24 or newer. The test command builds both bundles and runs the HTTP and GA4 suites. Use `npm start` to serve the production build locally with FastAPI running on port 8000. The Vite development server remains available through `npm run dev`.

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

The free Render Static Site builds from `frontend/` with `npm ci && npm run build` and publishes only `dist`. The seven scoped rewrites include the dynamic sitemap and API routes. The catch-all was removed and frontend Auto-Deploy is set to **On Commit**. See the [release and rollback procedure](docs/static-release-verification.md#release-and-rollback) for the active rules and backend-first deployment sequence.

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

Development uses the same hosted AI integration as production. The default stack starts PostgreSQL, migrations, the backend and frontend. To exercise semantic search, set the hosted embedding configuration in .env, then start the hosted indexer with `docker compose --profile hosted-indexing up -d indexer`. Configure the hosted chat settings to exercise generation. Use test credentials and test venue data for development.

The production Docker target sets APP_ENV=production and runs migrations before Uvicorn. The production Compose overlay uses the deployment database and storage configuration and enables the hosted indexer. Its database service is excluded from the default deployment profile.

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
- [Assistant quality audit](docs/assistant-quality-audit.md)
- [Retrieval evaluation](docs/rag-retrieval-evaluation.md)
- [Data Model](docs/data-model.md)
- [API Contract](docs/api-contract.md)
- [Assistant API Contract](docs/assistant-api-contract.md)
