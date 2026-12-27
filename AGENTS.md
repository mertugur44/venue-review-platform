# Development and verification

- Find the changed behavior, its callers and relevant tests with `rg -n`.
  Read focused source ranges and evidence sections first. Expand the investigation
  whenever dependencies, uncertainty or risk warrant it.
- Run the affected pytest cases or Node test files during development. Expand
  regression checks for shared fixtures, authorization, publication, data integrity,
  caching, migrations and API changes. Verify both sides of changed contracts.
- Before a PR, verify the full backend suite with PostgreSQL/pgvector and Redis,
  migrations, the backend image build, `npm test` and the FastAPI contract suite.
  See [.github/workflows/backend-ci.yml](.github/workflows/backend-ci.yml) for setup.
  Report failures and skips explicitly.
- Use disposable test services. Isolate environment variables, mutable state,
  files and database writes. Keep real integration boundaries where they matter.
- Reuse existing fixtures and parameterize cases with shared behavior. Add an
  abstraction only for a concrete need. Before consolidating tests, identify
  the remaining checks for each behavior, security boundary and failure path.
- Keep deterministic AI/RAG tests separate from hosted model evaluations.
  Report model quality only from actual evaluations with explicit authorization.
