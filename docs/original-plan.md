# Modular agentic harness, with a detection engineering workspace as its first pack

Working name: `deforge`. Easy to change before the first commit.

## Context

You want a full detection engineer workspace, not a rule generator. The tools in it are **modules** you can add, remove, enable and disable. The central idea: what Claude Code does with skills in a chat, this platform does with a user interface. You import a text skill that defines a method and workflow, and it becomes an installed module with its own tab, inputs, agents and outputs.

**Outcome:** a local web platform with three engines and no detection logic in its core. Detection engineering is the first **pack** of modules. Another domain would be another pack on the same core.

**This plan covers** the whole architecture, with Phases 0 to 2 detailed enough to build. Each later phase gets its own short design before work starts.

### Your decisions

| Topic | Decision |
|---|---|
| Product | Modular harness; modules are skills, built-in tools or integrations |
| Skill to UI | An agent drafts a **blueprint** from a library of UI blocks; you preview, adjust, install. Custom panels are the exception |
| Agent engine | Our own loop, any model provider |
| Build order | Core, module engine, first modules, more detection modules, then the visual builder |
| Rule targets | Sigma as master, Microsoft Sentinel / Defender now, LogRhythm later |
| Privacy | Logs are masked locally before any cloud model call |

### My assumptions (correct any that are wrong)

- Single user, running locally on your Windows machine with Docker.
- The platform never deploys to a SIEM. It exports, you deploy.
- Python backend, React frontend, English interface.

## The three engines

### Diagram 1: the app

```mermaid
flowchart TB
  UI["Web workspace<br/>module tabs, chat, artifacts, knowledge, integrations, runs"]
  subgraph MODS["Installed modules (enable / disable)"]
    DET["Detection engineering pack"]
    OWN["Your own modules"]
    OTH["Other domains"]
  end
  ME["1. Module engine<br/>import, compile, install, render"]
  WE["3. Workflow engine<br/>steps, gates, approvals"]
  AE["2. Agent engine<br/>loop, context, memory, delegation"]
  subgraph SH["Shared services"]
    ART["Artifacts"]
    KB["Knowledge"]
    TR["Trace and cost limits"]
    GW["Tool gateway<br/>permissions and masking"]
  end
  LLM["AI models<br/>any provider, or local"]
  MCP["MCP servers"]
  LOC["Local tools<br/>Kusto emulator, script sandbox"]
  UI --> MODS --> ME --> WE --> AE
  WE --> SH
  AE --> SH
  GW --> LLM
  GW --> MCP
  GW --> LOC
```

The tool gateway is the only way out: no module or agent reaches a model, server or tool without passing it.

### Diagram 2: text skill to UI module

```mermaid
flowchart LR
  A["You: import skill"] --> B["Platform: inspect"]
  B --> C["Agent: compile blueprint"]
  C --> D["Platform: validate"]
  D --> E["You: preview"]
  E --> F["Platform: trial run"]
  F -. adjust .-> C
  F --> G["You: approve permissions, install"]
  G --> H["New tab, on or off"]
```

### Diagram 3: a run of "Hypothesis to rule"

```mermaid
flowchart TB
  IN["Evidence: log, command or text"] --> EX["Extractor: masked facts, no tools"]
  EX --> BA["Behaviour analyst: hypothesis, abstraction map"]
  BA --> H1{"You check the map"}
  H1 --> TA["Telemetry analyst: events, fields, visibility"]
  H1 --> AR["Adversarial reviewer: variants and tests"]
  TA --> RE["Rule engineer: Sigma, KQL, documentation"]
  RE --> GATE{"Code gate: validate, convert, run tests"}
  AR -- "hidden from rule engineer" --> GATE
  GATE -. "failed: fix, max 3" .-> RE
  GATE --> RV["Adversarial reviewer: false positives, gaps, funnel"]
  RV --> H2{"You approve"}
  H2 --> OUT["Export, or send to another module"]
```

If the rule still fails after three fixes, the run stops and shows you the failing tests.

### Screen sketch

```
+------------------+----------------------------------------------------+
| deforge          | Hypothesis to rule    [Workflow] [Send to] [Export]|
| DETECTION        |                                                    |
| > Hypothesis  on | Extract ok > Map ok > YOUR APPROVAL > Rule > Tests |
|   Rule review on | +--------------------+  +------------------------+ |
|   Log knowl.  on | | Evidence           |  | Abstraction map        | |
|   Threat rdr off | | Invoke-Kerberoast  |  | 4 tools > API > RPC    | |
| TOOLS            | |                    |  |   > TGS-REQ            | |
|   Regex       on | |                    |  | [Edit] [Approve]       | |
|   Anonymizer  on | +--------------------+  +------------------------+ |
| PLATFORM         | +--------------------+  +------------------------+ |
|   Chat           | | Rule package       |  | Findings               | |
|   Artifacts      | | Sigma | KQL | Docs |  | FPs, gaps, tests       | |
|   Integrations   | +--------------------+  +------------------------+ |
|   + Import skill |                                                    |
+------------------+----------------------------------------------------+
```

