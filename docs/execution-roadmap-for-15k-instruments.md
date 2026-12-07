# Execution Roadmap for 15K Instruments

## Purpose

This roadmap converts the architecture recommendations into a practical execution plan for evolving the current trading-alert application into a production-capable system that can process approximately 15,000 instruments around 9:15 AM IST.

The focus is on:
- delivery sequence
- ownership areas
- measurable outcomes
- rollout checkpoints
- rollback safety

This is an execution document, not an implementation spec.

---

# 1. Target Outcome

## Business target
Every trading day, the system should:

1. prepare all required reference data before market open
2. capture today's open price for all configured instruments with minimal delay
3. compute trade levels for all instruments quickly and correctly
4. persist outputs safely and idempotently
5. deliver priority alerts with low latency and complete the wider alert workload within an agreed SLA

## Technical target
The final system should support:
- ~15,000 instruments daily
- pre-market preparation before 9:15 AM IST
- parallelized processing by shard/partition
- low-latency open acquisition
- bulk/idempotent persistence
- decoupled Telegram delivery
- full run observability and rerun safety

---

# 2. Guiding Principles

1. **Do not optimize the current sequential loop indefinitely**
2. **Separate pre-market work from market-open work**
3. **Correctness before scale**
4. **Measure every stage before tuning**
5. **Roll out in small reversible steps**
6. **Preserve a fallback path until each new stage is validated**

---

# 3. Execution Phases Overview

| Phase | Goal | Outcome |
|---|---|---|
| Phase 0 | Stabilize and secure | Safe baseline for further work |
| Phase 1 | Clarify architecture and workflow boundaries | One agreed target operating model |
| Phase 2 | Prepare pre-market pipeline | Previous-day data and daily workset ready before 9:15 |
| Phase 3 | Harden open-price acquisition | Open capture becomes the main market-open trigger |
| Phase 4 | Fix and scale computation | Correct and parallel level generation |
| Phase 5 | Batch and harden persistence | Reliable, idempotent writes |
| Phase 6 | Decouple Telegram delivery | Alert sending no longer blocks compute path |
| Phase 7 | Add scheduling, reliability, and observability | Production-ready daily operation |
| Phase 8 | Performance validation and controlled rollout | Proven readiness for 15K scale |

---

# 4. Detailed Roadmap

# Phase 0 — Stabilize and Secure

## Goal
Remove immediate risks and establish a trustworthy baseline.

## Main tasks
- rotate exposed Telegram credentials
- remove hardcoded secrets from code
- centralize environment/config ownership
- document current scripts and how they are being run today
- capture current baseline timings, even if rough

## Deliverables
- no active secrets in code
- updated environment variable inventory
- current-state operational note
- baseline timing sheet for major steps

## Suggested owners
- Platform/SRE: secret handling, deployment config
- Backend: config cleanup, environment validation

## Success criteria
- no credentials remain in source
- team can list every required runtime variable
- current run path is documented

## Rollback
Not applicable; this is a risk-reduction phase.

---

# Phase 1 — Architecture Decision and Workflow Definition

## Goal
Agree on the system shape before scaling anything.

## Main tasks
- decide whether the FastAPI CRUD layer remains, is isolated, or is removed from the main execution path
- define the production workflow stages:
  - pre-market prep
  - open acquisition
  - compute
  - persistence
  - alert delivery
- define system boundaries and ownership by module/domain
- define daily run control concepts:
  - run ID
  - shard/partition ID
  - stage status

## Deliverables
- architecture decision note
- future-state workflow diagram
- stage ownership map

## Suggested owners
- Lead engineer / architect
- Backend lead
- Domain stakeholder for business-rule validation

## Success criteria
- all contributors agree on target workflow
- each current script/module has a future role or retirement decision

## Rollback
If agreement cannot be reached, pause major refactors and finish only stabilization items.

---

# Phase 2 — Pre-Market Data Preparation

## Goal
Ensure all non-open-dependent work is completed before 9:15 AM IST.

## Main tasks
- load and validate active instruments from `ticker_config`
- create a daily working set snapshot
- fetch and persist previous-day high/low before market open
- validate instrument-to-provider mapping completeness
- assign instruments into logical partitions/shards
- warm provider connectivity and DB readiness before the open

