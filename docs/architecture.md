# Architecture and operating model

## Local reference architecture

The synthetic generator emits two event families: payer claim adjudications and bank settlement credits. Bronze appends raw event payloads to JSONL. The pipeline applies contract checks, writes invalid events to quarantine, and loads valid events into normalized SQLite tables. A gold reconciliation table aggregates settlement credits by claim and compares them with payer-paid cents. A run ledger records every batch outcome.

```mermaid
flowchart TB
  subgraph Sources
    C[Claims adjudication]
    B[Bank settlement]
  end
  C --> Z[Bronze JSONL]
  B --> Z
  Z --> V{Contract validation}
  V -->|pass| S[Silver SQLite tables]
  V -->|fail| Q[Quarantine + reason]
  S --> G[Gold reconciliation mart]
  S --> O[Run ledger]
  G --> O
  G --> UI[Streamlit operations view]
```

## Cloud mapping

| Concern | Demo | Example Azure production mapping |
|---|---|---|
| Landing | JSONL file | ADLS Gen2 bronze zone |
| Transform | Python + SQLite | Databricks / Fabric Spark + Delta |
| Orchestration | One local run | Azure Data Factory or Fabric Data Factory |
| Secrets | No secrets required | Azure Key Vault + managed identity |
| Monitoring | Run ledger + dashboard | Azure Monitor, Log Analytics, alert rules |
| Tokenization | Stable demo hash reference | Approved keyed tokenization service |

This mapping is illustrative. It is not a deployed cloud stack or a compliance attestation. Before processing regulated data, establish data processing agreements, consent and purpose controls, minimum necessary access, retention, encryption, auditing, and security review.

## Idempotency and replay

Each source event has a stable `event_id`, used as the primary key in its silver table. Replays preserve the original bronze records while duplicate silver inserts are ignored. A run ledger row reports duplicate counts for operational visibility. Gold reconciliation is recomputed from the accepted source tables on each batch.

## Failure handling

Contract failures go to quarantine with raw payload and a reason. Infrastructure or SQL failures roll back silver and gold work for that run and propagate to the caller. Bronze remains an append-only record of what the generator delivered, allowing a later replay after a fix.
