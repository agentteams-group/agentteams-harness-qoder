# AgentTeams Qoder Harness

Run the official Qoder Agent SDK as an independent AgentTeams runtime. Core owns Worker identity, public `task/v1` semantics, execution ownership, artifacts and delivery. This adapter owns the Qoder process, native tools/hooks, session mirror, Matrix transport and launch image.

Use this Harness for Docker Workers and team Leaders in unencrypted Matrix rooms. Task files use the public Task tools. Manager, direct image and file message ingress, AgentSpec packages, nested agents and asynchronous background tools are unavailable. See [validation by version](docs/acceptance.md).

## Runtime integration

- Consume the Controller-owned `agents/{workerIdentity}/runtime/runtime.yaml` and credential bindings. Select Leader/Worker from the projected role, not a model argument.
- Register the public role schema through `task_native.py` in an SDK-owned in-process MCP server. The actual discovered tool name is `mcp__agentteams__task`. Framework context remains outside model parameters. Coordination rounds expose only that tool.
- Verify coordination notifications against Controller records. Use shared Task preparation, execution-generation fencing, tool-operation journaling and immutable terminal receipts. Execution turns expose `Read`, `Write` and `Edit` within the allowed directories.

- Validate native file writes against the prepared Task output/scratch directories. Preserve native tool-use IDs. Read-only terminal errors can close with no effect; uncertain writes and interrupted calls remain pending verification.
- Reuse Core's durable Matrix input ledger and per-device cursor. Mirror SDK-committed transcript rows transactionally to a private SQLite file and object storage before recording native input commitment. Reuse a session only when the public descriptor matches its actual digest and current authority; otherwise reconstruct from shared context.
- Discover recoverable Tasks at startup without a new Matrix message. Saved replies use the public delivery-only path and deterministic transaction identity. The candidate includes the integration paths; real restart/switch acceptance remains open.
- Export actual SDK assistant-response and native tool-hook spans over OTLP HTTP when enabled. Keep prompt and tool bodies out of exported spans. Token counts come only from SDK usage; missing counts are not manufactured. Collector verification remains open.
- Publish native thinking and tool progress as shared `org.agentteams.run` blocks. Tool completion edits preserve the original call ID, target and start time. The initial preview retains the edit parameters. Task file targets keep their subdirectory under the prepared output directory even outside Git. Shell receipts require an admitted native command and a confirmed output change. Subscription mode still disables Shell. Progress is marked `org.agentteams.progress_only` so it cannot reopen another Agent's work.

## Qoder account subscription on Docker

Build against Core with `qoder-subscription` support, including its Worker CRD
and shared libraries. Set `AGENTTEAMS_QODER_SUBSCRIPTION_IMAGE` on the
Controller. Choose Qoder account subscription in Dashboard or ask for a
Qoder subscription Worker in a private Manager conversation. Open the link
on your phone and confirm on qoder.com. If the page has expired, request a
new link in the same card. Only the latest attempt can finish.

The bundled CLI owns sign-in. Each Worker UID has a private Docker volume.
Account mode uses the account default model (`auto`) directly. Signing out
stops the Worker process and deletes its local profile. It does not revoke
other devices or cancel billing. Shell tools are disabled in this mode.
File tools are restricted to workspace and prepared Task paths.

## Model and tool credentials

Only the official per-Worker account login is supported. Use the account default model for every SDK purpose. No custom model provider, gateway key or endpoint is passed to the model client. HTTP and SSE tools on the configured AgentTeams gateway origin may receive the dedicated MCP consumer credential. Other origins receive no such header.

## Build and tests

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
make test PYTHON=.venv/bin/python AT_SOURCE=/path/to/the/Core/candidate

# CONTROLLER_IMAGE must contain agt and role assets from the same Core candidate.
make build AT_CONTEXT=/path/to/the/Core/candidate \
  CONTROLLER_IMAGE=your-built-core-image \
  IMAGE=agentteams/agentteams-harness-qoder:local
