# 5. Approvals are LangGraph interrupts on a durable checkpointer
Status: accepted

Pending approvals are not copied into an API table; the UI reads them from the checkpoint
(`aget_state().interrupts`), so there is one source of truth and refresh/restart cannot lose them.
Approve/edit/reject resume the thread with `Command(resume=...)`. Submits are idempotent by a key
derived from thread, draft version and content, so replays and crash-resumes never double-submit.
