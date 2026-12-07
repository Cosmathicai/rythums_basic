# Option 2: Current-State to Target-State Gap Matrix

## Purpose

This document translates the existing repository into a practical transformation view:

- current implementation state
- target production requirement
- gap
- recommended change
- priority

Unlike a generic architecture plan, this matrix is anchored in the current codebase and focuses on what must change to support the daily 15,000-instrument, near-9:15-AM execution requirement.

---

# 1. Executive Summary

The current system already contains the core business stages needed for the trading-alert workflow:

1. instrument configuration
2. market data retrieval
3. previous-day/open data persistence
4. level computation
5. signal persistence
6. Telegram notification

However, these stages are currently implemented as a **loosely connected, mostly sequential, script-style flow**. To meet the required market-open SLA, the system must move to:

- pre-market preparation
- low-latency open capture
- parallelized compute and persistence
- decoupled, rate-limited alert delivery
- explicit run control, retries, and observability

---

# 2. Gap Matrix

## 2.1 Product / system boundary

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| System identity | Repo mixes CRUD template and trading workflow | One clear production system boundary | Architectural ambiguity | Decide whether this is a worker pipeline, API platform, or both with separation | P0 |
| Entry points | Multiple scripts/modules act as entry points | Defined workflow entry points per stage | No central run control | Introduce explicit run orchestration model | P0 |
| Repository organization | Flat root-level script layout | Domain-oriented layout | Hard to reason about ownership | Reorganize by domain: config, DB, ingestion, levels, signals, notifications, jobs | P1 |

---

## 2.2 Instrument configuration and working set preparation

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Instrument source | `ticker_config` DB fetch exists | Daily validated working set exists before market open | No precomputed daily workset | Build a pre-market instrument snapshot for the trading day | P0 |
| Instrument validation | Implicit / procedural | Explicit validation before run starts | Failures discovered too late | Add pre-run validation for instrument keys and metadata | P1 |
| Partitioning | Not clearly present | Stable shard/partition assignment | No parallel execution plan | Assign instruments to logical partitions before 9:15 | P1 |

---

## 2.3 Previous-day high/low retrieval

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Retrieval timing | Mixed with broader procedural flow in `level_finder.py` | Completed fully before 9:15 | Critical-path pollution | Move previous-day H/L acquisition to pre-market workflow | P0 |
| Retrieval strategy | Appears per-instrument | Batched/bulk/provider-aware | Too slow at 15K scale | Use provider-efficient fetching and cache/store results daily | P0 |
| Persistence of reference data | Exists, but script-oriented | Durable daily reference dataset | Not clearly run-scoped | Persist reference rows as a formal daily dataset with run metadata | P1 |

---

## 2.4 Today’s open acquisition

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Open retrieval | Appears bundled into procedural fetch flow | Low-latency open capture at 9:15 | Current design unlikely to scale | Make open acquisition its own stage | P0 |
| Data source strategy | Not clearly optimized for scale | Stream-first or bulk-snapshot-first with fallback | No proven 15K strategy | Use bulk/stream primary and poll only missing subset | P0 |
| Missing open handling | Not clearly modeled | Retry/reconcile laggards within bounded window | No explicit recovery path | Add post-open recovery logic for missing instruments | P1 |

---

## 2.5 Market data ingestion architecture

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Streaming support | Present in `Upstox.py` / `market_data_stream.py` | Production-grade open/tick ingestion | Existing stream path is fragile | Harden stream parsing and lifecycle management | P0 |
| Downstream propagation | Tick queue exists for market data persistence | Event-driven handoff to compute stage | Tick persistence is not yet daily-open orchestration | Extend queue/event model to daily open processing path | P1 |
| Worker model | Thread-based scripts | Coordinated worker/shard processing | Limited failure isolation | Move to shard-aware workers or queue consumers | P1 |

---

## 2.6 Level computation

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Formula implementation | Present in `rythmus.py` | Correct and deterministic | Code has direct defects | Repair and validate formula logic first | P0 |
| Execution model | Procedural per-level processing | Bulk/shard-parallel execution | No clear scale path | Run compute in partitions after open arrives | P1 |
| Business-rule confidence | Low due to current bugs | Verified against expected values | No test evidence | Create canonical validation cases with domain review | P0 |

---

## 2.7 Persistence layer

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| DB access model | Mixed: psycopg2, psycopg, raw helpers, template ORM expectations | One consistent DB access approach | High maintenance and reliability risk | Standardize DB access strategy | P0 |
| Connection lifecycle | Some modules use global connections | Managed and safe lifecycle | Stale connection risk | Remove module-level global DB connections | P0 |
| Write pattern | Mix of script inserts and batch queue writes | Bulk, idempotent writes by stage | Not uniformly scalable | Use batched upsert/write patterns for daily outputs | P1 |
| Daily idempotency | Not clearly modeled | Safe reruns by trading date + instrument | Duplicate/retry ambiguity | Introduce explicit idempotency model for daily rows | P0 |

---

## 2.8 Notification workflow

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Alert generation | Pending signal fetch then send | Stage-separated alert generation and delivery | Tight operational coupling | Persist generated alerts before send stage | P1 |
| Telegram sending | Direct sender in `telegram_signal.py` | Dedicated rate-limited sender service | Throughput bottleneck likely | Decouple sender from compute/persist path | P0 |
| Alert model | Appears per-signal sequential send | Prioritized and possibly aggregated delivery | Message count may be too high | Introduce priority tiers and digest strategy where acceptable | P1 |
| Delivery state | `notified` flag exists | Full send lifecycle state | Too simplistic for retries/reconciliation | Add richer delivery statuses and retry handling model | P1 |

