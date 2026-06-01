# drift-gateway

Medical Insurance Coding Version Drift Governance Gateway — Build a medical insurance catalog version tracking and settlement pipeline consistency verification engine to support medical insurance inspection compliance evidence gathering.

## Target Roles

- Information科 (monitoring configuration)
- Medical Insurance Office (reconciliation evidence)
- Medical Affairs Department (compliance display)

## Core Modules

- M1: Data Ingestion Layer
- M2: Version Snapshot Storage Layer
- M3: Drift Detection Engine
- M4: Settlement Consistency Verification Engine
- M5: Inspection Evidence Generator
- M6: API + CLI Access Layer

## Input

- National Medical Insurance Bureau Catalog JSON
- HIS Drug Dictionary Snapshot
- LIS Test Item Mapping Table

## Output

- Alignment Status Report (JSON)
- Alert Records (JSONL)
- Audit Trail (JSONL)
- HTML Visualization

## Tech Stack

- Python 3.11
- FastAPI (API Layer)
- Typer (CLI Layer)
- SQLite (Storage Layer)
- Pydantic (Data Models)

## Installation

```bash
pip install -r requirements.txt
```

Or using Docker:

```bash
docker-compose up -d
```

> Note: Docker deployment listens on port 8000 by default. API authentication is disabled by default (configure `API_KEY` environment variable in production).

## Configuration

1. Copy `.env.example` to `.env` and fill in real values
2. Edit `config.toml` to adjust thresholds and parameters

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `CATALOG_URL` | National Medical Insurance Bureau catalog download URL (optional, for auto-fetch) | - |
| `HIS_SNAPSHOT_PATH` | HIS drug dictionary snapshot file path | `data/sample_his_snapshot.json` |
| `LIS_MAPPING_PATH` | LIS test item mapping table path | `data/sample_lis_mapping.json` |
| `DB_PATH` | SQLite database file path | `data/drift_gateway.db` |
| `DRIFT_THRESHOLD` | Drift alert threshold (0~1) | `0.05` |
| `API_KEY` | API authentication key (required in production) | - |
| `HOST` | Service listening address | `0.0.0.0` |
| `PORT` | Service listening port | `8000` |

### config.toml Threshold Description

```toml
drift_threshold = 0.05        # Alert triggered when drift ratio exceeds this value
alert_cooldown_seconds = 300   # Cooldown time for same code and type alerts (seconds)
lineage_retention_days = 365   # Version chain snapshot retention days
```

## Data Ingestion

### CLI Method

```bash
# Ingest medical insurance catalog, HIS snapshot, LIS mapping table
typer intake --catalog data/sample_national_catalog.json \
             --his-snapshot data/sample_his_snapshot.json \
             --lis-mapping data/sample_lis_mapping.json
```

### API Method

```bash
curl -X POST http://localhost:8000/intake \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{
    "catalog_path": "data/sample_national_catalog.json",
    "his_snapshot_path": "data/sample_his_snapshot.json",
    "lis_mapping_path": "data/sample_lis_mapping.json"
  }'
```

## API Usage Examples

> **Authentication Note**: API key validation is enabled by default (controlled by `API_KEY` environment variable). Request header can be omitted when `API_KEY` is not configured; after configuration, all protected endpoints require `X-API-Key`.

### Health Check

```bash
curl http://localhost:8000/health
```

Example response:
```json
{"status":"ok","timestamp":"2026-06-01T18:56:45","version":"0.1.0","uptime_seconds":12.34,"dependencies":{"db_connected":true,"data_dir_writable":true}}
```

### Readiness Check

```bash
curl http://localhost:8000/ready
```

Example response:
```json
{"ready":true,"db_connected":true,"last_intake":"2026-06-01T18:56:00"}
```

### Metrics Query

```bash
curl -H "X-API-Key: your-api-key" http://localhost:8000/metrics
```

Example response:
```json
{"total_codes":156,"drift_count":3,"alert_count":1}
```

### Query Drift Records (supports pagination and filtering)

