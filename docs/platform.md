# Operating the platform

This guide describes the first implementation of the [roadmap](original-plan.md). No acceptance runs have been performed for this build. The original lab walkthrough and screenshots describe an earlier revision. See the [README](../README.md) for installation and launch commands.

## What each phase includes

| Phase | Available in the workspace | Current boundary |
| --- | --- | --- |
| 0 · Agents and runtime | Provider profiles, opt-in model calls, supervised agent loop, budgets, checkpoints, chat, local context, memory and encrypted project history | One operator and one project per installation. Search uses local term ranking. Vector embeddings, automated evaluations and automatic provider fallback are deferred |
| 1 · Modules | Skill inspection, blueprint editor, preview, local trial, permissions, versioned installation, updates, disable and removal, regex validator, anonymizer, MCP console | Data-only skills and supported UI blocks. Imported scripts and custom executable panels cannot run. MCP uses Streamable HTTP |
| 2 · Rule authoring | Source-linked observations, approved maps, reserved examples, 15 starting profiles, pySigma conversion, independent rule review, local comparisons and file exports | Experimental profiles. Only a constrained subset of Sigma and KQL is supported. No approved golden set or production validation |
| 3 · Log knowledge | Seven Microsoft tables, field aliases, typed fields, prerequisites, scoped observations, citations, dates, conflicts and approval | Local samples and document excerpts. No tenant discovery or automatic collection verification |
| 4 · Reports and scenarios | Local PDF, HTML or text extraction, citations, editable scenarios, rule links and Attack Flow exchange | Text extraction needs readable text. The Attack Flow 2.0 subset covers actions, conditions and operators. Asset and command objects are outside this subset |
| 5 · Campaigns | Date and subject filters, imported sightings, deduplication, source status, timelines and optional NVD and CISA KEV retrieval | Live sources require an exact CVE ID. Vendor, research, search and code data come from operator-supplied snapshots. Coverage is partial |
| 6 · Strategy | Interview, architecture text and Terraform or Bicep descriptions, risks, telemetry priorities, coverage and a ranked backlog | Heuristic local modelling. Describe diagrams in text. No image interpretation or infrastructure access |
| 7 · Builder | React Flow canvas, YAML, typed edges, trial actions, gates, branching, parallel paths, bounded transformations, review, edits and publishing a workflow as a module | Orchestration uses declared route conditions. Model steps await approval. Some module steps require manual artifact handoff |
| 8 · LogRhythm | Version, mappings, source and analyst notes bundled with the approved rule in JSON | Feasibility handoff only. Native AI Engine import, vendor API compatibility and deployment remain unverified |

## A detection from evidence to files

1. In **Log knowledge**, choose a table, record the event, collection scope and prerequisites, then review the proposed fields. Record which details were observed, documented or inferred. A catalog field alone cannot establish collection in your environment.
2. In **Hypothesis to rule**, choose an observation and inspect the proposed map. Review every citation and identify evidence that would disprove the hypothesis. To inspect or customize the reusable instructions, choose **Import method as a skill**. This loads [the detection method](../packs/detection/SKILL.md) into the general importer. The built-in authoring screens and code checks remain separate.
3. Replace illustrative rows with independently prepared, de-identified positive, variant and benign examples. Attest independence only when justified. Approval freezes these inputs. Routine workspace snapshots omit the reserved rows. The operator can still access them through explicit fixture previews and downloads.
4. Select the collection evidence and inspect the generated Sigma, KQL and findings. A revised candidate supersedes the earlier one. Changes to its evidence can invalidate approval. Use a gap report when evidence is insufficient. The Windows 4769 profile is restricted to collection assessment. Ordinary service access also produces this event, so it cannot by itself support a Kerberoasting detection.
5. **Rule review** also works independently. The local comparison accepts direct typed comparisons joined by `and`. Sigma conversion supports one named selection. Unsupported joins, correlation rules, aggregations and baselines need separate analysis. Fixture matches say nothing about actual tenant volume.
6. From **Rule targets**, choose an approved package. The available downloads depend on its table and include Sigma, KQL, Markdown, a disabled Sentinel scheduled rule template or a Defender hunting query. LogRhythm requires manual target mappings and review. Keep files containing fixture values private.