---

## 2.9 Scheduling and run control

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Daily trigger | Not visible as production scheduler | Reliable market-day orchestration | Missing run controller | Introduce scheduled workflow/orchestrator | P0 |
| Holiday handling | Not visible | NSE/BSE calendar aware | Risk of useless or missed runs | Integrate trading calendar logic | P1 |
| Duplicate run prevention | Not visible | Single active run / coordinated multi-instance processing | Duplicate-run risk | Add distributed run lock or singleton control | P0 |
| Warm-up steps | Not explicit | Pre-market warm-up before 9:15 | Cold-start latency risk | Add T-30 to T-5 workflow steps | P1 |

---

## 2.10 Reliability

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Retry model | Minimal/implicit | Explicit retry policy by stage | Unclear failure behavior | Define retry budgets and failure classes | P1 |
| Partial failure handling | Limited | Shard-level rerun and recovery | Whole-run fragility | Track progress by run and partition | P0 |
| Dead-letter handling | Not visible | Recoverable failed work queue/list | Failures may disappear into logs | Add dead-letter capture for repeated failures | P1 |
| Idempotent reruns | Weakly defined | Safe rerun of failed subsets | Risk of duplicates | Separate compute state, send state, and rerun state | P0 |

---

## 2.11 Observability

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Logging | Mixed print/logging | Structured, stage-aware logging | Weak diagnostics | Standardize logging with run/shard context | P1 |
| Metrics | Not meaningfully visible | End-to-end latency and throughput metrics | No SLA visibility | Add metrics at each stage | P0 |
| Alerting | Not visible | Operational alerts for lag/failure | No proactive ops response | Add alerts on SLA miss, backlog, provider failure, sender delay | P1 |
| Run reporting | Not visible | Daily completion summary | No operational closure signal | Publish run summary and missing counts | P1 |

---

## 2.12 Security and configuration

| Dimension | Current state | Target state | Gap | Recommendation | Priority |
|---|---|---|---|---|---|
| Secret handling | Telegram credentials hardcoded in source | Externalized secret management | Critical security risk | Remove secrets from code and rotate exposed token | P0 |
| Env model | `.env.example` incomplete vs code reality | Accurate, centralized config model | Setup drift | Centralize config and validate at startup | P0 |
| Config loading | Repeated ad hoc loading across modules | Single settings layer | Fragile startup behavior | Standardize configuration ownership | P1 |

---

# 3. Current Modules to Target Roles Mapping

| Current module | Keep / refactor / remove | Target role |
|---|---|---|
| `main.py` | Remove or isolate | Optional admin/API layer only if needed |
| `database.py` | Refactor | Central DB connectivity/config module |
| `market_data_db_ops.py` | Keep and extend | Foundation for batch persistence and worker model |
| `market_data_stream.py` | Refactor | Market-data ingestion job/service entry point |
| `Upstox.py` | Refactor heavily | Provider client / streaming adapter |
| `level_finder.py` | Split/refactor | Pre-market reference data preparation + open enrichment stage |
| `rythmus.py` | Refactor heavily | Pure domain logic for level/signal computation |
| `level_for_instruments_db.py` | Refactor | Repository for daily reference dataset |
| `levels_db_ops.py` | Refactor | Repository for computed signals and notification state |
| `telegram_signal.py` | Refactor heavily | Dedicated notification delivery worker/service |
| `data.py` | Keep as utility or isolate | Instrument master loading/admin utility |

---

# 4. Recommended Prioritized Actions

## P0 — Must happen first

1. remove secret exposure and centralize config
2. decide system boundary and workflow ownership
3. move previous-day H/L to pre-market stage
4. define open acquisition as a separate low-latency stage
5. fix `rythmus.py` correctness
6. standardize DB access and idempotent daily persistence
7. decouple Telegram sending from core compute path
8. add run lock / singleton execution model
9. add metrics for stage latency and completion counts

## P1 — Next wave

1. partition instruments into stable shards
2. extend queue/worker model beyond tick persistence
3. add shard-level retries and dead-letter handling
4. harden Upstox stream lifecycle and fallback paths
5. add richer alert delivery state model
6. make scheduler holiday-aware and pre-warm aware
7. standardize logging and run summaries

## P2 — Optimization / maturity

1. Telegram digesting / prioritization strategy
2. orchestration tooling improvements
3. performance tuning under production load
4. repository/package restructuring

---

# 5. Major Risks if Current State Is Scaled Without Redesign

| Risk | Why it will happen from current codebase |
|---|---|
| Missing 9:15 SLA | Sequential/procedural retrieval path is too slow |
| Telegram becomes final bottleneck | Current sender path is direct and rate-unaware |
| Duplicate or inconsistent data on retry | Daily idempotency model is weak |
| Fragile market-open behavior | Stream/open acquisition path is not yet hardened |
| Hard-to-debug failures | Logging and run-level observability are limited |
| Operational surprises in multi-instance Azure deployment | No visible duplicate-run prevention model |

---

# 6. Final Recommendation

The production target should not be approached as “optimize the current loop.”

Instead, the correct transformation is:

1. **turn the current scripts into explicit stages**
2. **move non-open-dependent work before 9:15**
3. **make open acquisition the only true market-open dependency**
4. **compute and persist in parallel, by shard**
5. **treat Telegram as a separate constrained delivery system**
6. **make the full daily run measurable, retryable, and idempotent**

This conclusion is grounded in the current repository and the stated scale requirement.
