# FairToy system design

FairToy links supplier evidence to toy variants and finisher portfolios. The design keeps mutable application state in PostgreSQL and publishes daily analytical observations to a separate local warehouse. Reports can continue serving a committed snapshot while the next run gathers external evidence.

## High-level architecture

```mermaid
flowchart LR
    subgraph Inputs
        OP[(PostgreSQL application data)]
        CSV[Inspection CSV drops]
        REGIONAL[Regional labour HTTP API]
    end
    subgraph Batch["Python batch · run on demand"]
        STAGE[Read one catalog snapshot]
        FILES[Validate and quarantine inspections]
        CACHE[Refresh due address lookups]
        MODEL[Build and check reporting marts]
    end
    subgraph Warehouse["SQLite volume"]
        EVIDENCE[(Inspection events and lookup cache)]
        MARTS[(Daily warehouse snapshots)]
    end
    subgraph Product["Local product · browser on port 8080"]
        HTTP[Python product API]
        UI[React workspace via nginx]
    end
    OP --> STAGE --> MODEL
    CSV --> FILES --> EVIDENCE
    REGIONAL --> CACHE --> EVIDENCE
    EVIDENCE --> MODEL --> MARTS
    MARTS -->|Read transaction| HTTP
    HTTP -->|Catalog and history| UI
    UI -->|Set or clear flag| HTTP
    HTTP -->|Operational write| OP
```

| Boundary | Ownership and contract |
| --- | --- |
| Operational source | Catalog identity, BOM association, and current editable flags. One repeatable-read snapshot prevents mixed catalog versions during a run |
| Evidence ingestion | Inspection event identity, quarantine, and address-level cache. Event time, provider refresh time, and observation time remain distinct |
| Analytical model | Risk rules, candidate sourcing, exposure, and report history. Join grains and integer cents are defined in the [logical model](architecture.md) |
| Product | Snapshot selection, searchable risk rankings, factory evidence, read-only scenario comparisons, and history. The flag action writes to the operational source and publication changes only after the next batch |

## Code boundaries

`src/pipeline.py` sequences the source adapters and executes the checked SQL model. `src/warehouse.py` owns the SQLite transaction and file lifecycle on both the read and write paths. `src/reports.py` queries published marts, and the HTTP handler delegates live flag persistence to the Postgres adapter in `src/operational.py`.

The model calculates annual retail value once at toy-variant grain and uses it for both scenario scopes. The publication check independently reconciles the result back to price and units from the source catalog. The combined scenario and its toy preview start from the same deduplicated supply links.

In the frontend, `web/app.jsx` owns navigation and shared selections, `web/api.js` owns requests, and `web/views.jsx` assembles views from the report components.

## Deployment and failure boundaries

Compose starts PostgreSQL, the seed job, the Python API, and nginx. The optional regional API and inspection drops can be configured when their inputs are available. The integration status is covered in the [requirements audit](requirements.md#remaining-external-dependency). The warehouse and operational database use separate volumes. Nginx waits for the product API to pass its HTTP health check. Only nginx needs a host port. Localhost is the default binding.

The batch takes a SQLite write lock before reading sources. Final marts and evidence writes commit together. With WAL, a report reader uses the last available commit while new results are being prepared. An unavailable PostgreSQL source or failed structural gate stops publication. Recoverable inspection and regional errors can publish with visible coverage gaps. See the [data flow](data-flow.md) for precise behavior.

## Design for the stated scale

| Input or workload | Production order of magnitude | Consequence |
| --- | --- | --- |
| Finishers and toys | 50 finishers, roughly 50,000 toy variants | Snapshot current reports by date and keep the composite variant identity |
| Bills of materials | About 2.5 million lines before supplier expansion | Bound join fan-out and pre-aggregate to one row per toy variant and candidate supplier |
| Supplier factories | About 5,000 sites | Enter a lookup backlog at cold start and refresh incrementally within a shared provider budget |
| Inspections | About two visits per week | Preserve sparse visits and dates. A missing daily drop can be normal |
| Annual volume | Roughly 100 million units per finisher | Use loss proxies in cents and units at the correct grain, with deliberate overlap between scenarios |

At higher volume I would separate source capture from transformation. PostgreSQL CDC and immutable evidence extracts would land in object storage. Partitioned BigQuery marts would track effective-dated sourcing and pre-aggregate daily portfolio trends. The product would read published marts or a serving projection with a freshness contract. A shared regional lookup scheduler would persist retry cursors and quotas independently of warehouse runs.

The full local source scan, candidate bridge expansion, and serialized SQLite writer are the first pressure points. Proving throughput would require representative BOM cardinality, API latency and rate quotas, and product read concurrency. The local demo and tests use the supplied sample scale.
