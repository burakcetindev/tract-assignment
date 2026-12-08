# Decisions

## Identity and ambiguous sourcing

The input has 305 rows across 300 toy IDs and 422 rows across 400 part IDs. Duplicate toy IDs use different finishers, while duplicate part IDs have different manufacturing alternatives. The catalog keeps toys at `(finisher_id, toy_id)` and parts at `(part_id, factory_id)`. A BOM row links only `toy_id` and `part_id`, so each same-ID toy inherits its BOM and each BOM part links to all candidate suppliers. Ask for finisher-specific BOMs and effective-dated source allocations to narrow these links. The analytics assumes any one candidate supplier could have supplied the associated toys. Quantity and cost therefore play no role in allocating supplier exposure.

## Risk rule

| Signal | Treatment |
| --- | --- |
| Regional prevalence | Divide children per 1,000 by 10 and round to an integer. Evidence expires after 450 days to allow for annual refresh plus a grace period |
| Factory inspection | Most recent visit in 365 days. Confirmation contributes 100, suspicion 70, and clearance contributes no floor. At equal dates the more severe outcome wins |
| Factory and supplier | Maximum evidence score at the factory. Maximum across a supplier's factories, with a current supplier flag overriding to 100 |
| Toy | Maximum supplier score across its BOM. Missing evidence stays unknown, and coverage is displayed alongside the score |

A clear inspection is a point-in-time visit. The regional indicator continues to contribute area context. The first version prioritizes review of a single severe signal and keeps the inputs available to challenge the ranking. A severe shared supplier can cause many toys to tie. The toy leaderboard then orders by flagged supplier count, the share scoring 70 or higher, and annual retail value. The thresholds are policy choices for discussion.

## Exposure and history

One supplier scenario counts each linked finisher/toy once, even if a toy uses several of its parts. A second scenario counts each affected finisher's full catalog once and approximates the potential scope of the retailer order hold. Both values use annual retail shelf value in integer cents. Estimating actual loss needs affected retailer orders, revenue or margin data, hold length, inventory, and substitution options. Summing scenarios would double count overlapping catalogs. The combined scenario report uses the union of linked toy variants and affected finishers before totaling either scope. A scenario reads a published snapshot without changing supplier flags.

The daily marts track what the platform observed on publication. Same-day runs replace that day's results. A late inspection enters the next successful snapshot, and prior dates retain their previously published values. Mutable catalog history, flags removed between runs, and evidence before ingestion need CDC or an operational event log plus historical source extracts. Portfolio, supplier, and toy-variant histories show coverage or counts of unknown evidence alongside scores. The portfolio view does not sum overlapping supplier exposure scenarios. No historical sample reports are manufactured at startup.

## Scale and operational choices

The target implies roughly 50,000 toy variants, 2.5 million BOM lines and 5,000 factories. The local pipeline streams the Postgres read, deduplicates the toy-to-supplier bridge before aggregation, and caches regional lookups by address. Under steady conditions, 5,000 matched locations checked every 30 days average about 167 address lookups per day before misses and retries. A cold start needs multiple batches under the default cap. Repeated drop hashing, full source scans, and daily bridge copies would dominate at scale. Two inspections per week make regional evidence and its coverage especially important.

For production, retain source events and immutable extracts in object storage, ingest operational changes from Postgres CDC, and use partitioned BigQuery marts. Maintain effective-dated product/supplier relationships and rebuild affected partitions from their source changes. Schedule labour fetches separately with a shared provider rate limit and persisted retry cursors. Keep the product read path on published marts or a serving projection with a clear freshness contract. The local SQLite single writer is adequate for the sample. Production volume and concurrent read latency remain unbenchmarked.

## Starter integration

The private GitLab starter was unavailable in the workspace. Its appdb schema, labour endpoint contract, and inspection file headers still need to be verified. Port the mapping in `OperationalSource.stage`, the request and response parsing in `LabourSource`, and the drop normalizer. Keep the product's existing flag mutation and mount the report endpoint in its backend, with its React app calling that endpoint. The default demo uses the supplied catalog, with inspection and regional evidence adapters covered by isolated integration tests. Exposure works before those evidence sources are available. The [requirements audit](requirements.md) records which parts can be verified without the starter.