## Deliverables
- daily instrument workset
- pre-market reference dataset with previous-day H/L
- shard assignment model
- pre-open readiness checks

## Suggested owners
- Backend/data engineer
- Market-data integration owner

## Success criteria
- previous-day H/L is fully prepared before the market-open cutoff
- daily workset completeness is measurable
- no dependency on previous-day fetch remains in the 9:15 critical path

## Risks
- missing or invalid instrument mapping
- provider fetch instability during pre-market

## Rollback
Continue running current previous-day fetch logic as fallback for a limited transition period.

---

# Phase 3 — Open-Price Acquisition Hardening

## Goal
Make market-open data acquisition low-latency and scalable for 15K instruments.

## Main tasks
- decide primary open source strategy:
  - stream-first
  - bulk snapshot-first
  - hybrid with fallback
- separate open acquisition from previous-day retrieval logic
- define handling for missing opens after the first capture window
- validate provider limits and expected open coverage timing
- establish open-acquisition metrics and completeness tracking

## Deliverables
- documented primary/fallback open acquisition strategy
- open capture stage separated from pre-market stage
- open coverage metrics by time window

## Suggested owners
- Market-data integration owner
- Backend lead

## Success criteria
- majority open coverage achieved quickly after 9:15
- missing subset is visible and recoverable
- open capture no longer depends on a sequential instrument loop

## Risks
- provider throughput/subscription limits
- open values not appearing uniformly across all instruments

## Rollback
Fall back to bulk polling for a smaller missing subset while keeping the new stage boundaries.

---

# Phase 4 — Correctness and Parallel Computation

## Goal
Make trade-level computation correct, deterministic, and parallelizable.

## Main tasks
- fix defects in the current level/signal computation logic
- validate formulas against known business cases
- isolate pure calculation logic from DB/network concerns
- execute computation by shard/partition instead of as a single sequential loop
- define deterministic outputs for missing/late open scenarios

## Deliverables
- validated compute logic
- test dataset for business-rule verification
- shard-parallel computation design

## Suggested owners
- Backend/domain engineer
- Trading logic stakeholder / business validator

## Success criteria
- same input always produces same output
- formulas are signed off by business/domain owner
- partitioned compute finishes within target latency window

## Risks
- hidden formula mismatches
- ambiguity in business rules for edge cases

## Rollback
Retain old logic as a non-production comparison path until results match expected outputs.

---

# Phase 5 — Persistence Hardening and Idempotency

## Goal
Make all writes safe, scalable, and rerun-friendly.

## Main tasks
- standardize DB access strategy
- remove module-level global connections
- define separate persistence models for:
  - daily reference data
  - computed levels/signals
  - notification queue/state
  - run/shard metadata
- move to bulk/batched write patterns
- define idempotency rules for daily instrument outputs
- define partial rerun behavior

## Deliverables
- unified persistence model
- daily idempotency design
- batched write strategy
- rerun-safe run tracking

## Suggested owners
- Backend/data engineer
- DBA/platform support if available

## Success criteria
- rerunning a failed subset does not duplicate alerts or corrupt data
- persistence throughput supports target load
- DB lifecycle is consistent across modules

## Risks
- schema constraints not aligned with rerun behavior
- lock contention or write amplification under load

## Rollback
Temporarily reduce batch sizes and concurrency while preserving idempotency rules.

---

# Phase 6 — Telegram Delivery Decoupling

## Goal
Ensure Telegram is no longer the long pole in the daily run.

## Main tasks
- separate alert generation from alert delivery
- create an internal alert queue/state transition model
- introduce rate-limited sender behavior
- define priority classes for alerts
- evaluate digest/grouping strategy for non-priority traffic
- define sender retry/backoff rules and failure marking

## Deliverables
- dedicated notification delivery stage
- alert priority model
- Telegram throughput and backlog visibility

## Suggested owners
- Backend engineer
- Product/business owner for alert grouping decisions

## Success criteria
- compute/persist pipeline can complete even if Telegram is slow
- priority alerts are delivered within target SLA
- Telegram failures are visible and retryable

