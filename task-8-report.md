# Task 8 follow-up report

- Branch/starting HEAD: `feat/redis-neon-phase2` / `2f44964`.
- Updated `test_worker_idle_polls_use_outbox_not_full_ledger` to assert a single
  migration read and delivery, idle follow-up cycles without legacy-ledger reads,
  and no resend/poll after a later legacy ledger write.
- Confirmed file-only fallback coverage remains in
  `tests/test_paper_telegram_stabilization.py`.
- Before update: the targeted regression failed on the outdated expectation of
  a second legacy-ledger read.
- Focused verification: **31 passed** (`test_paper_telegram.py`,
  `test_paper_telegram_phase2.py`, `test_paper_telegram_stabilization.py`).
- Full backend verification with disposable PostgreSQL: **925 passed, 1 failed,
  343 warnings**. The only failure is known baseline
  `tests/test_sentinel_api.py::TestSentinelAPI::test_trigger_routine_valid`
  (`503 != 200`).
- No production configuration, deployment, or Redis flush performed.
