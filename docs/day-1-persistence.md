# Day 1 persistence delivery

All changes target `develop`. The nine independent improvements are:

| Step | Implementation |
| --- | --- |
| 1 | Optional PostgreSQL Compose service and durable volume |
| 2 | Flyway migrations and incident/evidence schema |
| 3 | Transactional PostgreSQL incident store |
| 4 | Persistent backend configuration in Compose |
| 5 | PostgreSQL investigation results |
| 6 | Explicit model prediction snapshots and retrieval |
| 7 | Incident lifecycle history and history API |
| 8 | Database readiness endpoint and container checks |
| 9 | PostgreSQL backup command and verified restore procedure |

## Architecture and schema

The Spring backend owns Flyway migrations in
`backend/src/main/resources/db/migration`. Both services use the shared
`incident_app` schema. This simplifies local development but couples schema
deployment to backend startup. The default service configurations still use
memory; enable persistent modes as documented in [Docker setup](docker-ci-cd.md).

- `incidents`: current state, timestamps, severity, detector key, revision.
- `incident_evidence`: ordered evidence rows owned by an incident.
- `investigation_results`: validated JSONB result with provider metadata and incident reference.
- `prediction_snapshots`: model version, feature JSONB and result JSONB with incident reference.
- `incident_history`: revision-ordered lifecycle entries; preexisting records receive a baseline.
- `flyway_schema_history`: migration checksums and applied versions.

The backend saves incident changes, evidence and history in a transaction.
The open-incident unique index prevents duplicate detector keys. Prediction
snapshots are created explicitly through the record API; live prediction GET
requests do not create snapshots. Existing model artifacts remain files.

## Backup and recovery

From `simulated-services`, with PostgreSQL running:

```powershell
python scripts/backup_postgres.py --output ../.verification/backups/local.dump
```

Use a new output path for each backup. The command creates a custom-format
archive through the container's `pg_dump` and refuses to overwrite a file.
Archives contain application data; keep them outside Git and protect access.
The `.verification` directory is ignored. Copy important backups off the host.

Restore into a new, empty database first. Obtain the container ID with
`docker compose --profile persistence ps -q postgres`, then substitute it for
`CONTAINER` below. Use your configured database role if different:

```powershell
docker exec CONTAINER createdb -U ai_investigator recovery_test
docker cp ../.verification/backups/local.dump CONTAINER:/tmp/recovery.dump
docker exec CONTAINER pg_restore -U ai_investigator -d recovery_test --no-owner --no-acl --exit-on-error /tmp/recovery.dump
docker exec CONTAINER psql -U ai_investigator -d recovery_test -c 'SELECT count(*) FROM incident_app.incidents'
```

This procedure does not replace the running application database. Inspect
restored rows and migration history before deciding to switch application
connections. Stop application writes before a coordinated cutover. A dump
contains a consistent database snapshot, but external Kafka state and model
files require separate recovery planning.

## Local verification

- Full backend suite: `mvn -B -q test` with PostgreSQL test environment set;
  28 tests passed after readiness was added, including migration V4.
- AI suite: `python -m pytest tests -q`; latest full run: 105 passed,
  two PostgreSQL tests skipped without database configuration.
- AI PostgreSQL tests: two passed against a migrated disposable database.
- AI Docker image: built successfully after Psycopg was added.
- Compose: default full stack and persistent configuration validated.
- Backup: all four application migrations were applied to a disposable
  database, a marker row was backed up and recovered into a separate database,
  and existing-archive overwrite was rejected.

GitHub Actions runs migration and storage integration tests. These local
results do not assert that the latest remote workflow has passed.

## Remaining limitations

There is no authentication, role separation, scheduled backup, point-in-time
recovery, retention policy, or transactional Kafka outbox. Incident history
stores lifecycle summaries, not historical copies of every evidence row.
The incident revision is recorded but does not yet implement optimistic
concurrency control; multiple detector instances need stronger coordination.
Incident list reads remain unbounded and fetch evidence per incident.
Python stores open a connection per operation. AI database errors still need
a defined HTTP error contract. Readiness currently covers the backend database
schema; the AI service health endpoint remains a process-liveness check.