**Core rule:** nothing in the core may mention Sigma, ATT&CK or logs. An automated import check enforces it, and a small non-detection module is part of the test suite to prove it.

## Engine 1: Modules

### Four kinds, one contract

| Kind | Example | Uses a model |
|---|---|---|
| **Tool** | Regex validator, log anonymizer | No |
| **Agent** | One skill, one agent | Yes |
| **Workflow** | Hypothesis to rule: several agents, gates, approvals | Yes |
| **Integration** | An MCP server whose tools other modules can use | No |

Every installed module can be used three ways: from its **tab**, from **chat**, or as a **step inside another workflow**.

### What a module is

A folder. `SKILL.md` stays a standard Agent Skill, so the skill part also works in Claude Code; the platform's additions sit beside it.

```
hypothesis-to-rule/
  SKILL.md        method and instructions (standard format)
  references/     supporting documents, loaded when needed
  module.yaml     the blueprint: inputs, outputs, layout, permissions
  workflow.yaml   the graph: agents, tools, gates, approvals
  agents/         one profile per agent: role, tools, model, output schema
  tools/          optional code        ui/   optional custom panel
  evals/          example cases
```

```yaml
# module.yaml (shortened)
id: hypothesis-to-rule
version: 0.1.0
kind: workflow
tab: { title: Hypothesis to rule, group: Detection }
accepts: [evidence.text, evidence.log, rule.sigma]
produces: [abstraction-map, rule-package, gap-report]
requires: { tools: [sigma.validate, kql.run], knowledge: [log-kb] }
permissions: { network: none, model: masked-only }
layout:
  - { block: evidence-input, bind: input }
  - { block: run-progress }
  - { block: graph-editor, bind: abstraction-map }
  - { block: code-editor, bind: rule-package.sigma }
  - { block: findings-table, bind: gap-report }
```

### From text skill to installed module

1. **Import** a folder, Git repository, zip, or pasted text.
2. **Inspect.** List what it contains and requests. Flag scripts, network use and suspicious instructions.
3. **Compile.** An agent drafts the blueprint, workflow and agent profiles. It lists what the skill left unclear and asks you, rather than guessing.
4. **Validate** in code: schemas, block names, tool availability, data types between steps, loop limits, permissions.
5. **Preview.** See the tab with sample data next to the workflow diagram. Adjust by form, by YAML, or by asking in chat.
6. **Trial run** on an example case, with cost shown.
7. **Install.** You approve the exact permissions. The tab appears without a restart.

A skill that is only prose still works: it becomes a single-agent module with a text input and a document output, which you can then refine.

### Enable, disable, update, remove

- **Disable** hides the tab and withdraws its tools. Its past artifacts stay readable.
- If other modules depend on it, you see which ones first. They show as *limited*, naming the missing piece.
- Runs are pinned to the module version they started with. Updates show a diff, and new permissions need new approval.

### How modules work together

Modules never call each other's code. They exchange **typed artifacts**, so any module can be swapped. Each artifact has a **Send to** menu listing the enabled modules that accept its type: a threat report's behaviour goes to *Hypothesis to rule*, and its rule goes to *Rule review*.

### UI block library, first set

Form, evidence input, file drop, run progress, approval card, chat panel, document view, code editor with diff, table, graph editor, timeline, key-value card, score card, source list, export bar.

A module that needs more can ship a **custom panel**, shown in a sandboxed frame. This follows the MCP Apps standard, so interfaces shipped by MCP servers can appear in the platform too.

## Engine 2: Agents

| Capability | Design |
|---|---|
| **Loop** | Model call, tool calls, results, repeat, with turn, token and cost limits per agent and per run |
| **Model adapters** | Native Anthropic, and OpenAI-compatible (OpenAI, Azure OpenAI, Ollama, vLLM). Model chosen per role |
| **Orchestration** | Single agent; fixed pipeline; parallel; or an orchestrator that delegates to a declared list of agents |
| **Context** | Skills and references load on demand. Large tool results are stored, and the agent gets a summary plus a handle. Long sessions restart from a written summary |
| **Memory** | Four scopes: run, module, project, you. Lasting memories are proposed for approval, dated, and editable |
| **Durability** | State saved after each step. Runs can be paused, resumed and replayed |
| **Trace and evals** | Every prompt, call, cost and decision is stored. Module example cases re-run when a prompt, skill or model changes |

