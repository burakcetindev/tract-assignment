# Architecture

See [System design](system-design.md) for component boundaries and the production-scale plan. The logical model below describes the data a reviewer can trace from source to report.

```mermaid
flowchart TD
    BOM["BOM · toy ID × part ID"] --> BRIDGE["Toy-supplier · date × finisher × toy × supplier"]
    PART["Part source · part ID × factory"] --> BRIDGE
    TOY["Toy variant · finisher × toy ID"] --> BRIDGE
    AREA["Regional observation · address"] --> FACTORY["Factory risk · date × factory"]
    VISIT["Inspection · visit ID"] --> FACTORY
    FACTORY --> SUPPLIER["Supplier risk · date × supplier"]
    FLAGS["Operational flags · supplier"] --> SUPPLIER
    BRIDGE -->|Aggregate direct and order-hold exposure| SUPPLIER
    SUPPLIER --> TOYRISK["Toy risk · date × finisher × toy"]
    BRIDGE --> TOYRISK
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
