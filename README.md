<div align="center">
  <img src="docs/hero.svg" alt="CarePay Sentinel — healthcare claims to banking settlement analytics" width="100%" />
  <br/><br/>
  <a href="https://github.com/Rush1009/carepay-sentinel/actions/workflows/ci.yml"><img src="https://github.com/Rush1009/carepay-sentinel/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/data-synthetic_only-48d6b1?style=flat" alt="Synthetic data only" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white" alt="Streamlit" />
</div>

# CarePay Sentinel

**A privacy-aware claims-to-cash lakehouse that reconciles payer adjudication with bank settlement activity.** It turns synthetic healthcare billing and financial events into operational exceptions, run history, and reconciliation metrics.

> Portfolio demo only. Uses generated data; contains no real patient or account information. It does not make clinical, coverage, credit, or fraud decisions.

## Why it stands out

Most healthcare examples stop at claims analytics, while banking examples start with card transactions. CarePay Sentinel connects the two control points: **what a payer says it paid** and **what actually landed in settlement**. The result is a practical finance operations workflow with privacy-aware identifiers, replay safety, quality quarantine, and explainable exception statuses.

## The pipeline

```mermaid
flowchart LR
  A[Claims adjudication feed] --> B[Append-only bronze JSONL]
  C[Bank settlement feed] --> B
  B --> D[Schema and amount gates]
  D -->|valid| E[Silver claims + settlements]
  D -->|invalid| Q[Quarantine with reason]
  E --> F[Gold claim-to-cash reconciliation]
  F --> G[Operations dashboard]
  E --> H[Replay-safe run ledger]
  F --> H
```

| Layer | What it does |
|---|---|
| Bronze | Preserves every input event as append-only JSONL for traceability. |
| Quality gates | Validates event IDs, dates, integer cents, amount bounds, and event type. |
| Quarantine | Retains rejected synthetic payloads and human-readable rejection reasons. |
| Silver | Stores claims and bank credits in replay-safe SQLite tables. |
| Gold | Reconciles payer paid amounts against bank credits by claim. |
| Observability | Captures accepted, rejected, duplicate, and reconciled counts per run. |

## Outcomes surfaced

- `MATCHED` — payer paid amount equals settlement credits.
- `UNDER_SETTLED` — settlement credits are below the payer adjudicated amount.
- `OVER_SETTLED` — settlement credits exceed the payer amount.
- `MISSING_SETTLEMENT` — payer recorded a payment, but no bank credit arrived.

The generator deliberately includes a malformed claim, an orphan settlement, and a repeated event so the pipeline has realistic exceptions to showcase.

## Launch the live demo

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The dashboard opens at `http://localhost:8501`. It seeds a synthetic batch on first launch. Use **Run fresh pipeline** or **Replay same batch** to demonstrate runs and duplicate handling.

### Docker

```bash
docker compose up --build
```

## Senior data engineering concepts

- **Replay safety:** `event_id` primary keys plus `INSERT OR IGNORE` prevent duplicate event application.
- **Financial correctness:** currency is integer cents throughout; joins use synthetic claim references.
- **Data contracts:** event-level checks reject invalid dates, missing identifiers, bad amounts, and unknown event types.
- **Exception management:** invalid data is retained in quarantine with payload and reason for follow-up.
- **Observability:** the run ledger captures pipeline outcomes; the UI makes reconciliation exposure reviewable.
- **Privacy by design:** no patient name, date of birth, diagnosis, or member identifier is generated.

## Production architecture mapping

The demo uses SQLite and local JSONL so it is easy to run on a laptop. A production implementation could map bronze to ADLS Gen2, transformations to Databricks or Fabric, orchestration to Azure Data Factory, secrets to Key Vault, and monitoring to Azure Monitor. See [the architecture note](docs/architecture.md) and [data contract](docs/data-contract.md).

The demo's stable hash references are not a production tokenization scheme. Replace them with a managed keyed tokenization service, define access boundaries, retention rules, consent controls, and audit review before handling regulated data. This repository makes no claim of HIPAA compliance.

## Repository map

```text
app.py                    Streamlit operations dashboard
carepay/pipeline.py       Generator, quality gates, SQLite transforms
docs/architecture.md      Local-to-cloud mapping and design notes
docs/data-contract.md     Event schema, statuses, quality rules
.github/workflows/ci.yml  CI workflow
```

## License

MIT — see [LICENSE](LICENSE).