```bash
# Query all drifts
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift"

# Filter by level
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift?level=critical"

# Paginated query
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift?page=1&page_size=20"

# Filter by date range
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift?start_date=2026-01-01&end_date=2026-06-01"
```

Example response:
```json
{
  "total": 3,
  "page": 1,
  "page_size": 50,
  "drifts": [
    {"code":"J01CR02","drift_type":"version_changed","his_value":"1.0","catalog_value":"2.0","level":"warning","detected_at":"2026-06-01T10:00:00"}
  ]
}
```

### Query Drift Details for Specified Code

```bash
curl -H "X-API-Key: your-api-key" http://localhost:8000/drift/J01CR02
```

### Get Alignment Status Report

```bash
curl -H "X-API-Key: your-api-key" "http://localhost:8000/report"

# Include details
curl -H "X-API-Key: your-api-key" "http://localhost:8000/report?include_details=true"

# Compare specified snapshots
curl -H "X-API-Key: your-api-key" "http://localhost:8000/report?compare=snapshot_id_a,snapshot_id_b"
```

### Get HTML Visualization Report

```bash
curl -H "X-API-Key: your-api-key" http://localhost:8000/report/html
```

### Query Version Lineage Graph

```bash
curl -H "X-API-Key: your-api-key" "http://localhost:8000/lineage/J01CR02"

# With date range
curl -H "X-API-Key: your-api-key" "http://localhost:8000/lineage/J01CR02?start_date=2026-01-01&end_date=2026-06-01"
```

### OpenAPI Documentation

Visit `http://localhost:8000/docs` to view the auto-generated interactive API documentation (Swagger UI).

## CLI Commands

```bash
# Ingest data
typer intake --catalog <path> --his-snapshot <path> --lis-mapping <path>

# Check drift status for specified code
typer check --code <code> --date <date>

# Generate report (supports json/html format)
typer report --format json --output ./report.json
typer report --format html --output ./report.html

# Start API service
typer serve --host 0.0.0.0 --port 8000
```

> Tip: For first-time use, it is recommended to first run `typer intake` to ingest sample data, then query drift results via API or CLI.

## Acceptance

```bash
# 1. Start service
docker-compose up -d
# or run directly: typer serve --host 0.0.0.0 --port 8000

# 2. Verify health status
curl http://localhost:8000/health
# Expected: {"status":"ok",...}

# 3. Verify readiness status
curl http://localhost:8000/ready
# Expected: {"ready":true,"db_connected":true,...}

# 4. Verify metrics endpoint
curl -H "X-API-Key: your-api-key" http://localhost:8000/metrics
# Expected: Returns {"total_codes":...,"drift_count":...,"alert_count":...}

# 5. After ingesting sample data, query drifts
curl -X POST http://localhost:8000/intake \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{"catalog_path":"data/sample_national_catalog.json"}'
# Expected: {"status":"success","catalog_entries":10,...}

# 6. Query drifts (sample data should detect drifts)
curl -H "X-API-Key: your-api-key" http://localhost:8000/drift
# Expected: Returns drift list (sample data has pre-configured ICD version differences, etc.)

# 7. View API documentation
# Visit http://localhost:8000/docs in browser
```

## Deployment

### Docker Compose (One-Click Start)

```bash
docker-compose up -d
```

Service will start in background, listening on port `8000`. Data persists to `data/` directory (including database and JSONL logs).

### Automated Verification Script

```bash
cd data && bash deploy_verify.sh
```

Script automatically executes: start container → wait 5 seconds → verify `/health` → verify `/ready` → stop container.

### Directory Structure (After Deployment)

```
drift-gateway/
├── data/               # Runtime data (database, JSONL logs)
├── src/drift_gateway/  # Source code
├── tests/              # Test code
├── README.md
├── requirements.txt
├── .env.example
├── config.toml
├── Dockerfile
└── docker-compose.yml
```

---

## Support the Author

If you find this project helpful, feel free to buy me a coffee! ☕

![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| Chain | Address |
|-------|---------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
