# AI Assistant operations

The assistant remains off until a platform owner enables the singleton database
control row. No provider profile is currently approved, so requests fail closed
before tool execution, reservation, or any network request. Do not enable the
assistant until a provider/model/tokenizer profile has been reviewed and added
to `SUPPORTED_PROVIDER_PROFILES` with a source-backed context ceiling and exact
endpoint contract. Arbitrary OpenAI-compatible endpoints and aliases are not
accepted. The approved profile must fit within the 100,000-token clinic-day
budget. The previously evaluated GPT-3.5 Turbo profile is shut down according
to the [provider's model documentation](https://developers.openai.com/api/docs/models/gpt-3.5-turbo).
No estimate fallback is supported.

For each admitted profile, the complete published input-plus-output context
window is reserved per model call. The exact immutable serialized request sent
to the provider includes messages, tools/schemas, results, and metadata. A
profile's context ceiling includes provider-specific chat framing; the full
window also covers the fixed 1,024-token maximum output. Actual usage is still
required and reconciled against the reservation.

The service performs uncached database switch checks before request work, tool
execution, provider execution, and response delivery. It closes all request and
tool database sessions before provider I/O and does not poll the database while
the provider request is running. If the switch is disabled in flight, the
completed result is discarded by the post-call check. The in-flight request
cannot be stopped at the provider before it returns; disabling prevents later
tool/provider/response work, and local HTTP cancellation cannot guarantee remote
termination. Client cancellation or ambiguous provider outcomes remain charged
as uncertain until reconciled. Final answer delivery holds a short lock on the
singleton switch row after provider I/O, so a concurrent disable is serialized
before or after the response send rather than racing the last check.

Run `python scripts/aether_cleanup.py` from `backend/` on a daily scheduler. It
removes settled/released token rows after 400 days, conversations after expiry
plus 24 hours once any turn lease has expired, and provider leases after expiry
plus 24 hours. Reserved/uncertain token rows are never deleted. No transcripts
are stored.

## Rollback

1. A platform owner disables the assistant.
2. Wait for active provider leases to drain (or expire), and verify none remain.
3. Archive the token reservation ledger and reconcile any uncertain rows.
4. Run `alembic downgrade mfaprep20261216`.
5. Confirm only the four `aether_*` tables were dropped.

Do not downgrade before the accounting archive and lease drain. The migration is
additive and its downgrade removes only those four tables.
