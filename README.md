
# Tadimetre – AI-Powered Venue Review & Recommendation Platform

Tadimetre is a production-deployed, full-stack venue review and recommendation platform that combines personal dining experiences, structured ratings, and database-grounded AI recommendations.

The platform helps users discover and compare venues based on taste, price, atmosphere, and location. It features a Turkish-language AI assistant, a multi-user editorial management system, and a production architecture focused on reliability, security, search visibility, and performance.

**Live Demo:** [tadimetre.com](https://tadimetre.com)

## Application Preview

### Venue Discovery

![Tadimetre Homepage](docs/screenshots/homepage.png)

### Venue Details and Rating System

![Venue Details](docs/screenshots/venue-detail.png)

### AI Assistant – Taksi Durağı

<table>
  <tr>
    <th>Venue Recommendations</th>
    <th>Venue Comparison</th>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/ai-recommendation.png" alt="AI venue recommendations" width="100%"></td>
    <td width="50%"><img src="docs/screenshots/ai-comparison.png" alt="AI venue comparison" width="100%"></td>
  </tr>
</table>

### Administration Panel

![Administration Panel](docs/screenshots/admin-panel.png)

<table>
  <tr>
    <th>Venue Management</th>
    <th>Editor Management</th>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/venue-management.png" alt="Venue management" width="100%"></td>
    <td width="50%"><img src="docs/screenshots/editor-management.png" alt="Editor management" width="100%"></td>
  </tr>
</table>

## Key Features

| Feature | Description |
| --- | --- |
| Venue Discovery | Search and filter venues by category, district, rating, and keywords. |
| Structured Rating System | Evaluate taste, price, atmosphere, and location through a unified Tadimetre Score. |
| Multi-Reviewer Architecture | Maintain independent evaluations of the same physical venue without duplicate listings. |
| AI Recommendations | Interpret natural-language requests and recommend venues using published catalogue data. |
| AI Comparisons | Compare venues across individual rating dimensions and overall scores. |
| Conversational Context | Preserve relevant filters and venue selections across follow-up questions. |
| Voice Interaction | Support Turkish speech recognition and spoken replies through the Web Speech API. |
| Semantic Retrieval | Maintain vector embeddings for review indexing and large-catalogue evidence selection. |
| Editorial Management | Manage venues, reviews, photographs, editors, and publication status. |
| Access Control | Enforce admin and editor permissions through role-based access control. |
| Duplicate Detection | Identify potential duplicate venues through normalized names and addresses. |
| SEO and Performance | Improve search discoverability and loading performance through static prerendering and asset optimization. |

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, CSS |
| Backend | Python, FastAPI, Pydantic, REST API |
| Database | PostgreSQL, Supabase |
| ORM and Migrations | SQLAlchemy, Alembic |
| Vector Database | pgvector |
| Artificial Intelligence | Cloudflare Workers AI, LLM, Structured Outputs, BGE-M3 Embeddings |
| AI Techniques | Few-shot Prompting, RAG, Semantic Search, Database Grounding |
| Rate Limiting | Redis, Valkey |
| Media Storage | Supabase Storage |
| Voice Interaction | Web Speech API, Speech Recognition, Speech Synthesis |
| Testing | Pytest, Node.js Test Runner, API Contract Testing |
| DevOps | Docker, Docker Compose, GitHub Actions |
| Deployment | Render, Supabase, Cloudflare Workers AI |
| SEO and Analytics | Google Search Console, Google Analytics 4, Lighthouse |

## System Architecture

```mermaid
flowchart TD
    U[Public Users]
    E[Admins and Editors]

    U --> FE[React Frontend]
    E --> FE

    FE --> API[FastAPI REST API]

    API --> VEN[Venue and Review Services]
    API --> AUTH[Authentication and Editorial Services]
    API --> AI[AI Assistant]

    VEN --> DB[(PostgreSQL)]
    AUTH --> DB
    VEN --> STORAGE[Supabase Storage]

    AI --> CACHE[(Redis / Valkey)]
    AI --> DB
    AI --> LLM[Cloudflare Workers AI]

    INDEX[Hosted Embedding Indexer] --> EMB[BGE-M3 Embeddings]
    EMB --> VECTOR[(pgvector Index)]
    VECTOR -. Conditional Retrieval .-> AI
```

The application separates frontend presentation, backend business logic, persistence, editorial operations, and AI processing.

The production frontend is deployed as a Render Static Site, while FastAPI handles dynamic catalogue data, authentication, administration, and AI requests. PostgreSQL stores application data and vector embeddings, and Supabase Storage manages venue photographs.

## AI Recommendation Architecture

The AI assistant, **Taksi Durağı**, uses single-call structured planning rather than a multi-step agent or tool-calling loop.

The hosted LLM interprets the user's request and produces a structured JSON plan containing the requested action, filters, venue identifiers, and supporting review sentence references.

FastAPI validates this plan, applies business rules, retrieves the corresponding database records, and constructs the final response. User-facing answers are generated by the backend rather than directly by the language model.

```mermaid
flowchart TD
    Q[User Message] --> C[Conversation Context and Published Catalogue]
    C --> B{Review Text Exceeds Prompt Budget?}

    B -->|No| P[Full Published Review Context]
    B -->|Yes| V[pgvector Semantic Retrieval]

    P --> L[Hosted LLM]
    V --> L

    L --> J[Structured JSON Plan]
    J --> S[Pydantic Schema Validation]

    S --> F[Deterministic Filtering]
    F --> E[Sentence-Level Evidence Resolution]
    E --> R[Publication and Data Verification]
    R --> O[Backend-Generated Response]

    S -->|Invalid Plan| X[Controlled Retry or Error]
    E -->|Insufficient Evidence| Y[Insufficient-Evidence Response]
```

### Grounding and Reliability

- Structured JSON outputs validated through Pydantic.
- Deterministic category, district, exclusion, and rating filters.
- Sentence-level evidence resolved against published review content.
- Publication status verified before returning recommendations.
- Multi-turn context for follow-up questions and comparisons.
- Bounded retry handling for invalid plans and transient provider failures.
- Controlled HTTP 503 responses when the hosted model is unavailable.

### Semantic Search and RAG

Review embeddings are generated using BGE-M3 and stored in PostgreSQL with pgvector.

For the current small catalogue, the assistant receives the complete published review context. Vector retrieval is activated when review content exceeds the configured prompt budget, allowing relevant evidence to be selected as the catalogue grows.

This architecture preserves database grounding without introducing unnecessary retrieval steps for small catalogues.

### Voice Interaction

The assistant supports Turkish voice input and spoken responses using browser-native speech recognition and synthesis.

Voice transcripts remain editable before submission. Audio processing depends on browser support and its speech provider; Tadimetre does not record or store microphone audio on its backend.

**Assistant endpoint:** `POST /api/v1/assistant/chat`

## Venue Rating and Data Model

Each venue evaluation contains four rating dimensions:

| Dimension | Description |
| --- | --- |
| Taste | Food and beverage quality |
| Price | Perceived value for money |
| Atmosphere | Comfort and overall experience |
| Location | Accessibility and location quality |

These dimensions contribute to the overall **Tadimetre Score**, presented through a custom taxi-meter-inspired visual design.

The data model separates physical venues from individual reviewer evaluations. Multiple reviewers can evaluate the same venue independently while the public catalogue maintains a single venue listing.

The backend enforces one evaluation per reviewer per venue and uses normalized name and address matching to identify potential duplicates.

## Security and Editorial Workflow

| Role | Permissions |
| --- | --- |
| Admin | Manage venues and editors, review submissions, approve and publish evaluations. |
| Editor | Create and edit personal evaluations and submit them for approval. |

```mermaid
flowchart LR
    D[Draft] --> R[Pending Review]
    R -->|Approved| P[Published]
    R -->|Returned| D
```

The system enforces ownership and role-based permissions on the backend. Creator, updater, submitter, and approver metadata provide traceability throughout the editorial workflow.

The AI assistant uses Redis-compatible distributed rate limiting to control provider usage.

- Per-client and global request limits.
- HTTP 429 responses with Retry-After when limits are exceeded.
- Fail-closed behavior when the rate-limiting service is unavailable.
- Isolation of assistant failures from the remaining application.

## SEO and Web Performance

The public frontend uses static prerendering and React hydration to improve initial rendering while retaining dynamic catalogue functionality.

Implemented optimizations include:

- Prerendered homepage, privacy, and 404 pages.
- XML sitemap generation and canonical URLs.
- Responsive WebP images and explicit image dimensions.
- WOFF2 fonts, code splitting, and deferred assistant assets.
- Early catalogue requests and image preloading.
- Combined venue and reviewer API responses.
- HTTP caching and ETag support.
- Consent-based Google Analytics 4 integration.
- Google Search Console integration.

An optional Node.js server-rendering implementation was also evaluated locally. The active production frontend remains a Render Static Site.

Search Console has accepted the sitemap. Indexing of every discovered venue URL has not yet been independently confirmed.

## Testing and Performance

Automated quality assurance covers business logic, API contracts, authentication, authorization, database migrations, editorial workflows, AI plan validation, evidence retrieval, rate limiting, and infrastructure failure scenarios.

| Metric | Verified Result |
| --- | --- |
| Automated Regression Tests | 326/326 passed |
| Backend Code Coverage | 93.97% line / 83.85% branch |
| Test Data Isolation | Residual venue records reduced from 3 to 0 |
| Mobile Lighthouse Performance | Homepage: 88 → 97; Venue detail: 77 → 99 |
| Mobile Largest Contentful Paint | Homepage: 39.6% reduction; Venue detail: 52.6% reduction |

The current regression suite consists of 293 backend tests, 30 frontend tests, and 3 API contract tests.

### Quality Assurance Practices

- Unit, integration, regression, and API contract testing.
- Authentication, authorization, and negative testing.
- Randomized test execution and database state verification.
- Fault injection and transaction rollback validation.
- Isolated PostgreSQL, pgvector, and Redis test environments.
- Frozen holdout evaluation for hosted AI model assessment.
- Automated migration and production build validation.

Automated AI regression tests use controlled fixtures. Hosted model evaluations are conducted separately and are not represented by the regression pass rate.

Performance improvements are based on controlled mobile Lighthouse measurements. They do not represent real-user Core Web Vitals or measured organic traffic growth.

## Continuous Integration and Deployment

GitHub Actions provides automated quality checks for backend tests, frontend builds and tests, API contracts, PostgreSQL integration, and Alembic migrations.

```mermaid
flowchart LR
    G[GitHub Repository] --> CI[GitHub Actions]
    CI --> T[Automated Quality Checks]
    T --> M[Main Branch]

    M --> FE[Render Static Site]
    M --> BE[Render FastAPI Service]

    BE --> DB[(Supabase PostgreSQL)]
    BE --> ST[Supabase Storage]
    BE --> AI[Cloudflare Workers AI]
    BE --> R[(Render Key Value / Valkey)]
```

Production startup applies Alembic migrations before starting Uvicorn. Deployment configuration includes database connectivity checks and startup deadlines to handle infrastructure failures.

## Getting Started

### Prerequisites

- Git
- Docker
- Docker Compose v2

### Clone the Repository

```bash
git clone https://github.com/mertugur44/venue-review-platform.git
cd venue-review-platform
```

### Configure the Environment

```powershell
Copy-Item .env.example .env
```

For Linux or macOS:

```bash
cp .env.example .env
```

Configure the required development environment variables in `.env`.

Hosted AI credentials are required for live AI functionality. The remaining application can run without AI credentials.

### Start the Application

```bash
docker compose up -d --build
docker compose ps -a
```

| Service | URL |
| --- | --- |
| Frontend | http://localhost:5173 |
| Backend Health | http://localhost:8000/health |
| Swagger / OpenAPI | http://localhost:8000/docs |

To enable hosted embedding indexing:

```bash
docker compose --profile hosted-indexing up -d indexer
```

### Running Tests

With the Docker environment running:

```bash
docker compose exec backend python -m pytest
docker compose exec backend python -m alembic check
```

The default pytest command runs the fast development suite. For the full PostgreSQL integration suite:

```bash
docker compose --env-file .env.example -p venue-mvp-check up -d --wait db
docker compose --env-file .env.example -p venue-mvp-check run --rm --no-deps --build -e RUN_POSTGRES_TESTS=1 migrate sh -ec 'python -m alembic upgrade head && python -m pytest && python -m alembic check'
docker compose --env-file .env.example -p venue-mvp-check down
```

For frontend tests, using Node.js 24 or newer:

```bash
cd frontend
npm ci
npm test
```

### Stop the Application

```bash
docker compose down
```

## Technical Documentation

| Document | Description |
| --- | --- |
| [Architecture](docs/architecture.md) | Application architecture and component responsibilities |
| [Data Model](docs/data-model.md) | Database structure and entity relationships |
| [API Contract](docs/api-contract.md) | REST API specifications |
| [Assistant API Contract](docs/assistant-api-contract.md) | AI assistant request and response contracts |
| [Assistant Quality Audit](docs/assistant-quality-audit.md) | Assistant quality evaluation and findings |
| [Retrieval Evaluation](docs/rag-retrieval-evaluation.md) | Semantic retrieval evaluation |
| [RAG Indexing Lifecycle](docs/rag-indexing-lifecycle.md) | Embedding generation and indexing |
| [Performance Verification](docs/performance-verification.md) | Performance benchmarks and regression checks |
| [SEO Implementation](docs/seo-implementation.md) | Technical SEO implementation |
| [Static Release Verification](docs/static-release-verification.md) | Production release and rollback procedures |
| [QA Audit](docs/qa-audit/rapor.md) | Automated testing and quality assurance findings |

## Author

Mert Uğur