The optional **Local emulator** panel uses an existing ADX emulator database at `http://127.0.0.1:8080/v2/rest/query`. Start the emulator separately and keep it on loopback. Review the regenerated datatable and approve the request within five minutes. It uses a constrained literal subset, sends no credential, and records results only after receiving a complete response. Manual fixture KQL download remains available. A local comparison is separate from tenant verification.

## Connection controls

Start normally for offline work. For a session in which you intend to send requests, stop the app and launch the same environment's Python with `-m core --allow-connections`. This enables the gateway. It does not initiate a request. Links you deliberately open in your browser are separate from server traffic.

1. In **Integrations**, select Anthropic, OpenAI, Azure OpenAI, Ollama or vLLM. Supply a full POST URL, model or deployment identifier, input and output limits, current pricing and monetary caps. Use public HTTPS on port 443 or a numeric loopback endpoint with an explicit port.
2. Use a named environment variable such as `DEFORGE_KEY_WORK`. On Windows, a generic credential can instead use target `deforge/DEFORGE_KEY_WORK` with the key as the password and reference `win:DEFORGE_KEY_WORK` in the form. The application reads the named credential when sending. Do not paste keys into documents, prompts, the dictionary or the profile form.
3. Grant the chosen module access. Saving a profile change clears its grants. Check the profile and module revision again after any update. The same provider can have separate grants for **Chat**, **Agent**, a workflow and an installed skill.
4. Review the destination and the full masked request before approving it. A preview expires after five minutes and can be used once. Set private names and domains in **Settings**. Masking is best effort and session-scoped. It can miss secrets or change field values. Stop and edit the source whenever a preview is unsafe.
5. For an MCP server, approve discovery, inspect each tool description and schema, then grant a tool for a specific module. The console checks the definition again before invocation. Changed definitions require renewed review. MCP fees and side effects are outside model budgets. Imported skills cannot invoke external tools.

## Agent and workflow checkpoints

**Chat** keeps provider-specific conversation blocks in process memory for up to twelve turns, with an inactivity window. Review prior messages in the preview. Use **New conversation** to reset that provider's context. Saved artifacts and approved notes persist independently. Select notes explicitly for each module request.

**Agent** pins one provider revision and allows one to eight model turns. Select only the local tools needed for the goal. Review each outbound turn and each proposed search, artifact read, regex check or masking operation. The next preview contains selected recent results, which may be truncated. Earlier observations remain in the local log. A malformed reply can consume up to two repair turns within the same limit. Only a complete answer is eligible for publication.

**Workflow builder** stores versioned graphs. Publish the graph, open its module and supply input. Keep the runner open to advance automatic steps. Reopen saved work from **Runs** or the module's history. Editing a previous step invalidates dependent results. Recheck changed dependencies before starting a new run. The scripted **Run lab** uses its own demonstration workflow, retention policy and simulated charges.

Budgets use integer millionths of a US dollar. The gateway reserves the maximum estimated cost from configured token ceilings and rates. Missing usage or uncertain delivery can retain the full reservation. Provider billing remains authoritative. A lost preview after a restart cannot be sent again. Inspect **Runs** before resolving an uncertain reservation. Resolution counts the maximum against the run and makes no network call. No provider retry or fallback occurs automatically.

## Data and source layout

- `workbench.py` registers trusted pack handlers. `core/` owns HTTP access, local storage, masking, provider requests, agent checkpoints, module import and workflow execution.
- `packs/detection/`, `packs/intelligence/` and the [editorial sample](../packs/sample/README.md) contain domain-specific work. `web/src/` contains the React client.
- PostgreSQL holds encrypted content and titles for versioned project records. IDs, record types, revision numbers and timestamps remain visible to the database. The signed-in browser receives the latest records. A project is intended for one trusted operator. Keep this service off shared networks.
- Project revisions last until removed. Removal where offered deletes that record's saved versions. Separate copies in run history, other artifacts, downloads and backups remain. There is no global automatic purge for project records. Keep sensitive originals and backups under your own access controls.
- API mutations use a session cookie, CSRF token, same-origin checks and one-time request IDs. The server limits workspace requests to 8 MiB and individual stored records to 2 MiB. Text-bearing PDFs are limited to 5 MiB and 120 pages. The PDF subprocess uses a short timeout. Linux adds CPU and memory limits. This is not an OS security sandbox.
