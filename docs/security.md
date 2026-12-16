# Security and privacy policy

> Historical Phase 0A material. The scope and results below apply to the earlier lab. See the [current platform guide](platform.md) for the expanded build and its limits.

Phase 0A assumes one operator on a trusted workstation. Windows is the target platform and Linux is the development environment. The operating system, local account, application core, gateway and bundled code form the trusted base. A compromised host or administrator can read process memory. The design addresses hostile content, excessive permissions, accidental disclosure and unauthorized requests from other websites. It assumes the operator controls the machine and its backups.

## Phase boundaries

**Phase 0A** accepts only bundled synthetic fixtures and a bundled sample workflow. The only provider is scripted in process. A review edit selects a bundled variant. Arbitrary uploads, free-form edits, live providers, imported modules, MCP, scripts and panels are unavailable. The authenticated workspace shows the original synthetic note and masked preview. A missing or altered fixture blocks startup or resumed work.

The supported launcher, `python -m core`, installs a Python audit hook restricting observed socket and name-resolution operations to numeric loopback destinations. The native PostgreSQL client separately pins its destination to `127.0.0.1`. The browser content policy permits same-origin connections. These controls assume trusted code. Native extensions, subprocesses and alternate startup paths can operate outside the hook. OS-level network isolation is required before accepting untrusted executable code. Package installation and initial Docker setup can access registries.

**Phase 0B requirements** cover explicitly approved model providers. Enable outbound access only for the gateway to approved HTTPS destinations. Verify certificates, reject redirects and refuse destinations outside the grant. Keep external tools and imported code disabled until their isolation tests pass. Real evidence requires a separate privacy review of the complete data path.

## Local web access

The app and PostgreSQL publish only to loopback. Exchange the single-use terminal code for an HttpOnly, SameSite=Strict session cookie. Keep the terminal private. Requests must come from the local browser with an allowed Host. Mutations require the exact Origin and, after sign-in, a session-bound anti-forgery token. Run progress uses authenticated HTTP polling. The launcher disables WebSockets and request access logs. Sign-out, 30 minutes without authenticated requests or a restart invalidates the session.

## Authority and isolation

In 0A the registry resolves only bundled roles and checks. The gateway replaces fixed markers in the sample, including the name embedded in a path. It verifies the entire masked request against a per-role digest at preparation and dispatch. A changed payload or masking error blocks the request. This mechanism covers the exact fixture only. Real evidence requires independent masking and leakage checks.

**Requirements for later phases.** The gateway must check every invocation, including retries, nested workflows and calls made from chat. Bind grants to the module digest, caller, operation, destination, tool schema and description digests, data classes, limits and expiry. Intersect the caller's rights with the callee's grant and run budget. Missing permissions deny access. Recheck at dispatch. Disabling a module or revoking a grant blocks queued work and resumed calls immediately. Record in-flight calls whose effects remain unknown. Changes to approved code, endpoint, tool definition or permissions require renewed approval. Pinning a version never preserves revoked rights.

Treat skills, references, tool results, model outputs and evidence as untrusted data. Inspect imports offline with size and extraction limits. Reject path traversal, links and executable loading. The compiler receives text under its own restricted grant, without tools or inherited module permissions. Sending skill content off-device requires separate consent. Preview and trial use synthetic fixtures, simulated tools and a fake provider. Installation grants apply only after approval.

Run local MCP servers and approved scripts in isolated processes with resource limits, no inherited secrets, host mounts, container socket or direct network access. Remote MCP traffic passes through the gateway. Serve custom panels in sandboxed frames with opaque origins and restrictive content policies. Block direct network access, navigation, popups and downloads. Accept only schema-checked messages on a dedicated channel bound to the frame and run. Keep approvals in the trusted application. If isolation cannot be enforced, disable the component.

## Outbound data requirements for live providers

Classify and mask the complete outbound payload locally, including references, tool arguments, errors, summaries, paths and embedded command arguments. Use consistent placeholders within a run. Keep the mapping in memory. Unclassified sensitive values, unsupported encodings and masking errors block dispatch. Display the sanitized payload for review. Disabling the anonymizer tab has no effect on gateway masking.

Stop on a provider refusal. For availability failures, require explicit operator approval before switching providers. Recheck destination, masking, budget and data permissions in a new session. Never transfer provider-specific transcripts across providers.

## Storage and deletion

The original synthetic test data and presets ship as plaintext files in the checkout. Deleting a run leaves these reusable fixtures intact. PostgreSQL stores schema-validated synthetic artifacts under AES-GCM, including drafts that may later fail the review gate. Recovery uses a receipt code and usage recorded against the pinned bundle. The ordinary event trace contains metadata and excludes request and response bodies. The authenticated workspace retrieves the sample separately.

Keep the ignored `.state` directory private and separate from the database. Windows protects the artifact key with current-user DPAPI. Linux stores it in an owner-only file with mode 0600. Database credentials are local files. Back up the folder and database together under the original operator account.

The worker purges expired records on startup and daily. Seven days after the last run update, it removes artifacts and reviews and marks active runs expired. At 30 days it deletes the run and remaining trace. Command deduplication records expire after 30 days or with the associated run. Explicit deletion can leave a deletion receipt for idempotent retries. Unresolved holds contain only a call ID, amounts and timestamp. They can survive expiration or deletion. A valid late receipt can release a hold after deletion. Its settlement metadata expires 30 days later. Settle uncertain calls before cancelling or removing a run. For a hold left after cancellation, expiration or deletion, the [local ledger command](setup.md#unresolved-simulated-charges) supports explicit settlement.

For 0B, keep raw evidence in memory only. Exclude secrets, prompt bodies and free-text errors from traces, diagnostics and crash reports. Store provider credentials in Windows Credential Manager and supply them only at dispatch. Explain external provider, backup and export retention separately before any live transfer.

## Negative test requirements across phases

- Reject a cross-site approval request, an expired session and a forged panel message without changing run state.
- Exercise the Phase 0A launcher’s socket guard and database URL checks. For Phase 1, verify zero external connections from an imported skill during trial.
- Revoke a tool during a pause and change an MCP schema after approval. Verify neither call reaches the tool.
- Plant identities and secrets in nested fields, paths and error messages. Inspect captured requests, traces and stored checkpoints for leaks.
- Simulate a masking failure and a provider refusal. Verify neither causes a fallback request.
- Advance the retention clock and delete a run. Verify payloads disappear, resume fails and an unresolved reservation survives in the hold ledger.
