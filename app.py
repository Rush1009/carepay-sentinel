from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from carepay.pipeline import DB_PATH, generate_events, run_pipeline

st.set_page_config(page_title="CarePay Sentinel", page_icon="🏥", layout="wide")
st.markdown("""<style>
.stApp{background:#08111f;color:#ecf3fa}.block-container{padding-top:2rem;max-width:1450px}
[data-testid="stMetric"]{background:linear-gradient(145deg,#111f31,#0c1929);border:1px solid #21354b;padding:18px;border-radius:14px}
.hero{padding:24px 28px;border-radius:18px;background:linear-gradient(110deg,#12364a,#15203d 58%,#321d48);border:1px solid #29516a;margin-bottom:18px}
.muted{color:#9db3c6}.pill{color:#65e2c5;font-weight:700;letter-spacing:.12em;font-size:.78rem}
</style>""", unsafe_allow_html=True)

st.markdown('<div class="hero"><div class="pill">CAREPAY SENTINEL · CLAIMS TO CASH</div><h1>Follow every healthcare dollar.</h1><div class="muted">A privacy-aware synthetic lakehouse reconciling payer adjudication with bank settlement activity.</div></div>', unsafe_allow_html=True)

with st.sidebar:
    st.title("CarePay Sentinel")
    st.caption("Synthetic data only · replay-safe demo")
    if st.button("▶ Run fresh pipeline", type="primary", use_container_width=True):
        with st.spinner("Generating synthetic claims and rebuilding marts…"):
            result = run_pipeline(generate_events())
        st.success(f"Run {result['run_id']} complete")
    if st.button("↻ Replay same batch", use_container_width=True):
        events = generate_events()
        run_pipeline(events)
        result = run_pipeline(events)
        st.info(f"Replay handled · {result['duplicates']} duplicate events ignored")
    st.divider()
    st.markdown("**Pipeline layers**\n\n`01` Bronze event ledger\n\n`02` Validate + quarantine\n\n`03` Tokenized silver tables\n\n`04` Gold reconciliation")

if not DB_PATH.exists():
    with st.spinner("Seeding synthetic demo data…"):
        run_pipeline()
try:
    db = sqlite3.connect(DB_PATH)
    rec = pd.read_sql_query("SELECT * FROM reconciliation", db)
    claims = pd.read_sql_query("SELECT * FROM claim_events", db)
    runs = pd.read_sql_query("SELECT * FROM run_ledger ORDER BY started_at DESC LIMIT 8", db)
    quarantine = pd.read_sql_query("SELECT event_id,event_type,reason,quarantined_at FROM quarantine ORDER BY quarantined_at DESC", db)
    orphans = pd.read_sql_query("SELECT s.settlement_ref,s.claim_ref,s.bank_ref,s.amount_cents,s.settled_at FROM settlement_events s LEFT JOIN claim_events c ON s.claim_ref=c.claim_ref WHERE c.claim_ref IS NULL ORDER BY s.settled_at DESC", db)
    db.close()
except Exception as exc:
    st.error(f"Could not read the local demo warehouse: {exc}")
    st.stop()

total_paid = int(rec.payer_paid_cents.sum()) if not rec.empty else 0
total_bank = int(rec.bank_settled_cents.sum()) if not rec.empty else 0
open_delta = int(rec.loc[rec.result != "MATCHED", "delta_cents"].abs().sum()) if not rec.empty else 0
match_rate = (int((rec.result == "MATCHED").sum()) / len(rec) * 100) if len(rec) else 0
c1,c2,c3,c4 = st.columns(4)
c1.metric("Adjudicated paid", f"${total_paid/100:,.0f}")
c2.metric("Bank settlements", f"${total_bank/100:,.0f}")
c3.metric("Unmatched exposure", f"${open_delta/100:,.0f}", help="Absolute value of non-matched claim deltas")
c4.metric("Claim match rate", f"{match_rate:.1f}%")

left,right=st.columns([1.3,1])
with left:
    st.subheader("Reconciliation outcomes")
    if rec.empty: st.info("Run the pipeline to populate the gold mart.")
    else:
        counts=rec.groupby("result",as_index=False).size().rename(columns={"size":"claims"})
        fig=px.bar(counts,x="result",y="claims",color="result",color_discrete_map={"MATCHED":"#48d6b1","UNDER_SETTLED":"#f1b84b","OVER_SETTLED":"#f06b75","MISSING_SETTLEMENT":"#a98bfa"},template="plotly_dark")
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",showlegend=False,margin=dict(l=8,r=8,t=10,b=8),height=330)
        st.plotly_chart(fig,use_container_width=True)
with right:
    st.subheader("Paid vs settled by service day")
    if claims.empty: st.info("No claims found.")
    else:
        daily=claims.groupby("service_date",as_index=False).agg(payer_paid_cents=("paid_cents","sum"))
        daily["payer paid"] = daily.payer_paid_cents/100
        fig=px.area(daily,x="service_date",y="payer paid",template="plotly_dark",color_discrete_sequence=["#43c9ca"])
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",margin=dict(l=8,r=8,t=10,b=8),height=330)
        st.plotly_chart(fig,use_container_width=True)

tab1,tab2,tab3=st.tabs(["Exceptions & signals","Recent pipeline runs","Data contracts"])
with tab1:
    st.markdown("Claims with unusual adjudication-to-bank outcomes are surfaced for human review. This demo uses deterministic rules, not clinical or credit decisions.")
    st.dataframe(rec[rec.result != "MATCHED"].sort_values("delta_cents",key=lambda x:x.abs(),ascending=False).head(100) if not rec.empty else rec,use_container_width=True,hide_index=True)
    st.markdown(f"**Orphan bank credits:** {len(orphans)} settlement(s) do not have a matching claim reference.")
    if not orphans.empty: st.dataframe(orphans,use_container_width=True,hide_index=True)
    with st.expander(f"Quarantined records ({len(quarantine)})"):
        st.dataframe(quarantine,use_container_width=True,hide_index=True)
with tab2:
    st.dataframe(runs,use_container_width=True,hide_index=True)
with tab3:
    st.markdown("**Identity fields** are stable demo tokens (`prv_*`, `pay_*`, `bnk_*`). Patient names and medical details are intentionally absent. **Money** is stored as integer cents. Claim and settlement event IDs are unique and replay-safe.")
    st.dataframe(pd.DataFrame([{"field":"claim_ref","type":"string","meaning":"Synthetic claim join key"},{"field":"paid_cents","type":"integer","meaning":"Payer adjudicated amount in cents"},{"field":"amount_cents","type":"integer","meaning":"Bank settlement credit in cents"},{"field":"result","type":"enum","meaning":"MATCHED / UNDER_SETTLED / OVER_SETTLED / MISSING_SETTLEMENT"}]),use_container_width=True,hide_index=True)

st.caption("CarePay Sentinel is a portfolio demonstration built entirely on synthetic records. No PHI, real patient records, or live financial accounts are used.")