## Risks
- business resistance to grouped alerts
- Telegram bot throughput lower than expected

## Rollback
Retain per-alert sending for a small priority subset while moving the rest to delayed delivery.

---

# Phase 7 — Scheduling, Reliability, and Observability

## Goal
Turn the workflow into a production-operated daily service.

## Main tasks
- introduce reliable daily scheduling with IST timing
- add holiday-calendar awareness
- implement singleton/daily-run locking to avoid duplicate runs
- define retry budgets by stage
- add dead-letter handling for unrecoverable failures
- publish metrics and alerts for:
  - stage latency
  - backlog
  - completion rates
  - missing instruments
  - Telegram delivery lag
- standardize structured logging with run and shard context

## Deliverables
- daily scheduler/orchestration design
- run control model
- metrics dashboard definition
- operational alerting plan
- runbook for failure scenarios

## Suggested owners
- Platform/SRE
- Backend lead

## Success criteria
- duplicate daily runs are prevented
- operator can see run health in near real time
- failed shards/instruments are recoverable without full rerun

## Risks
- orchestration added before core stages are stable
- noisy alerts without good thresholds

## Rollback
Keep the scheduler simple initially, but preserve run-lock semantics and observability.

---

# Phase 8 — Performance Validation and Controlled Rollout

## Goal
Validate that the system can meet SLA under realistic market-open conditions.

## Main tasks
- test with realistic 15K instrument workload
- measure each stage latency end-to-end
- tune partition counts and batch behavior
- compare stream/bulk open-acquisition performance
- validate Telegram backlog under expected alert volume
- run shadow mode for selected days before full cutover
- define production go/no-go thresholds

## Deliverables
- performance test report
- SLA compliance report
- rollout decision document

## Suggested owners
- Backend/data engineer
- Platform/SRE
- QA/release owner if available

## Success criteria
- majority and priority SLA targets are met consistently
- missing/failure rates remain within agreed thresholds
- rollback path is tested

## Risks
- test environment not representative of real market-open load
- provider behavior differs on live trading day

## Rollback
Use blue/green or staged cutover: old flow remains as fallback for a defined observation period.

---

# 5. Suggested Timeline

## Ideal execution cadence

This is a practical delivery sequence, not a promise of exact calendar duration.

| Period | Focus |
|---|---|
| Week 1 | Phase 0 + Phase 1 |
| Week 2 | Phase 2 |
| Week 3 | Phase 3 + initial Phase 4 |
| Week 4 | Finish Phase 4 + start Phase 5 |
| Week 5 | Finish Phase 5 + Phase 6 |
| Week 6 | Phase 7 |
| Week 7 | Phase 8 shadow testing |
| Week 8 | Controlled production cutover |

## If team capacity is smaller
A safer version is:
- 8–12 weeks
- with at least 1–2 market-day observation cycles before full cutover

---

# 6. Daily Operating Timeline (Target State)

| Time | Action |
|---|---|
| T-30 min | Scheduler validates trading day and acquires daily run lock |
| T-25 min | Load active instruments and validate working set |
| T-20 min | Confirm previous-day H/L reference dataset is complete |
| T-15 min | Warm provider connectivity, DB pools, worker pool, and notification sender |
| T-10 min | Run readiness checks and expose pre-open health status |
| T-5 min | Start open-capture readiness mode |
| 9:15:00 | Begin primary open acquisition workflow |
| 9:15:05 onward | Partitioned compute starts as open prices arrive |
| 9:15:15 onward | Bulk persistence begins |
| 9:15:20 onward | Priority notifications begin sending |
| 9:16–9:18 | Normal notification processing and missing-open recovery |
| 9:18–9:25 | Reconciliation, retries, dead-letter capture, completion summary |

---

# 7. Ownership Model

## Recommended ownership split

| Area | Primary owner | Secondary owner |
|---|---|---|
| Market-data acquisition | Integration engineer | Backend lead |
| Compute logic | Backend/domain engineer | Business/domain stakeholder |
| Persistence/data model | Backend/data engineer | DBA/platform |
| Telegram delivery | Backend engineer | Product owner |
| Scheduler/run control | Platform/SRE | Backend lead |
| Observability and alerts | Platform/SRE | Backend lead |
| Release validation | QA/release owner | Engineering lead |

