# Data flow

## 1. Capture the three inputs

```mermaid
sequenceDiagram
    actor Operator
    participant Batch as Python batch
    participant WH as SQLite warehouse
    participant PG as Operational Postgres
    participant Drops as Inspection drops
    participant Labour as Regional labour API
    Operator->>Batch: docker compose run --rm pipeline
    Batch->>WH: Open WAL writer and capture UTC run date
    Batch->>PG: Stage catalog and flags in one repeatable-read snapshot
    Batch->>Batch: Check BOM references and expected coverage of toy keys
    Batch->>Drops: Read CSVs, hash bytes, normalize and validate
    Batch->>WH: Stage file receipts, accepted visit events, and quarantine
    Batch->>WH: Find due normalized addresses within refresh budget
    loop Eligible addresses when a provider is configured
        Batch->>Labour: Lookup address with timeout
        Labour-->>Batch: Evidence, no match, or retryable failure
        Batch->>WH: Update cache state and keep usable evidence on transient errors
    end
```

| Source | Cadence | Failure policy |
| --- | --- | --- |
| Operational PostgreSQL | Full consistent read per run | A missing source, orphaned BOM key, empty required catalog, or toy without a BOM blocks publication |
| Regional labour API | A successful lookup is due after 30 days, a miss after 7 days, and a transient failure on the next UTC day | Retry one short transient failure. Pause on a sustained rate limit or three consecutive failures. Preserve eligible cached evidence when a lookup fails. A definitive miss clears it |
| Inspection drops | Scan each batch. Arrival and visit dates are independent | Same file hash and same event ID replay safely. Quarantine invalid rows or malformed files. An absent drop for a given day is permitted. An unreadable directory fails the batch |

An unset regional URL skips provider lookups. The shipped drop directory starts empty. A provider version older than the cached version leaves the newer evidence in place. Regional evidence expires after 450 days. Inspection files preserve first arrival time and event time. The newest eligible visit wins per factory, with a 365-day window and a conservative same-day severity tie break.

## 2. Model and publish

1. Deduplicate expanded sourcing by finisher, toy, and candidate supplier before aggregating. A supplier scenario counts each linked toy variant once, then counts each affected finisher once for the separate order-hold scenario.
2. Combine area indicators and inspection evidence at factory grain, roll up maximum scores to suppliers, apply operational flags, and derive toy risk from linked supplier scores.
3. Replace the current UTC day's marts in the same SQLite transaction. Compare source and output counts and toy retail totals, check linkage, and require usable factory evidence when a regional provider is configured.
4. Commit successful results together. A failed gate returns a nonzero exit and rolls back both the replacement and evidence changes. Previous dates and the last committed version remain readable.

The quality page reads published batch counts. It distinguishes missing addresses, definitive misses, and unavailable or deferred lookups. A transient lookup can be counted as unavailable while previously cached evidence still scores the factory. Inspection receipts and rejects are cumulative through the selected publication.

## 3. Serve the product and close the loop

```mermaid
sequenceDiagram
    actor User
    participant Web as React via nginx
    participant API as Python product API
    participant WH as Published SQLite marts
    participant PG as Operational PostgreSQL
    User->>Web: Open a snapshot or search toy exposure
    Web->>API: GET /api/reports with date and filters
    API->>WH: Query one committed snapshot and return totals with a ranked page
    API-->>Web: Publish date, report rows, evidence and pagination
    User->>Web: Open history for a toy variant
    Web->>API: GET /api/history with finisher and toy IDs
    API->>WH: Read portfolio observations and exact toy history
    User->>Web: Set or clear supplier flag
    Web->>API: POST /api/flags
    API->>PG: Write live supplier flag
    API-->>Web: Live status updated
    Note over Web,WH: Published status changes after the next successful pipeline run
```

| Request | Contract |
| --- | --- |
| `GET /api/reports` | Latest snapshot by default. Accepts `date`, `supplier`, `q` for literal toy name or ID or finisher ID search, and one-based `page`. Returns 25 toy rows per page plus totals. A supplier scope includes up to 30 supplier observations and the factory signals selected for the requested snapshot |
| `GET /api/scenario` | Accepts a comma-separated `suppliers` list (up to eight distinct IDs), optional `date`, and an optional `finisher` for the toy preview. Computes distinct direct and order-hold exposure at finisher grain. The preview returns up to eight directly linked toys by retail value |
| `GET /api/history` | Up to 30 observed portfolio days, plus exact toy-variant observations when both `finisher` and `toy` are supplied |
| `GET /api/flags?supplier=...` | Current operational flag. Used exclusively by the live supplier detail action |
| `POST /api/flags` | Idempotent set or clear by supplier ID. Does not publish a warehouse snapshot |

The toy leaderboard orders by score, flagged supplier count, share of suppliers scoring at least 70, and retail value. Supplier and toy histories compare observed snapshots with coverage counts. Unknown scores are preserved. History leaves gaps where no publication occurred.
