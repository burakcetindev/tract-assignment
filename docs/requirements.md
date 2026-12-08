# Assignment verification

The audit compares each technical requirement with the reviewable implementation. Run `./scripts/demo.sh up` for the working product and `./scripts/demo.sh test` for the automated evidence.

| Requirement | Status | Evidence and review check |
| --- | --- | --- |
| Ingest the application database | Verified locally | One repeatable-read PostgreSQL snapshot stages catalog and flags. The flag round trip and orphaned-BOM test check valid and broken source state |
| Ingest the regional labour API | Adapter verified in isolated tests | Refresh budgets, timeouts, retries, miss handling, cached fallback, and freshness are exercised by HTTP retry, rate-limit, outage, and stale-evidence tests |
| Ingest inspection CSV drops | Adapter verified in isolated tests | Replay under a new filename, late records, conflicting IDs, malformed files, and missing daily deliveries are covered by replay and history tests |
| Store data in appropriate layers | Implemented | Operational PostgreSQL, connection-local staging, persisted evidence and quarantine, and published SQLite marts. See [System design](system-design.md) |
| Provide an analytical model | Implemented | Explicit factory, supplier, toy variant, and candidate supplier grains. The full scenario reconciles against the source CSV in an independent calculation |
| Use one rerunnable transformation command | Verified | `docker compose run --rm pipeline` replaces the current UTC partition. Repeated runs assert identical supplier marts and one batch for the day |
| Check output quality | Verified | Catalog linkage, row counts, toy retail reconciliation, and catastrophic evidence loss with a configured provider gate publication. Tests confirm failed checks preserve the previous report |
| Show supplier risk | Verified | Supplier directory and detail, score, factory coverage, and the published evidence behind each factory score. A live operational flag becomes score 100 after the next batch |
| Show at-risk toys and flag exposure | Verified | Ranked, searchable and paginated toy variants, supplier-linked exposure, and separate direct and order-hold scenarios. Tests check ranking, distinct exposure counts, and pagination across reused toy IDs |
| Show changes over time | Verified for observed days | Portfolio, supplier, and exact toy-variant histories. The two-day integration test verifies a late inspection affects future observations while earlier published results remain intact |
| Put a report in the running product | Verified in the local React app | Browser workflow reads warehouse-backed reports and runs a supplier flag from PostgreSQL to publication. Integration into the original starter remains pending |
| Use Python and start with Docker Compose | Verified locally | The Python batch and services run with Docker Compose, local PostgreSQL, and a SQLite volume. The browser connects on localhost without a cloud account |
| Document design decisions and production scale | Implemented | [Decisions](considerations.md), [logical model](architecture.md), [data flow](data-flow.md), and [system design](system-design.md) capture assumptions, source contracts, and the proposed production path |

## Remaining external dependency

The private GitLab starter was unavailable in the workspace. Its exact source schemas and existing API and React integration remain unverified. The default run uses the supplied catalog. The two evidence adapters are tested independently and can be configured when their inputs are available. Without evidence, the reports show unknown scores and continue to publish exposure. When the starter is available, check its Postgres keys, labour response contract, inspection headers, and existing flag and React routes before wiring in the same marts.

## Questions to defend in the interview

- Current inputs support annual retail-value exposure. Estimating realized loss requires retailer order and price data, margins, hold duration, and reliable sourcing allocations.
- Candidate sourcing can link many toys to the same severe signal. The ranking preserves worst-case risk and uses flag count and elevated supplier share to order close cases. Coverage helps a reviewer judge how much evidence supports a change.
- History starts at the first successful publication. Measuring pre-ingestion improvement or reconstructing flags changed between runs requires historical extracts or CDC. The demo does not preload fabricated trends.
- Production load was designed for, with sample-scale execution tested. Benchmark the full join and evidence refresh backlog before committing to an operating SLA.
