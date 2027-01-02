# AI Assistant operations

The assistant remains off until a platform owner enables the singleton database
control row. No provider profile is currently approved, so requests fail closed
before tool execution, reservation, or any network request. Do not enable the
assistant until a provider profile has been reviewed and added to
`SUPPORTED_PROVIDER_PROFILES`. Profiles are keyed by their exact endpoint and
model and define a maximum serialized input size; arbitrary OpenAI-compatible
endpoints and aliases are not accepted. The outgoing request is bounded by its
serialized byte length and the configured output-token limit. This is a
request-specific reservation, not the model's entire context window. The route
currently sends one provider request per question (reservation call index 0).
Returned provider usage is reconciled when available; if usage is missing or
the response is ambiguous, the reservation remains uncertain for reconciliation.

The service performs uncached database switch checks before request work, tool
execution, provider execution, and response delivery. Clinic token reservation
uses a short transaction and a PostgreSQL advisory transaction lock. Those
transactions finish before provider I/O: no database session or row lock remains
open while the provider runs. The final switch check also closes its database
session before response transmission, so no row lock is held while sending the
answer. If the switch is disabled in flight, the completed result is discarded
by the post-call check. The in-flight request cannot be stopped at the provider
before it returns; disabling prevents later tool/provider/response work, and
local HTTP cancellation cannot guarantee remote termination. Client cancellation
or ambiguous provider outcomes remain charged as uncertain until reconciled.

The Aether cleanup is part of the existing daily job registry. Run
`python -m app.scripts.daily_jobs` from `backend/` for a dry run, or add
`--apply` to delete eligible rows. It removes settled/released/refused token
rows after 400 days and provider leases after expiry plus 24 hours. Reserved
and uncertain token rows are never deleted. Conversation history is carried in
signed client tokens; there is no transcript table or conversation cleanup.

History tokens are bound to the authenticated user and active clinic and expire
after 30 minutes. They hold at most eight complete turns and 12,000 characters.
Before provider execution, the complete serialized request is measured against
the configured byte limit. If needed, the oldest complete user/assistant turns
are dropped until it fits; the current question is retained. A current question
that cannot fit by itself receives a clear size error.

Daily token usage is counted across the clinic under a clinic/day advisory
transaction lock. Aether tables use `ENABLE ROW LEVEL SECURITY` only; there are
no policies and no `FORCE ROW LEVEL SECURITY`. RLS is not the mechanism that
enforces clinic-wide accounting. The short reservation transaction and lock
finish before provider execution.

## Rollback

1. A platform owner disables the assistant.
2. Wait for active provider leases to drain (or expire), and verify none remain.
3. Archive the token reservation ledger and reconcile any uncertain rows.
4. Run `alembic downgrade saveonce20261230` from `backend/`.
5. Confirm the Aether migration was removed and the earlier marketplace and
   exercise-library revisions remain applied.

Do not downgrade before the accounting archive and lease drain. The migration is
additive and its downgrade removes only the three Aether tables and their
indexes. The target `saveonce20261230` is the direct parent of `aether20261218`, so
this command removes only the Aether migration changes. Do not target an older ancestor such as
`mfaprep20261216`: that would also downgrade the subsequent marketplace and
exercise-library migrations, removing marketplace tables and potentially seeded
exercises and their data.