---

# 8. SLA and Success Metrics

## Suggested SLA tiers

| Tier | Metric | Target |
|---|---|---|
| Tier 1 | Priority alerts delivered after open availability | ~60–90 seconds |
| Tier 2 | Majority of normal alerts delivered | ~2–5 minutes |
| Tier 3 | Full reconciliation and laggard handling | ~5–10 minutes |

## Stage-level engineering metrics

| Stage | Measure |
|---|---|
| Pre-market prep | completion time, completeness rate |
| Open acquisition | time to first open, time to 50/90/99% coverage |
| Compute | throughput per shard, total completion time |
| Persistence | batch latency, rows/sec, retry count |
| Telegram | queue depth, send rate, delivery latency, failure rate |
| Overall | end-to-end latency from open availability to alert sent |

## Minimum go-live criteria
- pre-market prep completes before cutoff consistently
- priority alert SLA achieved for target subset
- idempotent rerun works for failed shard subset
- operational dashboards and alerts are in place

---

# 9. Rollout Checkpoints

## Checkpoint 1 — Secure and measurable baseline
Before any scale changes:
- secrets removed
- baseline metrics captured
- current flow documented

## Checkpoint 2 — Pre-market separation done
Before open-acquisition redesign:
- previous-day H/L no longer in 9:15 critical path
- daily working set exists

## Checkpoint 3 — Compute correctness signed off
Before broad scaling:
- formulas validated
- output matches business expectations

## Checkpoint 4 — Telegram decoupled
Before full load rollout:
- compute path independent from send path
- sender backlog visible

## Checkpoint 5 — Production readiness
Before final cutover:
- daily run locking works
- alerts/metrics/dashboards live
- rollback plan tested

---

# 10. Rollback Strategy

## General policy
Every major phase should preserve one fallback path until production behavior is proven.

## Recommended rollback model

| Change area | Rollback approach |
|---|---|
| Pre-market prep | Continue legacy fetch as temporary fallback |
| Open acquisition | Fallback to secondary provider mode or smaller-scope polling |
| Compute refactor | Keep old logic for comparison in shadow mode |
| Persistence changes | Preserve old writer path briefly behind controlled switch |
| Telegram decoupling | Allow priority-only fallback direct send for critical subset |
| Scheduler/orchestration | Maintain manual trigger option during early rollout |

## Important rule
Rollback should never remove observability. Even in fallback mode, keep the new measurement and tracking where possible.

---

# 11. Top Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Upstox cannot support chosen open-acquisition strategy at 15K scale | Missed market-open SLA | Validate provider behavior early in Phase 3; design fallback path |
| Telegram throughput too low | User-facing alert delays | Prioritize alerts, group/digest non-critical messages, separate sender queue |
| Formula logic changes cause mismatched alerts | Loss of trust in system | Domain validation and shadow comparison before cutover |
| DB contention under batch writes | Persistence lag | Tune batch/write model and measure under load before go-live |
| Duplicate daily runs in Azure | Duplicate alerts/data | Add run lock before production rollout |
| Failures are not visible quickly enough | Slow operational response | Metrics, dashboards, and threshold-based alerts in Phase 7 |

---

# 12. Final Recommended Sequence

If you want the shortest practical path with good safety, the order should be:

1. secure and baseline the current system
2. decide the final workflow architecture
3. move previous-day data prep before 9:15
4. redesign open acquisition as the true critical path
5. fix and validate computation logic
6. standardize idempotent batch persistence
7. separate Telegram delivery and apply rate control
8. add scheduling, locking, retries, metrics, and alerts
9. run shadow tests at realistic volume
10. cut over gradually with rollback ready

---

# 13. Final Recommendation

This migration should be treated as a **controlled productionization program**, not as a single refactor sprint.

The most important mindset shift is:

- today: a sequential script flow
- target: a staged, measurable, retryable daily market-open pipeline

That is the operating model required for 15,000 instruments near 9:15 AM IST.
