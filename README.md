# Dutch Job Intelligence — Phase 1

Working Python/FastAPI/MongoDB backend for automated company discovery and vacancy collection across Limburg, Noord-Brabant, Gelderland, Utrecht and Noord-Holland, prioritized in that order. No frontend or distance filter.

See [architecture, schema and implementation plan](docs/architecture.md) for supported contracts, coverage boundaries and production work still required. This initial code is production-oriented infrastructure, not an exhaustive or production-certified crawler.

See the [current system diagram](docs/system-diagram.md) for the implemented data flow and runtime components.

## Small integration test first

Requires Python 3.11+:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e '.[test]'
pytest -q
```

Tests run without credentials or network. The small integration simulates the Wikidata mirror → company careers link → official Lever API → province/language/skills/seniority classification → MongoDB-compatible storage. It runs twice to check deduplication. Adapter, robots, navigation and task ownership tests are included. Mongomock does not validate MongoDB server behavior; the optional real-server test is described below.

## Configuration

```sh
cp .env.example .env
```

Set USER_AGENT to a real bot information URL and contact address before live collection. Set API_KEY to a random secret. Never commit .env. For Atlas set MONGO_URI to your supplied mongodb+srv URI, use a least-privilege database user, TLS, and the Atlas network access list. No Atlas credentials are included or provisioned by this project.

For local Docker Compose, set `MONGO_URI=mongodb://mongo:27017` in .env. For Python processes outside Docker use `mongodb://localhost:27017`. Atlas uses the same URI from either environment.

## Run

```sh
docker compose up --build -d
# Queue all five provinces. The worker service is already watching.
docker compose exec worker jobintel seed --cycle initial-2026-10
# Inspect completion and failures:
docker compose exec worker jobintel status
```

For development without the app containers, start a local MongoDB or configure Atlas:

```sh
uvicorn jobintel.api:app --host 127.0.0.1 --port 8000
# In a separate shell:
jobintel initial --cycle initial-2026-10 --page-size 100
```

`initial` seeds all five provinces and drains the queue. `seed` only enqueues; `worker` drains existing work; `worker --watch` stays running. Restart with the **same** cycle to resume. Use a new cycle for refresh. Do not run two live worker processes against the same sites until distributed host throttling is added; CONCURRENCY controls safe process-local async collection.

The initial discovery has no province-specific company limit. Wikidata-mirror pages continue until exhausted. Work is persisted as it is discovered; a failure does not discard other sources. Check `/status` for failed tasks and unresolved locations. Do not interpret queue completion as exhaustive coverage.

## API

OpenAPI: http://localhost:8000/docs

- `GET /health`: database connectivity.
- `POST /discovery?cycle=unique-cycle`: enqueue an initial/refresh run, requires `X-API-Key`.
- `GET /status`: queue counts and failure details, requires `X-API-Key`.
- `GET /vacancies?province=Noord-Brabant&limit=50&offset=0`: active English technical vacancies by default, requires `X-API-Key`. Set `in_scope=false` to inspect all active collected jobs.

API startup creates indexes, but collection runs only in the worker. An external scheduler can enqueue a new dated cycle daily. Watch source success times and history errors before adding sources or increasing concurrency. Failed tasks stop after MAX_ATTEMPTS; diagnose their last_error and start a new cycle rather than deleting history.

## Optional real MongoDB integration

Start a disposable MongoDB server, then run:

```sh
TEST_MONGO_URI=mongodb://localhost:27017 pytest -q tests/test_mongo.py
```

This test creates and drops a uniquely named test database. Never point it at a database account that forbids temporary database creation.

## Known coverage gaps

Wikidata is a working automated seed provider, but omits many companies and branch offices. Four ATS adapters and static JSON-LD pages work today. JavaScript-only sites, other ATS products, unsupported city names and deep navigation need further work. Every collected vacancy is retained for audit, including non-English and unresolved records. See the implementation plan before treating results as a complete labor-market dataset.

## Discovery provider and validation

Discovery defaults to QLever’s public Wikidata mirror (`https://qlever.dev/api/wikidata`), whose robots policy permits this endpoint. The official query.wikidata.org SPARQL endpoint disallows crawling and was correctly rejected in a live check; the code does not override that policy. Configure DISCOVERY_ENDPOINT only for a compatible provider that permits your use. Wikidata-derived data should be attributed to Wikidata; company websites and job text retain their respective rights.

