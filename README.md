# FairToy Risk Reports

FairToy turns the supplied toy catalog into supplier, toy exposure, and daily snapshot reports. Optional regional labour data and factory inspections add evidence to the risk scores.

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

## App preview

**Portfolio overview.** The supplied catalog contains 50 suppliers, 232 factories and 305 toy variants. Risk stays unknown where evidence is unavailable.

![Portfolio overview using the supplied TRACT catalog](docs/screenshots/overview.jpg)

**Flag scenarios.** Combining Orient Components and Keyuan Works covers 248 distinct toy variants, including 74 linked to both suppliers.

![Two-supplier flag scenario and the exposure breakdown by finisher](docs/screenshots/flag-scenario.jpg)

## Reports

The overview and supplier pages show published risk and factory evidence. Toy exposure and flag scenarios use candidate sourcing links and count each variant once per scope. The history pages show observed publications. A live supplier flag appears in the reports after a successful batch.

Exposure is annual units multiplied by shelf price. Estimating financial loss requires retailer orders, actual margin, order-hold duration, and reliable part sourcing allocations. Scores rank evidence for review.

## Scripts

Run `./scripts/demo.sh` without arguments for the interactive menu. The script runs Python and PostgreSQL through Compose.

![Interactive demo menu captured from ./scripts/demo.sh](docs/screenshots/demo-menu.jpg)

```bash
./scripts/demo.sh up         # Start FairToy and publish a snapshot
./scripts/demo.sh show       # Inspect the published date and report output
./scripts/demo.sh pipeline   # Rebuild the current UTC snapshot
./scripts/demo.sh test       # Run isolated integration tests
```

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
| `LABOUR_API_URL` | Unset | Optional regional provider base URL reachable from the pipeline container |

Compose configures the Python services through `APP_DATABASE_URL`, `LABOUR_API_URL`, `INSPECTION_DIR`, and `WAREHOUSE_PATH`.

## Starter status and project layout

The runtime seeds PostgreSQL from the six original CSVs in `assignment/toy_data.zip`. The available materials did not include regional labour observations, inspection drops, or the GitLab starter. The default run publishes catalog exposure with unknown risk where evidence is unavailable. Test fixtures run in an isolated database and warehouse. See the [decisions](docs/considerations.md) for how to connect the additional sources.

| Path | Contents |
| --- | --- |
| `assignment/` | Original sample data used by the demo |
| `src/` | Python source adapters, batch, and product API |
| `src/sql/` | Demo source schema, mart model, and quality checks |
| `drops/` | Empty directory for actual inspection drops when available |
| `web/` | React report and nginx reverse proxy |
| `tests/` | Postgres, HTTP, SQLite, and CLI integration tests |
| `scripts/demo.sh` | Reviewer entry point |
| `docs/` | [System design](docs/system-design.md), [logical model](docs/architecture.md), [data flow](docs/data-flow.md), [decisions](docs/considerations.md), and the [requirements audit](docs/requirements.md) |

The submission includes the local Git history. Run `git log --oneline --reverse` to see the implementation in review order.
