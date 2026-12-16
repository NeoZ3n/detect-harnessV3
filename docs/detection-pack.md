# Detection engineering pack

> Historical Phase 0A material. The scope and results below apply to the earlier lab. See the [current platform guide](platform.md) for the expanded build and its limits.

## Scope and status

The [original plan](original-plan.md) puts detection methods, artifact schemas, field mappings, tests and exporters in the pack. The core handles typed artifacts, permissions, approvals and execution. Sigma is the preferred source for portable rules. Microsoft Sentinel and Microsoft Defender are the first targets.

The remaining details are proposals for Phase 2 review. They assume local use and human-approved file export. The harness would have no SIEM deployment permissions.

## Two independently usable modules

**Hypothesis to rule** accepts a command, log sample, report passage or text. Import the method through the same skill importer available to the user. The extractor has no tools. Each observation points to a span in the original local evidence. The analyst separates observations from the hypothesis and states what would disprove it. Each node and edge in the abstraction map carries a source and a confidence label of verified, inferred or unknown. The user reviews the map before drafting begins.

**Rule review** accepts existing Sigma or KQL with a declared target, telemetry evidence and optional fixtures. It also accepts a generated package. It runs independently of the authoring conversation. Findings identify the affected clause, evidence, impact and recommended correction. Review covers field availability, missed variants, benign matches, severity, triage and collection gaps. Preserve the submitted version and propose edits as a separate revision.

## Reviewed inputs and telemetry

Before scoring a case, the analyst approves the masked evidence, target, schema version, collection scope, expected matches and expected exclusions. Record fixture provenance as observed, public or synthetic. Keep a small versioned field catalog in the pack until the Phase 3 knowledge base is available. Record table, field type, source, date and any transformation used for each mapping.

**Example 1 — Kerberoasting with limited collection.** A single command supports an observation about the command. Additional paths in the [SpecterOps reference](https://specterops.io/blog/2020/02/06/capability-abstraction/) require separate attribution. For a proposed rule using [Windows event 4769](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4769), check domain controller audit settings and effective collection rules. Microsoft's [Common and Minimal event sets](https://learn.microsoft.com/en-us/azure/sentinel/windows-security-event-id-reference) both omit 4769. If Common is the sole source, expect a collection gap and block that rule's export. To confirm coverage, require a dated sample from the intended Sentinel table with the required fields populated and evidence of which controllers are covered. A synthetic fixture demonstrates query logic only.

## Outcome for each target

| Expected outcome | Required result |
| --- | --- |
| Portable detection | Validate Sigma, convert with pinned [pySigma Kusto](https://github.com/AttackIQ/pySigma-backend-kusto) and mapping versions, and compare the exact set of matched fixture rows with the expected set. |
| Target-specific detection | For unsupported correlations or baselines, treat native KQL as authoritative. Mark it target-specific and test time boundaries and grouping. |
| Insufficient evidence or unsupported target | Report the missing data or capability, the evidence required to resolve it and the affected target. Block rule export for that target. |

For passing cases, propose a Sentinel scheduled analytics rule file with validated query period and frequency, or a Defender advanced hunting query. Include source, KQL, review findings, triage guidance and test results. Label [emulator](https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-overview) results as local. Keep tenant validation and alert volume unknown until independently measured.

## Test isolation and lifecycle

After map approval, the reviewer freezes a versioned set of variants and benign examples before the author starts. The workflow must wait for this step. Restrict reserved fixtures to the evaluator. Exclude them from author prompts, shared memory, retrievable artifacts, traces visible to the author and repair feedback. Allow three fixes using separate development cases. Score the frozen candidate once on reserved cases. If failures are disclosed, retire those cases from future blind scoring.

Award the behavioural label only when the rule identifies an observable behaviour beyond literal indicators and passes the reserved positive and benign cases. Label a narrow literal match as a signature. A failed test still blocks export. Human approval covers the exact tested package. Editing the map, rule, mapping or fixtures invalidates dependent results and approvals.

Keep earlier approved revisions within the [short run retention period](security.md#storage-and-deletion). Raw evidence stays in memory. For lasting records, the user may deliberately export a reviewed package to a separate, user-managed detections repository. Run deletion leaves those files intact.

## Phase 2 acceptance

**Example 2 — Independent review.** Supply an existing KQL rule with a nonexistent field. Expect a schema finding before execution. Supply a corrected revision with a known missed variant and a benign match. Expect both findings with fixture references, unchanged source and a blocked export.

Propose 15 analyst-approved cases across both modules, including three previously solved by hand. Require every case to produce its declared outcome for each intended target. Include both examples above, a deliberately brittle signature, a native KQL case and a portable rule. Verify isolation with a unique marker in a reserved fixture and check that it never reaches the author. Demonstrate that a post-approval edit blocks export until revalidation and renewed approval. Review discrepancies before freezing the module format.