Rules that must hold from day one:

- Transcripts are append-only, with provider-specific blocks replayed unchanged, because current Claude models can reject edited history. One session stays on one model; hand-offs use artifacts.
- No forced tool choice, which current Claude models reject. Use structured output, validation, and at most two repair attempts.
- **Refusal is a normal outcome.** Security content can trigger provider filters. The engine tries the role's fallback model, then shows you the refusal. It never passes on a silent partial result.
- Start with `claude-opus-5-5` ($4 / $20 per million input / output tokens) for every role. Move roles to cheaper or local models when evals show quality holds.

## Engine 3: Workflows

One graph format, `workflow.yaml`, is used by the runtime, the live diagram and the later visual builder.

| Step type | Purpose |
|---|---|
| Agent, tool, module | Do work. Any enabled module can be a step |
| Orchestrator | An agent that chooses which listed agents to call |
| Parallel, for-each | Fan out and collect |
| Condition, loop | Branch or repeat; every loop has a hard limit |
| Gate | A check in code. An agent cannot talk its way past it |
| Human approval | Pause, show an artifact, accept edits, continue |

Connections are typed, so an invalid graph is rejected before it runs. Editing an artifact marks everything downstream as stale and offers to re-run only that part.

**Early:** every module shows its workflow as a live diagram during runs. **Phase 7:** the same diagram becomes a drag-and-drop editor, and a finished workflow can be saved as a module.

## Integrations and built-in tools