The container supports an optional BuildKit `proxy_ca` secret for environments using a TLS proxy. Standard environments need no secret. In this managed environment the image was built with the system CA bundle mounted as that secret. Runtime containers behind a TLS proxy also need the appropriate CA bundle mounted and SSL_CERT_FILE configured.

Recorded test results and live smoke-check boundaries: [validation report](docs/validation.md).

## VacHunter: daily ranked shortlist

The watchlist is a focused complement to broad company discovery. Start with
`config/boards.example.json` and add or remove official Greenhouse, Lever
(including EU instances), Ashby, or Recruitee job board URLs. The sample is not
a comprehensive list. Only use sources that permit collection. Configure the
crawler's contact details in `.env` before collecting live vacancies.

With MongoDB running and the CLI installed:

```sh
# Fetch only the watchlist, then print a JSON shortlist.
jobintel daily --boards config/boards.example.json --salary-floor 6000

# Or inspect already-collected, recently seen postings without crawling.
jobintel shortlist --salary-floor 6000 --limit 10
```

With the existing Compose worker already running, do **not** start a second
crawler worker. Run `docker compose exec -T worker jobintel seed-boards
--boards config/boards.example.json` to queue the dated watchlist for that
worker, check `jobintel status`, then use `docker compose exec -T worker
jobintel shortlist` to read the results. Rebuild the image to include the
sample watchlist. Mount your own board list separately if customizing it.

For an unattended single-worker installation, run `jobintel daily` from cron
or a systemd timer on a machine that stays online. Use absolute paths, a
non-overlap lock and a persistent MongoDB instance, for example on Linux:

```cron
CRON_TZ=Europe/Amsterdam
30 8 * * * cd /srv/vachunter && flock -n /srv/vachunter/daily.lock .venv/bin/jobintel daily --boards config/boards.example.json --salary-floor 6000 > reports/$(date +\%F).json
```

Create the `reports` directory first and check your cron implementation's
timezone support. The default cycle uses the Amsterdam date and is idempotent.
A different `--cycle` explicitly starts another collection pass. The daily
command assumes no other live crawler process on the same hosts; it processes
only that cycle. Published reports are snapshots, not notifications or
applications. The command reports board success/failure in the `collection`
section; a failed fetch is not evidence that a posting has closed.

The same shortlist is available at
`GET /shortlist?salary_floor=6000&limit=10` with `X-API-Key`. It prioritizes
the original five provinces but can include all Dutch provinces and
Netherlands-wide postings. Main results clearly separate pay verified above
the floor (strictly greater-than) from up to two promising roles where pay
needs checking. The parser accepts clearly labeled euro monthly/annual
amounts, removes explicitly quantified included holiday pay, and leaves
bundled or ambiguous pay unknown. An English listing with no mention of Dutch
is labeled as such, not treated as proof. Ranking and job attributes are
heuristics; check the linked posting before applying. Automated discovery
still seeds the original five provinces; the watchlist supplements that
coverage rather than replacing it.

### Hosted watchlist

The [VacHunter daily shortlist workflow](https://github.com/jahangirhp/VacHunter/actions/workflows/daily-shortlist.yml)
runs at 08:12 Europe/Amsterdam using a temporary MongoDB service; no external
database, secrets, or always-on PC are required. Open a run and download
`vachunter-shortlist` for the JSON report and each board's health. The
workflow can also be started manually. A run with no successful board fails;
a run with some unavailable boards still publishes results and flags partial
coverage. A successful board can legitimately return zero matches.

The hosted workflow makes a fresh snapshot each day and does not retain
vacancy history between runs. Its output contains only selected public job
metadata and links, not application records or résumé details. It never
submits applications. GitHub may delay scheduled runs, and public repositories
can have schedules disabled after 60 days without repository activity.

### Weekly market data

New runs also save `market.json` in the same artifact (retained for 35 days).
It contains pseudonymous posting IDs, successful board membership, role family,
province, seniority, language and pay-screen labels, and skills. It includes
classified Dutch technical positions before personal ranking, language and pay
filters. No job descriptions, candidate information, or application records
are exported. Skills in explicit requirements sections are marked separately;
other mentions are not treated as mandatory.

For weekly reporting, dedupe IDs across the seven days and compare periods on
the same successful boards. Do not equate distinct observed ads with new job
openings or extrapolate the tracked boards to the Netherlands.
