# Data contract

All records in this project are synthetic.

## Claim event

| Field | Type | Rule |
|---|---|---|
| `event_id` | string | Required, unique replay key |
| `claim_ref` | string | Synthetic claim join key |
| `provider_ref` | string | Synthetic stable token |
| `payer_ref` | string | Synthetic stable token |
| `service_date` | ISO date | Required, parseable |
| `billed_cents` | integer | Greater than zero |
| `allowed_cents` | integer | Between zero and billed amount |
| `paid_cents` | integer | Between zero and allowed amount |
| `status` | enum | `PAID`, `PARTIAL`, `DENIED` |

## Settlement event

| Field | Type | Rule |
|---|---|---|
| `event_id` | string | Required, unique replay key |
| `settlement_ref` | string | Required synthetic settlement reference |
| `claim_ref` | string | Required; may be orphaned and surfaced through reconciliation review |
| `bank_ref` | string | Synthetic account token |
| `amount_cents` | integer | Positive credit amount |
| `settled_at` | ISO timestamp | Required |
| `direction` | enum | `CREDIT` |

## Reconciliation outcome

The mart aggregates all settlement credits for a claim and compares their sum with `paid_cents`. `delta_cents = payer_paid_cents - bank_settled_cents`. A positive delta indicates a shortfall; a negative delta indicates excess bank credits. Orphan settlements are accepted to silver and remain visible for exception analysis even if they have no matching claim record.