- **MCP client:** local and remote servers, added in an Integrations page. Each tool is enabled individually and granted per module.
- Tool descriptions are recorded at approval, and a later change needs re-approval. Results are treated as untrusted data. Credentials go in the Windows credential store and are never shown to a model.
- **Built-in tools** are small code modules on the same contract. First two: **regex validator** (matches, groups, test lines, slow-pattern warning) and **log anonymizer** (the platform's own masker, with an interface).
- Candidates for later: Sigma converter, KQL playground, encoder/decoder, timestamp converter, ATT&CK browser, indicator defanger.

## Security

Importing skills is importing other people's instructions and code. Two 2026 studies report widespread vulnerabilities and confirmed malicious skills in public registries, so this is designed in:

- **Permissions are declared, approved and enforced in the tool gateway**, not requested in a prompt. Undeclared access fails.
- **Imported scripts are off by default.** If approved, they run in a container without network or access to your files. Agents never get a shell on your machine.
- **Masking** happens in the gateway before every cloud model call and remote tool call. Users, hosts, internal IPs, your domains and secrets become consistent, format-preserving placeholders. Detection-relevant values stay: processes, flags, paths, event IDs. You can preview what will be sent.
- **Fail closed.** A masking error or unclassified secret stops the call and asks you. No masker is perfect, so your own names and domains go in a local dictionary.
- **Prompt injection.** Raw reports, web pages and logs are read only by an extractor agent with no tools. Others receive typed facts marked as data. This lowers the risk but does not remove it, so exports and installs always need your approval.
- All local services bind to localhost only.

## The detection engineering pack

| Module | Your function | Kind | Phase |
|---|---|---|---|
| Regex validator, log anonymizer | built-in tools | Tool | 1 |
| Hypothesis to rule | 1 and 5: log, command, text or report passage in | Workflow | 2 |
| Rule review | 6: false positives, gaps, tests, telemetry, logic, severity | Workflow | 2 |
| Log knowledge base | 2 | Workflow | 3 |
| Threat report reader | 3 | Workflow | 4 |
| Attack scenario designer | 7 | Workflow with graph canvas | 4 |
| Campaign tracker | 4 | Workflow | 5 |
| Threat modelling and strategy | 8, plus your planning role | Chat and workflow | 6 |

The pack also supplies shared artifact types, gates, the Sentinel target, ATT&CK data and log knowledge.

### Method inside "Hypothesis to rule"

```
Evidence -> Observation -> Hypothesis -> Abstraction map -> Telemetry map
         -> Detection points -> Rule package -> Review -> Funnel assessment
```

1. **Observation:** facts only, each linked to its span in the input.
2. **Hypothesis:** "if an adversary does X to achieve Y, Z must be observable", plus what would disprove it.
3. **Abstraction map:** for Windows, tool > managed code > OS API > RPC > network protocol, as in the article. For cloud (our extension), tool > SDK/CLI > API operation > permission > resource change. Each node is *verified*, *inferred* or *unknown*. The goal is to find where different tools converge.
4. **Telemetry map:** which nodes are collected, available but not collected, or invisible.
5. **Detection points:** compared on coverage, benign noise, telemetry and evasion effort. Deeper layers cover more but also match more legitimate activity, so the result is usually a layered set of rules.
6. **Rule package:** Sigma, KQL, documentation in the style of Palantir's ADS framework, triage steps, severity and tests.
7. **Funnel assessment:** readiness at Collection, Detection, Triage, Investigation and Remediation, and where this use case would clog. Alert volume is *unknown* unless measured.

**Agents:** extractor, behaviour analyst, telemetry analyst, rule engineer, adversarial reviewer.

**Patterns, not single commands.** A rule is labelled *behavioural* only if it does not rest solely on a tool name, hash, IP or literal command line, names the behaviour it covers, matches held-out variants and stays quiet on benign events. Otherwise it is kept but labelled *signature*. The reviewer writes the variants before the rule exists, and the rule engineer never sees them. Tests are tagged real, public or synthetic.

## Phases

### Phase 0: Agent and workflow engines

Both adapters, loop, tool gateway, masking, artifact store, workflow runtime, trace, limits, and a minimal interface to run, watch and approve.

**Done when:** a multi-step agent task runs on Claude *and* one OpenAI-compatible model; a killed run resumes without repeating finished steps; a run stops at its cost limit; fake identities and secrets planted in logs never appear in captured outgoing requests.

### Phase 1: Module engine

Registry, blueprint format, block library, import and compile flow, permissions, MCP client, and the two built-in tools.

**Done when:**
- You import a text skill you have never tried, and it becomes a working tab without writing code.
- Regex validator and log anonymizer can be enabled and disabled live, and a dependent module shows as *limited*.
- One MCP server is connected and its tool used by a module that was granted it, and refused to one that was not.
- A non-detection module runs on the same core.
- A test skill with hostile instructions and a script gains no undeclared access.

### Phase 2: Hypothesis to rule, and Rule review

1. Write the method as a `SKILL.md` and **import it through the Phase 1 flow**. This is the real test of the idea: gaps found here are fixed in the engine, not worked around.
2. **First case: Kerberoasting**, from one `Invoke-Kerberoast` command. The article gives the expected map: four tool entries, two Windows API paths converging at RPC, and Rubeus `asktgs` converging only at the network protocol.
3. Seed log knowledge: `SecurityEvent`, `SigninLogs`, `AuditLogs`, and Defender's `DeviceProcessEvents`, `DeviceNetworkEvents`, `DeviceLogonEvents`, `DeviceRegistryEvents`.
4. Validate Sigma, convert to KQL, and run it on the local Kusto emulator against positive, variant and benign events.
5. Export Sigma, KQL, a Sentinel analytics rule file and Markdown documentation.
6. Golden set of about 15 cases that you approve.

**Done when:** every golden case yields rules that convert, run and cite real fields; the Kerberoasting map matches the article; a deliberately brittle rule is labelled *signature*. The module format is then frozen as version 1.

**Known Sentinel limits:** the pySigma Kusto backend is solid for Defender tables, but its ASIM pipeline is beta, and its Azure Monitor pipeline is alpha with field mappings only for `SecurityEvent` and `SigninLogs`. We add our own mappings. The plugin directory lists no Sigma correlation support for it, so sequences and baselines are written as native KQL and marked as not portable. The emulator proves query logic, not Sentinel behaviour.

### Phase 3: Log knowledge base

Platform > log source > event > field > value, with relations, name mappings (Sigma, ASIM, Defender) and collection prerequisites. Paste a sample or add documents; the agent retrieves documentation and proposes entries; you approve. Each value is *documented*, *observed* or *inferred*, with source and date, and conflicts are shown.

### Phase 4: Threat report reader and Attack scenario designer

PDF, page or text in; techniques, command variations and an ordered graph out, each item linked to its passage. The canvas is editable, shows rule coverage per step, and imports and exports MITRE Attack Flow.

### Phase 5: Campaign tracker

A CVE, behaviour or command plus a period in; a deduplicated timeline of sightings out. Sources: web search, NVD, CISA KEV, vendor research, SigmaHQ, code search. "All instances" cannot be guaranteed, so each result states what was searched, what failed and what is out of reach.

### Phase 6: Threat modelling and strategy

An interview plus architecture import (text, diagram, Terraform/Bicep) leads to threats, abstraction maps, telemetry needs and a ranked rule package. The strategy view shows coverage by behaviour and layer, telemetry investments and a prioritised backlog.

### Phase 7: Visual workflow builder

Drag-and-drop editing of the same workflow files, with typed connections, step testing and "save as module".

### Phase 8: LogRhythm

Can move earlier, any time after Phase 2, since SIEM output sits behind one `SiemTarget` interface. It starts with a feasibility check: LogRhythm is not in the pySigma plugin directory. Vendor changelogs point to AI Engine rule management by API from SIEM 7.26, which I have not verified in detail.

## Technology and layout

| Choice | Reason |
|---|---|
| Python, FastAPI, Pydantic | pySigma is Python; one schema serves agents, API and gates |
| React, React Flow | Block-based tabs, editable graphs, and later the builder |
| Postgres + pgvector | Artifacts, run state, full text and vectors in one store |
| Local embedding model | Your documents are indexed on your machine |
| Docker | Database, Kusto emulator, script sandbox |

```
deforge/
  core/        agents/  workflows/  modules/  gateway/  mcp/
               artifacts/  knowledge/  privacy/  trace/  api/
  web/         shell/  blocks/  module-renderer/
  packs/
    detection/ modules/  artifact-types/  gates/  targets/  knowledge/
    sample/    the non-detection test module
  evals/
  docker-compose.yml
detections/    separate Git repository for your rules, docs and tests
```

**Why not build on Dify, Langflow or n8n:** they start from a workflow canvas. The heart of this product is turning skills into permissioned modules with code gates and local masking, which we would have to build around them anyway.

## Verification

- **Unit tests, written first:** loop, adapters, gateway, masking, workflow runtime, blueprint validation, dependency handling.
- **Integration:** full runs with a scripted fake model, so automated tests cost nothing.
- **Compiler evals:** about ten varied skills imported; score the share that install without manual fixes, and what had to be corrected.
- **Module evals:** on demand with a cost cap, scored per step.
- **Security tests:** masking leaks on captured traffic, hostile skills, hostile reports, changed MCP tool descriptions.
- **Browser test:** import, preview, install, run, send to another module, disable.
- **Your acceptance:** replay three past cases you solved by hand, and compare.

## Main risks

| Risk | Response |
|---|---|
| A platform with nothing useful on it | Real built-in tools in Phase 1 and the main module in Phase 2. No builder or marketplace before then |
| The wrong module format, set too early | It stays a draft until Phase 2 proves it on a demanding module |
| Vague skills compile into poor modules | The compiler asks instead of guessing; preview and trial run come before install |
| Plausible but wrong rules. In Microsoft's CTI-REALM benchmark the best model scored 0.637, and cloud tasks averaged 0.282 | Gates, execution, evidence labels and your approval |
| Own engine is more work than an SDK | Single user, one process plus Docker services, no distributed workers |
| Masking hides something the agent needs | Compare evals with and without masking on synthetic data |

## First steps after approval

1. You choose the project folder. I create the Git repository and save this document as the design.
2. I write the task-level plan for Phase 0 for your review, then build it.
3. Phase 1 and Phase 2 follow the same way: plan, review, build.

**Useful from you (nothing blocks the start):** which model providers you have keys for (Phase 0); two or three skills you would like to import, and the MCP servers you want first (Phase 1); the Sentinel tables you ingest and 10 to 15 past cases (Phase 2); your LogRhythm version (Phase 8).

## Sources

- SpecterOps: [Capability Abstraction](https://specterops.io/blog/2020/02/06/capability-abstraction/), [Funnel of Fidelity](https://specterops.io/blog/2019/11/20/introducing-the-funnel-of-fidelity/)
- Standards: [Agent Skills specification](https://agentskills.io/specification), [MCP Apps](https://modelcontextprotocol.io/extensions/apps/overview), [Attack Flow](https://github.com/center-for-threat-informed-defense/attack-flow), [ATT&CK updates](https://attack.mitre.org/resources/updates/)
- Security: [agent skill vulnerabilities](https://arxiv.org/html/2601.10338), [malicious agent skills](https://arxiv.org/html/2602.06547v1), [prompt injection design patterns](https://arxiv.org/abs/2506.08837)
- Detection tooling: [pySigma Kusto backend](https://github.com/AttackIQ/pySigma-backend-kusto), [plugin directory](https://github.com/SigmaHQ/pySigma-plugin-directory), [Kusto emulator](https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-overview), [CTI-REALM](https://arxiv.org/html/2603.13517v2), [LogRhythm API docs](https://developers.exabeam.com/logrhythm-siem/docs)