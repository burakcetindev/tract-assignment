# Architecture

The batch reads the FairToy catalog from PostgreSQL, resolves factory addresses through a cached HTTP lookup, and loads inspection events from daily CSV drops. The product API reads published SQLite marts. React serves the reports from the same origin through nginx.

```mermaid
flowchart LR
    PG[(Operational PostgreSQL)] --> Stage[Consistent source snapshot]
    Drop[Inspection drops] --> Event[Accepted events and rejects]
    API[Labour HTTP source] --> Cache[Address lookup cache]
    Stage --> Model[SQL models and quality gates]
    Cache --> Model
    Event --> Model
    Model --> Marts[(Daily SQLite marts)]
    Marts --> Product[Product API]
    Product --> React[React report]
    React -->|Set or clear flag| Product
    Product -->|Operational write| PG
```

## Model grains

| Table | Grain and role |
| --- | --- |
| `inspection_file` | File content hash, with first observed filename and date |
| `inspection` | One accepted event per inspection ID, with visit date and observation date |
| `inspection_reject` | One rejected record per file hash and source line. Line zero denotes a file-level failure |
| `labour_cache` | Latest accepted regional observation per normalized address, plus lookup status and cadence |
| `batch` | One committed publication per UTC date, including source quality counts |
| `factory_risk` | One factory per UTC date, with labour refresh date and selected inspection ID |
| `supplier_risk` | One supplier per UTC date, with score, coverage, flag, and exposure scenarios |
| `toy_risk` | One finisher and toy ID per UTC date, with risk, exposure, and supplier coverage |
| `toy_supplier` | One finisher, toy ID, and candidate supplier per UTC date |

The Postgres snapshot is read with a single read-only, repeatable-read transaction. SQLite stages the source in connection-local tables. It publishes the warehouse evidence, all four marts, and batch metadata in one transaction. Readers use SQLite WAL and a consistent read transaction while the next batch runs.