```

The default named BuildKit `at` input is pinned to the Core commit in `Makefile`. A local context must contain the matching Core change. Do not push or select an unbuilt release tag. Build publication and certification are separate steps.

Opt-in real SDK probes use tiny synthetic requests and may consume account quota. They stub Controller effects and do not count as AT Task certification:

```sh
AT_SOURCE=/path/to/the/Core/candidate \
  .venv/bin/python tests/live_sdk_smoke.py --local-login

# Turn-adapter probe: Controller effects are stubbed.
# Use only with a dedicated test profile in QODER_CONFIG_DIR.
AT_SOURCE=/path/to/the/Core/candidate PYTHONPATH=/path/to/the/Core/candidate/shared/lib \
  .venv/bin/python tests/live_runtime_smoke.py

# Same stubbed-authority boundary, with actual SDK supplement/interruption handling.
AT_SOURCE=/path/to/the/Core/candidate PYTHONPATH=/path/to/the/Core/candidate/shared/lib \
  .venv/bin/python tests/live_runtime_smoke.py --steer
AT_SOURCE=/path/to/the/Core/candidate PYTHONPATH=/path/to/the/Core/candidate/shared/lib \
  .venv/bin/python tests/live_runtime_smoke.py --stop

# Real SDK question and tool denial, synthetic Human/Matrix/Controller only.
AT_SOURCE=/path/to/the/Core/candidate \
  .venv/bin/python tests/live_interaction_smoke.py --local-login

```

## Workspace prompts

When a Worker moves from another Harness with a migrated prompt, use a compatible versioned image. At the start of each turn the adapter fetches the committed prompt from the Controller. A failed read stops the turn. The adapter ignores old local identity and prompt files in this mode.

## Deployment boundary

Select `runtime: qoder-subscription` on a Docker Worker or Team Leader. The internal process name `qoder` is not a deployment option. The shared entrypoint reads role assets and restores the native transcript. Readiness requires Matrix sync and an available account model. A missing login never falls back to another provider.

Native permission requests use the shared `org.agentteams.approval` contract with `reply_format=com.agentteams.answer` and an opaque context ID. Dashboard buttons resume the exact request after room, sender, request and context checks. Approval, rejection, cancellation and expiry have separate receipts. The requesting Human or Team admin can answer; Agent senders cannot authorize side effects. The native `ask_human` MCP tool and external MCP form elicitation use shared question cards with validated, lossless answers. Coordination decision phases retain only their public Task tool.

Personal conversational turns advertise standard `com.agentteams.execution` states and consume `com.agentteams.control`. Stop persists its request before native interruption and reports `stopped` only after a terminal response with no unknown tool operation. Steer uses SDK `priority=next`, a stable Matrix-derived UUID, exact native input persistence and continued response reception. A queued native `attachment/queued_command` is verified by its source UUID and exact text. Accepted supplements retire only after persistence and consumption; uncertain interrupted operations remain fenced for verification. Late supplements remain ordinary follow-up input. Task cancellation remains owned by the public main Task. See [interaction fixes and measured boundaries](docs/interaction-alignment.md); full deployment/admission acceptance remains open.

Keep startup and runtime logs under the shared bounded runtime logger. Native/session/config changes belong here; public protocol changes belong in [Core](https://github.com/agentscope-ai/AgentTeams). The [Harness integration guide](https://github.com/agentscope-ai/AgentTeams/blob/main/docs/design/harness-integration-guide.md) defines the admission gates.

Licensed under Apache-2.0; see [LICENSE](LICENSE).

## Account-model validation

Task phases consume Core's minimal `model_context` projection and assigned Skill contents. A validated terminal Task tool result stops native continuation, with its exact receipt retained in the SDK transcript. The SDK joins MCP text parts; receipt verification parses only the leading JSON and matches the original tool call. Progress blocks and unaddressed Task-room messages are excluded from both new inputs and history. Prepared input/output file permissions are checked before accepting an SDK permission callback; other tools retain approval policy.

`tests/live_phase_completion_smoke.py` is opt-in and uses a real logged-in account with synthetic Core effects. It verifies native persistence and no model continuation, not end-to-end Task admission certification.

The matched Core contract is pinned to `fb7288ea5dd017117aa9081d6a9dd9722a51dbf0`; build the Controller/CLI and shared assets from that same revision. Local mixed normal and rework Tasks are separate from full admission certification.
