# Data flow

## Publish a report

```mermaid
sequenceDiagram
    actor Reviewer
    participant Batch as Python batch
    participant PG as Postgres
    participant Drops as Inspection files
    participant Labour as Labour HTTP API
    participant DB as Warehouse
    Reviewer->>Batch: docker compose run --rm pipeline
    Batch->>DB: Begin write transaction
    Batch->>PG: Read one catalog and flag snapshot
    Batch->>Drops: Hash content and validate new records
    Batch->>Labour: Refresh due addresses within budget
    Batch->>DB: Replace current UTC date and validate outputs
    alt Checks pass
        Batch->>DB: Commit
        Batch-->>Reviewer: Batch metadata
    else Required input or quality check fails
        Batch->>DB: Roll back
        Batch-->>Reviewer: Nonzero exit and failing check
    end
```

## Source contracts and failure behavior

| Source | Cadence | Failure behavior |
| --- | --- | --- |
| Postgres | Full read per batch. Flags are current and mutable | Fail on an unavailable database, missing inputs, orphaned BOM links, or toys without a BOM |
| Regional API | Refresh a successful lookup after 30 days, a miss after 7 days, and a transient failure on the next UTC day | Retry one short transient failure. Pause on a sustained rate limit or three consecutive failures. Reuse fresh cached observations on transient errors |
| Inspection drops | Scan each batch. Arrival and visit dates are independent | Same file hash and same event ID replay safely. Malformed files or invalid records enter quarantine, with other files still eligible. An unreadable directory fails the batch |

A successful run reports coverage, missing addresses, unavailable or pending lookups, confirmed address misses, inspection receipts, and rejects. A refresh response with a provider date older than the cached version leaves the newer evidence in place. A definitive address miss clears the cached observation.

## Read the report

`GET /api/reports` serves the latest committed supplier scores and 25 highest-risk toy rows. It accepts `date` to select an observed snapshot and `supplier` to filter linked toys and return up to 30 supplier history rows. Reports rank unknown scores last. The toy report breaks ties by flagged supplier count, share of suppliers scoring 70 or higher, and retail value. A toy with some missing evidence shows the number of unscored suppliers, alongside a rank based on its known scores.

`POST /api/flags` sets or clears a flag in Postgres. The warehouse picks it up on the next batch. A failed batch leaves the previous report available.
