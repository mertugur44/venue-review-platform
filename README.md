# Tadimetre – AI-Powered Venue Review & Recommendation Platform

**Tadimetre** is a full-stack venue review and recommendation platform that combines structured venue evaluations, AI-powered discovery, and multi-user editorial management.

The platform helps users discover and compare venues based on taste, price, atmosphere, and location. Its AI assistant interprets natural language requests through structured LLM planning and generates database-grounded responses using published venue reviews.

Built with React, TypeScript, FastAPI, and PostgreSQL, Tadimetre integrates hosted AI services, automated testing, technical SEO, and continuous deployment in a live production environment.

**Live Application:** [tadimetre.com](https://tadimetre.com/)

## Application Preview

### Homepage

![Tadimetre homepage](docs/screenshots/homepage.png)

### Venue Details

![Venue evaluation and rating details](docs/screenshots/venue-detail.png)

### AI Recommendation Assistant

| Venue Recommendations | Venue Comparison |
| :---: | :---: |
| <img src="docs/screenshots/ai-recommendation.png" alt="AI-powered venue recommendations" width="350"> | <img src="docs/screenshots/ai-comparison.png" alt="AI-powered venue comparison" width="350"> |

### Administration Panel

![Venue administration dashboard](docs/screenshots/admin-panel.png)

| Venue Management | Editor Management |
| :---: | :---: |
| ![Venue creation and evaluation form](docs/screenshots/venue-management.png) | ![Editor account management](docs/screenshots/editor-management.png) |

## Key Features

| Feature | Description |
| --- | --- |
| Venue Discovery | Search and filter venues by name, category, district, and rating criteria. |
| Structured Evaluations | Evaluate venues across taste, price, atmosphere, and location using a visual scoring system. |
| AI Recommendations | Discover suitable venues through natural language requests and database-grounded responses. |
| Venue Comparison | Compare venues across individual rating dimensions and overall scores. |
| Conversational Context | Support follow-up questions, contextual references, and multi-turn interactions. |
| Voice Interaction | Browser-based speech recognition and text-to-speech playback. |
| Multi-Reviewer System | Maintain independent evaluations of the same physical venue. |
| Duplicate Detection | Identify potential duplicate venues through normalized names and addresses. |
| Editorial Management | Manage venue evaluations, editor accounts, and publication workflows. |
| Photo Management | Manage venue galleries, cover images, descriptions, and focal-point positioning. |
| Security | Role-based access control, editor isolation, input validation, and assistant rate limiting. |
| SEO and Analytics | Prerendered public pages, canonical URLs, dynamic sitemap, and consent-based GA4 integration. |

## Technology Stack

| Area | Technologies |
| --- | --- |
| Frontend | React 19, TypeScript, Vite |
| Backend | Python, FastAPI, Pydantic |
| Database | PostgreSQL |
| Data Access | SQLAlchemy |
| Database Migrations | Alembic |
| Vector Storage | pgvector |
| AI and LLM | Cloudflare Workers AI, Qwen, Structured Outputs |
| Embeddings | BGE-M3 |
| Rate Limiting | Redis / Valkey |
| API Documentation | OpenAPI, Swagger UI |
| Image Storage | Supabase Storage |
| Software Testing | pytest, Node.js Test Runner, API Contract Testing |
| Web Performance | Lighthouse, PageSpeed Insights, WebP, WOFF2 |
| SEO and Analytics | Google Search Console, Google Analytics 4, JSON-LD |
| Containerization | Docker, Docker Compose |
| CI/CD | GitHub Actions |
| Cloud Deployment | Render, Supabase, Cloudflare Workers AI |

## System Architecture

```mermaid
flowchart TD
    U[Public Users] --> FE[React and TypeScript Frontend]
    A[Admins and Editors] --> FE

    FE --> API[FastAPI REST API]

    API --> VS[Venue and Review Services]
    API --> AUTH[Authentication and Authorization]
    API --> AI[AI Assistant Service]

    VS --> ORM[SQLAlchemy]
    AUTH --> ORM
    AI --> ORM

    ORM --> DB[(PostgreSQL)]
    DB --- VECTOR[pgvector]

    VS --> STORAGE[Supabase Storage]
    AI --> CACHE[Redis / Valkey]
    AI --> LLM[Cloudflare Workers AI]

    INDEX[Hosted Embedding Indexer] --> EMB[BGE-M3 Embeddings]
    EMB --> VECTOR
```

The frontend communicates with the backend through REST APIs. FastAPI handles business logic, authentication, authorization, venue management, and AI assistant requests.

PostgreSQL stores venue information, independent evaluations, user accounts, and publication metadata. SQLAlchemy manages database access, while Alembic maintains schema migrations.

The hosted embedding index supports semantic retrieval when required. Redis-compatible storage manages assistant request limits.

## Venue Evaluation and Data Model

Each venue evaluation consists of four rating dimensions:

| Dimension | Description |
| --- | --- |
| Taste | Food and beverage quality. |
| Price | Perceived value for money. |
| Atmosphere | Comfort, environment, and overall experience. |
| Location | Accessibility and location quality. |

The overall Tadimetre Score is calculated from these dimensions and displayed through a taxi-meter-inspired visual interface.

The data model separates physical venues from individual evaluations. Multiple reviewers can evaluate the same venue without creating duplicate public venue cards.

```mermaid
flowchart TD
    V[Physical Venue] --> R1[Reviewer A Evaluation]
    V --> R2[Reviewer B Evaluation]

    R1 --> S1[Independent Ratings and Review]
    R2 --> S2[Independent Ratings and Review]

    S1 --> P[Public Venue Page]
    S2 --> P

    P --> RS[Reviewer Selection]
```

The backend enforces one evaluation per reviewer per venue. Duplicate detection normalizes names, Turkish characters, punctuation, whitespace, and address variations before presenting potential matches for confirmation.

## AI Recommendation Assistant

The conversational assistant, **Taksi Duragi**, supports Turkish natural language requests for venue discovery, recommendations, rankings, comparisons, and review-based questions.

The current architecture uses single-call structured planning rather than a multi-step tool-calling agent.

The hosted LLM interprets the user's request and returns a structured JSON plan. The backend validates the plan, applies deterministic filters, resolves evidence references, and constructs the final response using published database records.

```mermaid
flowchart TD
    U[User Message] --> RL[Rate Limit Validation]
    RL --> C[Conversation Context]
    C --> D[Published Venue and Review Context]

    D --> LLM[Hosted LLM - Structured JSON Plan]
    LLM --> V[Pydantic Schema Validation]

    V -->|Valid Plan| F[Deterministic Filtering and Ranking]
    V -->|Invalid Plan| E[Bounded Retry or Error Response]

    F --> EV[Evidence ID Resolution]
    EV --> P[Publication and Data Verification]
    P --> R[Backend Response Rendering]
    R --> UI[Recommendations, Comparisons and Review Evidence]
```

### AI Engineering

| Method | Implementation |
| --- | --- |
| Single-Call Planning | Interprets the complete user request through one hosted LLM call under normal operation. |
| Structured Outputs | Uses JSON mode and backend schema validation to enforce the expected response structure. |
| Few-Shot Prompting | Provides examples to improve Turkish intent interpretation and structured planning. |
| Deterministic Execution | Applies filtering, ranking, and comparison logic in the backend. |
| Evidence Grounding | Resolves venue identifiers and sentence-level evidence references against stored reviews. |
| Multi-Turn Context | Supports follow-up questions and contextual venue references. |
| Conditional Semantic Retrieval | Uses BGE-M3 embeddings and pgvector when review content exceeds the configured context threshold. |
| Failure Handling | Applies bounded retries, request deadlines, rate limits, and controlled error responses. |

The current catalogue is small enough to provide published review content directly to the model. Vector retrieval remains available for larger review collections rather than being executed for every request.

The backend constructs final factual responses from database records instead of relying on unrestricted model-generated descriptions.

### AI Evaluation

The assistant was evaluated using a frozen holdout dataset, repeated hosted-model tests, deterministic regression cases, and production smoke tests.

Evaluation scenarios include:

- Natural language intent interpretation
- Positive and negative filtering conditions
- Venue ranking and comparison
- Review evidence selection
- Follow-up questions and contextual references
- Unsupported requests and controlled failures

The selected configuration passed **48 out of 48 evaluations** across two runs of a fixed 24-question holdout dataset using a real hosted model in an isolated evaluation environment.

This result represents the defined evaluation dataset, not a guarantee of accuracy across all production requests.

## Authentication and Editorial Workflow

Tadimetre implements role-based access control with two primary administrative roles.

| Role | Permissions |
| --- | --- |
| Admin | Manage venues, evaluations, editor accounts, moderation, approval, and publication. |
| Editor | Create and edit permitted evaluations and submit them for review. |

```mermaid
flowchart LR
    D[Draft] --> S[Submitted for Review]
    S --> A[Admin Review]
    A -->|Approved| P[Published]
    A -->|Returned| D
```

Security and data integrity controls include:

- Password hashing and authenticated administrative access
- Role-based authorization and editor data isolation
- Server-side input validation
- Publication status enforcement
- Duplicate venue detection
- Creator, updater, submitter, and approver attribution
- Assistant rate limiting through Redis / Valkey
- Controlled handling of infrastructure and model failures

Only published evaluations are exposed through public venue discovery and assistant responses.

## Technical SEO and Web Performance

The production frontend uses Vite and React prerendering for the homepage, privacy page, and 404 page. React hydrates the initial markup and handles subsequent navigation, while live venue information is retrieved through FastAPI.

An optional Node.js server supports request-time rendering and has been evaluated locally. Production currently uses Render Static Site hosting.

### SEO Implementation

- Prerendered public page content
- Dynamic XML sitemap based on published evaluations
- Robots.txt and indexing directives
- Canonical URLs
- Structured metadata and JSON-LD
- Search engine discovery through Google Search Console
- Consent-based Google Analytics 4 integration
- Administrative page indexing restrictions

Google Search Console accepted the sitemap and discovered eight URLs. Indexing of all discovered venue pages has not yet been verified.

Invalid venue URLs may return HTTP 200 under the static routing configuration, leaving a potential soft-404 risk.

### Performance Optimization

| Technique | Purpose |
| --- | --- |
| Responsive WebP Images | Reduce image sizes across different screen resolutions. |
| Resource Preloading | Prioritize critical visual assets. |
| WOFF2 Font Optimization | Reduce font transfer sizes. |
| Code Splitting | Defer assistant-related JavaScript and CSS. |
| Parallel API Fetching | Start catalogue requests earlier in the loading process. |
| API Consolidation | Retrieve venue details and reviewer information through a combined response. |
| Layout Stability | Reserve image dimensions to reduce layout shifts. |
| HTTP Caching | Use ETag-based validation and conditional requests. |

## Testing and Quality Assurance

The project includes automated tests covering backend services, frontend behavior, API contracts, database integrity, security, and AI assistant logic.

| Testing Area | Coverage |
| --- | --- |
| Unit Testing | Business logic, validation, filtering, and response construction. |
| Integration Testing | PostgreSQL, pgvector, Redis, and backend service interactions. |
| API Contract Testing | Request and response compatibility between frontend and backend. |
| Security Testing | Authentication, authorization, editor isolation, and rate limiting. |
| AI Regression Testing | Structured planning, evidence grounding, comparisons, and error handling. |
| Database Testing | Migration validation, transaction rollback, and test isolation. |
| Fault Injection | Controlled infrastructure failures and recovery behavior. |
| Frontend Testing | Production builds, HTTP behavior, and GA4 consent management. |
| Randomized Testing | Test order independence and shared-state detection. |

The latest full regression suite includes **293 backend tests, 30 frontend tests, and 3 API contract tests**.

Database isolation improvements ensure that full regression runs do not leave newly created venue records in the test database.

## Testing and Performance Results

| Metric | Verified Result |
| --- | --- |
| Automated Regression Tests | 326/326 passed |
| Python Code Coverage | 93.97% line / 83.85% branch |
| Hosted AI Holdout Evaluation | 48/48 passed across two runs |
| Mobile Lighthouse Performance | Homepage: 88 → 97 / Venue detail: 77 → 99 |
| Mobile Largest Contentful Paint (LCP) | Homepage: 3.978s → 2.403s (-39.6%) / Venue detail: 4.278s → 2.026s (-52.6%) |

Performance results compare a single baseline with the median of three post-release mobile Lighthouse runs.

These are controlled lab measurements, not real-user Core Web Vitals or measured organic traffic growth. Detailed measurement conditions, additional results, and observed regressions are available in the performance verification report.

The automated regression suite and hosted AI evaluation are separate test activities. Passing the regression suite does not independently establish live model accuracy.

## CI/CD and Production Deployment

GitHub Actions provides automated quality gates for backend tests, frontend builds, database migrations, API contracts, and production container validation.

The application is deployed through Render, with Supabase providing PostgreSQL and image storage, and Cloudflare Workers AI providing hosted model inference.

```mermaid
flowchart TD
    G[GitHub Repository] --> CI[GitHub Actions]
    CI --> T[Automated Tests and Quality Gates]

    T --> R[Render Deployment]

    R --> FE[Render Static Site]
    R --> BE[FastAPI Backend]

    BE --> DB[(Supabase PostgreSQL and pgvector)]
    BE --> S[Supabase Storage]
    BE --> KV[Render Key Value / Valkey]
    BE --> AI[Cloudflare Workers AI]
```

Production startup applies Alembic migrations before starting the FastAPI application. Deployment configuration separates development services from hosted production infrastructure.

## Getting Started

### Prerequisites

- Git
- Docker Engine or Docker Desktop
- Docker Compose v2

### Clone the Repository

```bash
git clone https://github.com/mertugur44/venue-review-platform.git
cd venue-review-platform
```

### Configure the Environment

Copy the example environment file.

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Linux / macOS:

```bash
cp .env.example .env
```

Configure the required development credentials and environment variables in `.env`.

Hosted AI inference and embedding functionality require valid provider configuration.

### Start the Application

```bash
docker compose up -d --build
docker compose ps -a
```

| Service | Address |
| --- | --- |
| Frontend | http://localhost:5173 |
| Backend Health | http://localhost:8000/health |
| Swagger UI | http://localhost:8000/docs |

To enable hosted embedding indexing after configuring the provider credentials:

```bash
docker compose --profile hosted-indexing up -d indexer
```

### Running Tests

Backend tests and migration consistency checks:

```bash
docker compose exec backend python -m pytest
docker compose exec backend python -m alembic check
```

The default pytest command runs the default test selection. Full PostgreSQL integration and regression testing requires the corresponding isolated test configuration.

Frontend tests require Node.js 24 or newer:

```bash
cd frontend
npm ci
npm test
```

### Stop the Application

```bash
docker compose stop
```

## Repository Structure

```text
venue-review-platform/
├── backend/
│   ├── app/
│   ├── evaluation/
│   └── tests/
├── frontend/
│   └── src/
├── docs/
│   ├── screenshots/
│   └── qa-audit/
├── .github/
│   └── workflows/
├── .env.example
├── compose.yaml
├── compose.dev.yaml
├── compose.production.yaml
└── README.md
```

## Documentation

| Document | Description |
| --- | --- |
| [System Architecture](docs/architecture.md) | Application architecture and component responsibilities. |
| [Data Model](docs/data-model.md) | Database entities and relationships. |
| [API Contract](docs/api-contract.md) | REST API structure and behavior. |
| [Assistant API Contract](docs/assistant-api-contract.md) | Conversational assistant request and response contracts. |
| [AI Evaluation](backend/evaluation/v2/README.md) | Hosted-model evaluation and selection methodology. |
| [RAG Indexing Lifecycle](docs/rag-indexing-lifecycle.md) | Embedding generation and indexing lifecycle. |
| [SEO Implementation](docs/seo-implementation.md) | Technical SEO implementation and rendering evaluation. |
| [Performance Verification](docs/performance-verification.md) | Lighthouse benchmarks and web performance measurements. |
| [Production Release Verification](docs/static-release-verification.md) | Static hosting configuration and release validation. |
| [QA and CI Verification](docs/qa-audit/ci-dogrulama.md) | Automated testing and continuous integration evidence. |
| [Test Isolation](docs/qa-audit/rag-izolasyonu.md) | Database isolation and regression reliability verification. |

## Author

Mert Uğur
