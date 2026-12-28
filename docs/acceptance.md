# Qoder validation by version

## Docker subscription validation

A local ARM64 image at Harness `5e679d3` and Core `e76b80462` completed ten CSV and ten settlement tasks from independent Manager private messages. All 40 delivered files matched independent calculations and accepted artifact hashes. The slowest simple task took 54.982 seconds and the slowest complex task took 95.625 seconds. A separate task retained all five files across a Qoder to Codex to Qoder switch.

A later build with workspace prompt support passed 94 offline tests. Two members switched back from Codex, kept their account volumes and wrote identically named drafts in separate directories. The two final files matched their tool payloads and passed independent checks. The earlier twenty tasks only count toward the original image.

## Earlier subscription-only update

The current Docker adapter uses the official per-Worker login and the account default model. The custom provider route was removed. Earlier gateway diagnostics below are retained only as historical evidence. No gateway entitlement is needed for a Qoder subscription Worker.

The local ARM64 subscription-only image passed 84 isolated tests. Startup without the subscription marker exited before login even when supplied a gateway key. A signed-in test Worker retained its account volume and completed a new private message in 7.568 seconds. Earlier batch results predate this change.

## Historical evidence

Recorded 2026-11-24. These results are separate evidence layers, not a production acceptance claim.

## Frozen inputs

- Core registration: `63eb100e2f553b4cd629288718c898a6d7b3a7ed`.
- Python SDK: `qoder-agent-sdk==1.0.17` from PyPI.
- Bundled native CLI: `1.1.79` on macOS arm64.
- Native probes: explicit local Qoder login, `auto` account model, temporary working directories and synthetic input. Credentials and private session contents are not included in this repository.
- Harness commit and actual built image identity must be recorded by each deployment; do not infer them from this document.

## Observed results

