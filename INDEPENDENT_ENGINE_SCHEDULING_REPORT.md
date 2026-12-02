# Independent engine scheduling — 2 December 2026

## Confirmed cause

Latest upstream main was verified at 115d746. `evaluate_production_indices_job` held one process-local lock around Policy A for both indices, then Master AI for both indices plus monitoring, and finally Research 60 for both indices. All were awaited sequentially. A slow first engine delayed the other two; a cycle longer than the two-minute schedule also postponed their subsequent opportunities to run.

This does not prove every internal quantitative module was disabled. Some pipeline stages intentionally depend on earlier outputs. Research 60 also deliberately reuses the production analysis pipeline with its own threshold; it is not a wholly independent model implementation.

## Change

Three separate APScheduler jobs now run at the existing two-minute cadence during market hours:

- Policy A: existing pipeline, admission checks and telemetry.
- Master AI: existing evaluation and monitoring methods, own engine lock.
- Research 60: existing research evaluation and isolated ledger session per symbol, own engine lock.

Each retains max_instances=1, coalescing and an engine-specific process-local overlap guard. One engine awaiting I/O no longer queues the other engines behind its job. Failure on one symbol in Master AI or Research no longer skips the other symbol. Master AI monitoring still runs after individual evaluation failures.

Results remain in each engine's existing API/state/ledger destinations; no combined prediction, new weights or forced trade qualification is introduced. Existing paper-admission behavior is preserved. No broker orders, model retraining, production evaluation or live paper trade execution was run during testing. The inaccurate pre-existing observation-only scheduler docstring was corrected to acknowledge its existing paper admission call.

## Validation

Six isolated orchestration tests passed using stub providers, engines and database sessions:
1. Hold Policy A pending; Master AI and Research both finish independently.
2. Symbol-level failure isolation, including continued Master AI monitoring.
3. Same-engine overlap skips only that engine.
4. Closed-market skip for all three engines.
5. Cancellation releases the engine-local lock.
6. Scheduler registers three distinct jobs with existing interval and overlap safeguards.

`git diff --check` passed. Existing prediction and paper-execution internals and protected baseline files have no changes in this diff. Tests did not execute real engines or persist their data.

## Limits

Concurrency is asynchronous in one event loop, not CPU parallelism. Blocking synchronous inference/provider methods can still stall the event loop and require profiling before safe worker isolation. Locks remain process-local; this does not solve multiple-server scheduler duplication. Provider rate limits and simultaneous database-writer behavior have not been validated against live infrastructure. Within each engine, NIFTY and BANK NIFTY remain sequential to preserve that engine's account/state ordering. Existing UI requests and pipeline dependency order were not changed. Deployment requires backend restart to register the separate jobs.

Implementation is on codex/independent-engine-scheduling; not merged or pushed in this turn.
