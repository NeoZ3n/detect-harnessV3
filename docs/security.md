# Security and privacy policy

This design proposes defaults for one operator on a trusted Windows workstation. The operating system, local account, application core, gateway and bundled code form the trusted base. A compromised host or administrator can read process memory. The design addresses hostile content, excessive permissions, accidental disclosure and unauthorized requests from other websites. It assumes the operator controls the machine and its backups.

## Phase boundaries

**Phase 0A** accepts only bundled synthetic fixtures and a bundled sample workflow. The only provider is a scripted in-process fake. Deny external traffic at the process or container boundary. Permit only required local application and storage connections. Disable arbitrary uploads, provider credentials, remote calls, imported modules, MCP, scripts and custom panels. Persist only validated synthetic outputs, checkpoint metadata and trace metadata. Resume from a pinned fixture identifier and digest. A missing or changed fixture stops recovery.

**Phase 0B** adds explicitly approved model providers. Enable outbound access only for the gateway to approved HTTPS destinations. Verify certificates, reject redirects and refuse destinations outside the grant. Keep external tools and imported code disabled until their isolation tests pass. Real evidence requires a separate privacy review of the complete data path.

## Local web access

Bind published services to loopback and keep storage private. Require a fresh, random, single-use launch credential delivered through a trusted local channel. Exchange it for an HttpOnly, SameSite=Strict session cookie. Keep credentials out of URLs and request logs. Check the Host header, exact Origin and a session-bound anti-forgery token for state changes. Authenticate event streams and validate WebSocket origins. Disable cross-origin API access. Expire sessions after 30 minutes idle or on restart. Render untrusted content as inert text by default.

## Authority and isolation

The gateway checks every invocation, including retries, nested workflows and calls made from chat. Bind grants to the module digest, caller, operation, destination, tool schema and description digests, data classes, limits and expiry. Intersect the caller's rights with the callee's grant and run budget. Missing permissions deny access. Recheck at dispatch. Disabling a module or revoking a grant blocks queued work and resumed calls immediately. Record in-flight calls whose effects remain unknown. Changes to approved code, endpoint, tool definition or permissions require renewed approval. Pinning a version never preserves revoked rights.

Treat skills, references, tool results, model outputs and evidence as untrusted data. Inspect imports offline with size and extraction limits. Reject path traversal, links and executable loading. The compiler receives text under its own restricted grant, without tools or inherited module permissions. Sending skill content off-device requires separate consent. Preview and trial use synthetic fixtures, simulated tools and a fake provider. Installation grants apply only after approval.

Run local MCP servers and approved scripts in isolated processes with resource limits, no inherited secrets, host mounts, container socket or direct network access. Remote MCP traffic passes through the gateway. Serve custom panels in sandboxed frames with opaque origins and restrictive content policies. Block direct network access, navigation, popups and downloads. Accept only schema-checked messages on a dedicated channel bound to the frame and run. Keep approvals in the trusted application. If isolation cannot be enforced, disable the component.

## Outbound data

Classify and mask the complete outbound payload locally, including references, tool arguments, errors, summaries, paths and embedded command arguments. Use consistent placeholders within a run. Keep the mapping in memory. Unclassified sensitive values, unsupported encodings and masking errors block dispatch. Display the sanitized payload for review. Disabling the anonymizer tab has no effect on gateway masking.

Stop on a provider refusal. For availability failures, require explicit operator approval before switching providers. Recheck destination, masking, budget and data permissions in a new session. Never transfer provider-specific transcripts across providers.

## Storage and deletion

Keep raw evidence in memory only. Exclude prompts, response bodies, secrets, free-text errors and evidence from traces, diagnostics and crash reports. Allow only opaque identifiers, timestamps, versions, status codes, counts and costs in traces. Store provider keys in Windows Credential Manager. Encrypt persisted artifacts and checkpoint payloads with authenticated encryption. Protect encryption keys with Windows DPAPI under the operator's account, separate from the database. Supply credentials only to the gateway at dispatch.

Proposed defaults retain trace metadata for 30 days and derived artifacts and checkpoints for seven days after completion. Expire paused runs and their payloads after seven inactive days. Longer retention requires the operator to explicitly save selected derived artifacts to a local project. If recovery needs discarded evidence, require fresh input and revalidate dependent approvals.

Purge expired records daily and at startup. A user deletion cancels pending work and removes associated records, indexes and caches. Both deletion and expiry preserve unresolved budget reservations in a separate ledger until reconciliation. Keep only opaque identifiers, amounts, timestamps and status there. Exports, external provider records and independently managed backups have separate retention policies. Explain these limits before external transfer.

## Required negative tests

- Reject a cross-site approval request, an expired session and a forged panel message without changing run state.
- Verify zero external connections from Phase 0A and from an imported skill during trial.
- Revoke a tool during a pause and change an MCP schema after approval. Verify neither call reaches the tool.
- Plant identities and secrets in nested fields, paths and error messages. Inspect captured requests, traces and stored checkpoints for leaks.
- Simulate a masking failure and a provider refusal. Verify neither causes a fallback request.
- Advance the retention clock and delete a run. Verify payloads disappear, resume fails and unresolved reservations still count against the budget.