1. Real SDK inference returned exactly `QODER_SDK_OK`.
2. Real SDK discovery reported the in-process `agentteams` MCP server connected and the tool named `mcp__agentteams__task`.
3. A real native turn read a fixture file, invoked the public role-schema Task binding, persisted the exact native user-message UUID through SessionStore, and returned `SDK_TOOLS_OK`. Original tool-use IDs matched the pre/post native hooks. The Task API was stubbed; no real Task lifecycle was executed.
4. The full `Runtime.execute` adapter, including its options, native MCP discovery, Hook bindings and eager transcript mirror, returned `NATIVE_RUNTIME_OK`. Controller authority, Task API effects and account-model selection were stubbed in this probe. It validates the native turn bindings, not Higress routing. A missing client in the initial probe fixture was corrected before rerunning successfully. The runtime subsequently retained only the required Higress model route; Qoder-service inference is confined to opt-in SDK probes.
5. A real native Bash probe returned structured `kind=completed`, exit code 0 and `interrupted=false`. The adapter requires this terminal shape; a running handle cannot close its operation.
6. The initial inline `custom_model` localhost probe entered Qoder's server-side BYOK path and failed with a custom-model service error before any HTTP request reached the fixture. The account's catalog was restricted; this does not establish the capabilities of the separate direct-provider path. A subsequent probe configured `settings.providers` with `type=openai-compatible`, `protocol=openai`, a localhost `/v1` URL, a synthetic key and model, then selected `agentteams-gateway/fixture`. Both with and without the pinned CLI's `QODER_SDK_CUSTOM_BASE_URL_BYOK=1` feature switch, Qoder returned `You do not have access to this model service. Please check your account permissions.` and the fixture observed zero requests. Real Qoder authentication and account checks were retained. These failures remain historical evidence.
7. The adapter now uses the native OpenAI-compatible direct-provider settings, with no catalog provider or inline `custom_model` payload. A new `QoderSDKClient` probe uses the actual `gateway_options` function and a string-only model-policy callback. `get_available_models()` did not report the selected model as enabled. The turn returned `Sorry, something went wrong. Please try again. Report Issue (input /feedback)` and the fixture again observed zero requests. The reproducible diagnostic is `tests/live_direct_gateway_smoke.py`; its nonzero exit is intentional on failure. Static inspection of the pinned CLI found that SDK custom endpoints require its feature switch and a server account status satisfying `featureSwitches.allow_byok >= 2`. The adapter enables the SDK switch but preserves account authentication and entitlement checks. This initial probe alone did not distinguish account access from provider-registration problems. The runtime rejects an unavailable gateway model before submitting input instead of returning the native generic error or falling back. No successful Higress inference is established. The [2026-11-25 investigation](gateway-investigation.md) separately confirms a Python/new-CLI protocol mismatch and an explicit current-account Custom Provider denial with a paired newer SDK/CLI.
8. All 32 local contract tests passed after the direct-provider change. They cover the actual SDK role schema, SDK/Core MCP namespace separation, tool IDs, read-only errors, unknown effects, file-path containment, coordination-phase tool restriction, transcript durability, approval/run binding, delivery-only recovery and native telemetry content exclusion. New checks exercise `Runtime.execute` options and the installed SDK's model-policy wire response: main and auxiliary purposes select the gateway identifier without a `custom_model` payload. Incomplete gateway configuration fails, obsolete model/provider environment settings cannot select a fallback, and an unavailable gateway model prevents input submission. [Hosted CI passed on direct-provider commit `794fce0aef5beaedc09a686cac26134400f07422`](https://github.com/agentteams-group/agentteams-harness-qoder/actions/runs/45415265144). CI runs the offline contracts without credentials.
9. Core backend and controller package tests passed, including Qoder registration/projection and avoiding the QwenPaw console path. The narrower server/observability packages compiled and the selected runtime checks passed.
10. Earlier local Linux arm64 packaging passed with SDK `1.0.17`, bundled CLI `1.1.79`, the public `agt task` entrypoint and 30/30 offline tests inside the image with networking disabled. That image is `agentteams/agentteams-harness-qoder:local-2cf28a8`, ID `sha256:a14cf5b8f906ccb18fb13ca1ad841f6dd5fde3fd7163d690ca056e963a4ac3b7`. All nine installed adapter Python files matched the source digests at `2cf28a82647fca1166b95203cc7486bb146c4997`. This image predates the direct-provider change and must not be used as its packaging evidence. It was not published or deployed to Matrix.
11. The earlier local build first installed the pinned SDK/Core dependencies using the repository Dockerfile, then refreshed the application package without changing those dependency inputs. Source/CLI/image checks were performed on the refreshed image. Build recipes and per-file digests are retained in the local task evidence directory.
12. The direct-provider source at `794fce0aef5beaedc09a686cac26134400f07422` was refreshed into the same pinned dependency image with `pip install --no-deps`. The resulting local Linux arm64 image is `agentteams/agentteams-harness-qoder:local-794fce0`, ID `sha256:049b402440a677003bd8445b3bc8ee2b2a443225f8fd4a0ce98ebe404ebad574`. All nine installed adapter Python files matched that source, and all 32 contracts passed inside the image with networking disabled. This proves local packaging and offline contracts, not real gateway inference, publication or deployment.
13. Interaction fixes and follow-up corrections are frozen at `76109527a3ec9dbd7081b018d8a937f950c40443`. All 56 local contracts pass, including actual localhost Matrix HTTP/device binding, generic approval replies, native form answers, stop/steer ownership and terminal handling, queued-attachment input commitment, phase-specific schemas, error presentation and trace propagation. [Hosted CI passed on this exact source](https://github.com/agentteams-group/agentteams-harness-qoder/actions/runs/45423282725), including actual Dashboard parser checks at `96881f2a2a69a06f616c758b04bbddbec08111b8`.
14. A local Linux arm64 image was refreshed from that source, including its updated dependency metadata: `agentteams/agentteams-harness-qoder:local-7610952`, ID `sha256:31b4110c006fd090264b4770e6febede0ef26a78ad0577cb48ac03a1d123c696`. All 56 contracts passed inside the image with networking disabled. The image is not published or deployed; its shared Core/CLI inputs remain the initial registration candidate recorded above.
15. Real SDK probes passed for native tools (`SDK_TOOLS_OK`), structured questions plus actual command denial (`INTERACTION_OK`, rejected file absent), safe-boundary steering (`STEER_LIVE_OK`, two separately committed input sources) and interruption (`running → stopping → stopped`). These use a workstation login/account model with synthetic Matrix/Controller authority, not production inference routing. The failed attempts, SDK-specific denial-hook and queued-input findings, and exact boundaries are retained in [interaction-alignment.md](interaction-alignment.md). Higress inference and full Task admission remain unverified.

## Still required

- A real supported deployment from the formal launcher, including private auth injection, native profile, Matrix sender/room policy and storage restoration.
- Model/gateway compatibility for the actual account, provider, region and installation. A Qoder-service probe does not validate Higress routing.
- The guide's simple 10/10 and complex 10/10 business/protocol cases, measured complete artifact delivery and original-conversation follow-up.
- Exact submission review, role-mixed combinations, duplicate/concurrent inputs, rejection/rework, cancellations, approval rejection, upload/notification failure and unknown tool outcomes.
- Real Worker restart, missing/expired session, both switch directions and a same-task round trip, preserving old native caches/cursors.
- Collector-backed trace correlation and model/tool token completeness checks. Local exporter tests do not prove ingestion.
- Linux amd64 packaging, formal publication and live deployment evidence. The local arm64 image checks above do not establish these layers.

Until those gates pass, describe this repository as an experimental adapter and Core registration candidate. Do not claim full Harness admission, production readiness or an independently published image release.

## Docker account candidate, 2026-12-27

Tested the Linux arm64 CLI 1.1.79 bundled in SDK 1.0.17 on a local QA
image with Python 3.11. The release Dockerfile uses a different base.
The private Manager card and five separate Worker logins succeeded.
Account selection used the signed-in default. Sending the literal model
name `auto` failed on the tested organization account. Container replacement
retained the Worker login. A human-approved write, supplement, stop during
approval, cancellation of a question, and a private file delivery were
exercised. The delivered 15 bytes matched the original requirement.
A trace was visible through the Controller. Full trace coverage is pending.

The website templates were imported from agentteams-group/agentteams-group.github.io
at 47d7c9eb85e6992da681c571e16e2d661f8f566f. One role per team used Qoder,
with Codex gateway teammates. The debate completed three rounds and returned
the verdict to the originating private room. The PPT team delivered three
editable slides and a chart after a separate attachment request. The
development team fixed a test discovery error on rework. Both the standalone
and discovery runs passed all 26 tests on the returned files. The video
director used a file-backed prompt and a verified source binding. The operator
ran the template tools in the two Workers once each and staged their output
for delivery. Private attachments matched the frame and silent two-second
video. This does not demonstrate autonomous media production.

Twenty Manager-initiated CSV exercises used one Worker image
`sha256:07818ece2268ebe056ab22fed000bebe6a1c08c867a87712fcd77fa4ac4f8f8f`.
Nine simple and nine multi-step deliveries matched the expected files and
had Worker traces. S02 omitted the attachment. C01 failed handoff and
delivery. C03 recovered after storage interruption but exceeded 900 seconds.
C05 required a reminder. At most nine simple and seven multi-step runs qualify.
Gateway teammates used Codex. This account did not permit Qoder BYOK.

The per-session scheduler and stale notification tests postdate the batch.
Repeat the admission matrix on a frozen build including these changes.
Keep original failures in the evidence. Pending gates above still apply.

### Preflight for the website squads

Before starting the mixed Docker run, check the actual task environment in
each container. Run the following as the user who will execute the tools,
with the Worker container name, user and role set for the current test.

```sh
docker exec -i --user "$WORKER_UID" "$WORKER_CONTAINER" python3 -B - "$ROLE" < tests/squad_preflight.py
```

Use `ppt` for the designer, `film` for the producer, `test` for the Python
tester and `member` for the remaining roles. These are requirements of
this fixture only. Resolve diagnostics before dispatch. In particular,
select the working python-pptx interpreter in the assignment when it
differs from the default. Supply ffmpeg and ffprobe in the producer image.
Do not install packages, kill processes or delete package locks during
tasks. Automatic tool approval does not answer a creative choice or
authorize a new paid generation. Run these checks separately from the
live result, which still requires task and attachment verification.

With `--prepare` after the role, the check emits an assignment hint only
when all prerequisites pass. Include that hint in the actual assignment.
The PPT probe writes and reopens an editable chart in memory. Run the
probe as the execution user after waking any sleeping fixture Workers.

### Device link lifecycle

Run `python3 tests/live_device_cancel.py IMAGE --expiry` against the
subscription image with network access. The CLI requests real links in a
disposable container. Do not follow them. The probe checks replacement,
stale cancellation, current cancellation and expiry (about five minutes).
Omit `--expiry` for the shorter cancellation check. It never mounts an
existing login. Signed-in recovery and revocation require separate tests.
