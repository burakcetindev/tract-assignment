# FairToy Risk Reports

FairToy turns an operational toy catalog, regional labour indicators, and factory inspections into supplier risk, toy exposure, and daily comparison reports.

## Run locally

Requires Docker with Compose. The first run downloads container images and dependencies.

```bash
./scripts/demo.sh up
```

Open [FairToy](http://localhost:8080) for the portfolio overview, supplier directory, searchable toy exposure, multi-supplier flag scenarios, snapshot history, and source health. Use the snapshot selector to switch to a previous publication.

The equivalent Compose commands are:

```bash
docker compose up -d --build
docker compose run --rm pipeline
```

The second command is the batch entry point. Run it again after changing a flag or adding an inspection drop. Use **Refresh** to load the new results.

## What to show in the interview

1. Select a band on the overview chart to filter the priority supplier table. Open a supplier to compare its published score with regional and inspection evidence at each factory.
2. Open **Flag scenarios** and select additional suppliers. Compare direct exposure to a full order hold, switch between retail value, units, and toy variants, and select a finisher to inspect the linked toys. Both scopes count each toy variant once, including variants shared by several selected suppliers.
3. Under **Operational flag**, set a supplier flag and compare live and published status. Run `./scripts/demo.sh pipeline` and refresh. The supplier and its linked toys now score 100. Clear the flag and repeat to restore the evidence-based score.
4. In **Toy exposure**, search by toy name, toy ID, or finisher, and open an exact variant to see its history. **Snapshot history** also compares published portfolio risk and coverage across days.
5. Run `./scripts/demo.sh validate` for replay, late delivery, quarantine, and failed-publication checks. Live history starts on the first batch date. The integration suite publishes two observed snapshot dates in a separate test warehouse.

Exposure is annual units multiplied by shelf price. Estimating financial loss requires retailer orders, actual margin, order-hold duration, and reliable part sourcing allocations. Scenarios for different suppliers overlap. Scores rank evidence for review and carry no estimated probability.

## Scripts

Run `./scripts/demo.sh` without arguments for the interactive menu. The script runs Python and PostgreSQL through Compose.

| Command | Purpose |
| --- | --- |
| `./scripts/demo.sh up` | Build and start FairToy, then publish the current report |
| `./scripts/demo.sh pipeline` | Publish or replace the current UTC day's snapshot |
| `./scripts/demo.sh show` | Show batch metadata and a sample of the live report |
| `./scripts/demo.sh test` | Run integration tests in a dedicated database and temporary warehouse |
| `./scripts/demo.sh validate` | Run the dirty-drop and failed-publication scenarios |
| `./scripts/demo.sh custom /path/to/drops` | Load an alternate inspection directory into the local warehouse |
| `./scripts/demo.sh integration` | Run the operational flag-to-report round trip |
| `./scripts/demo.sh coverage` | Show Python line coverage for the in-process integration suite |
| `./scripts/demo.sh architecture` | Print the architecture notes |
| `./scripts/demo.sh stop` | Stop services and keep both data volumes |

Custom drops use `inspection_id,factory_id,inspected_on,outcome`. Use a stable inspection ID, an ISO date, and `clear`, `suspected`, or `confirmed` as the outcome. Use new IDs for distinct visits. All accepted events persist across runs, including runs with a different drop directory.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `WEB_PORT` | `8080` | Browser port on localhost |
| `DROPS_DIR` | `./drops` | Read-only Compose mount for inspection CSVs |
| `LABOUR_REFRESH_LIMIT` | `250` | Maximum number of distinct addresses attempted per batch |
| `DEMO_LABOUR_RATE_LIMIT` | `0` | Set to `1` before starting Compose to simulate HTTP 429 |

Compose configures the Python services through `APP_DATABASE_URL`, `LABOUR_API_URL`, `INSPECTION_DIR`, and `WAREHOUSE_PATH`.

## Starter status and project layout

The available materials were the brief and the supplied sample data in `assignment/toy_data.zip`. This standalone demo provides a PostgreSQL operational schema, synthetic inspection drops, an HTTP labour fixture, and a React reporting surface. The regional observations and inspections are synthetic. See the [decisions](docs/considerations.md) for what carries over when the private FairToy starter is available.

| Path | Contents |
| --- | --- |
| `assignment/` | Original sample data used by the demo |
| `src/` | Python source adapters, batch, and product API |
| `src/sql/` | Demo source schema, mart model, and quality checks |
| `drops/` | Synthetic inspection file with accepted and rejected rows |
| `web/` | React report and nginx reverse proxy |
| `tests/` | Postgres, HTTP, SQLite, and CLI integration tests |
| `scripts/demo.sh` | Reviewer entry point |
| `docs/` | [System design](docs/system-design.md), [logical model](docs/architecture.md), [data flow](docs/data-flow.md), [decisions](docs/considerations.md), and the [requirements audit](docs/requirements.md) |

The submission includes the local Git history. Run `git log --oneline --reverse` to see the implementation in review order.
