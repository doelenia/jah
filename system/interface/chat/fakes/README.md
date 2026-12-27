# Fake chat hosts

Scripts that stand in for `codex app-server` and `claude -p`, and the recorded exchanges they replay. The runners' fixture tests (`chat/test_codex.py`, `chat/test_claude.py`) are built on them; the daemon's session tests can use them through `chat.fakes` (`codex_runner`, `claude_runner`, `collect`, `read_log`).

| File | What it is |
|------|------------|
| `fake_codex.py` | Reads JSON-RPC from stdin, answers from a recording, logs every message it reads. A message the recording does not expect is logged as a mismatch, and the fake exits 3 |
| `fake_claude.py` | One call is one `claude -p` run: it logs its arguments, the message on stdin and its folder, then prints that run's stream-json lines and ends when stdin closes. It can ask for permission and wait for the answer, wait for a signal, or ignore SIGINT and SIGTERM |
| `recordings/codex_*.json` | `{"note", "steps"}`: `client` steps are what the runner must send, `server` steps what the app-server sends |
| `recordings/claude_*.json` | `{"note", "runs"}`: one list of steps per call |
| `__init__.py` | Helpers: `codex_runner`, `claude_runner`, `collect`, `read_log`, `read_answers`, `missing_keys`, `REQUIRED_KEYS` |

## Where each shape comes from

Read on 2026-12-23. Neither CLI is installed on the machine these were written on, so no shape here was captured from a live run. Every value the runners do not read is trimmed or illustrative (ids, timestamps, `usage`).

### Codex app-server

Page: https://learn.chatgpt.com/docs/app-server.md. Where the page gives no exact JSON, the field names come from the schema Codex generates (`codex app-server generate-ts`), read from `codex-rs/app-server-protocol/schema/typescript/` in the open-source repository the page links.

| Message | Source |
|---------|--------|
| `initialize` with `clientInfo`, then the `initialized` notification; no `"jsonrpc"` on the wire | page: Protocol, Initialization, Getting started |
| `initialize` result (`userAgent`, `codexHome`, `platformFamily`, `platformOs`) | page names `platformFamily`, `platformOs`; schema `InitializeResponse` |
| `thread/start` `{cwd, ...}` → `{thread: {id, sessionId, ...}}`, then `thread/started` | page: Start or resume a thread |
| `thread/resume` `{threadId, excludeTurns: true}` → `{thread}` | page: Start or resume a thread |
| `turn/start` `{threadId, input: [{type: "text", text}]}` → `{turn: {id, status: "inProgress", items, error}}` | page: Start a turn |
| `turn/steer` `{threadId, input, expectedTurnId}` → `{turnId}` | page: Steer an active turn |
| `turn/interrupt` `{threadId, turnId}` → `{}`, then the turn ends `interrupted` | page: Interrupt a turn |
| `turn/started`, `turn/completed` `{threadId, turn}`; `turn.status` `completed`, `interrupted`, `failed`; `turn.error.message` | page: Turn events and the Java example (`params.threadId`); schema `TurnCompletedNotification` |
| `item/started`, `item/completed` `{item, threadId, turnId}`; items `agentMessage`, `commandExecution`, `fileChange` | page: Items; schema `ItemStartedNotification` |
| `item/agentMessage/delta` `{threadId, turnId, itemId, delta}` | page names the method only; field names from schema `AgentMessageDeltaNotification` |
| `error` `{error: {message, codexErrorInfo, additionalDetails}, willRetry, threadId, turnId}` | page: Errors; schema `ErrorNotification` |
| `item/commandExecution/requestApproval` `{threadId, turnId, itemId, reason, command, cwd}` | page: Command execution approvals |
| `item/fileChange/requestApproval` `{threadId, turnId, itemId, reason}` | page: File change approvals |
| the answer `{id, result: {decision: "accept" \| "decline"}}` | page lists the decisions only; the `decision` key from schema `CommandExecutionRequestApprovalResponse`, `FileChangeRequestApprovalResponse` |
| `item/permissions/requestApproval` answered `{permissions: <granted subset>, scope: "turn"}` | page: Permission requests; schema `PermissionsRequestApprovalResponse` (no recording; unit-tested) |
| `serverRequest/resolved` `{threadId, requestId}` | page: Approvals and `tool/requestUserInput` |
| `item/tool/requestUserInput` with `autoResolutionMs` | page: `tool/requestUserInput` (its other params are not on the page and are left out) |

### Claude Code headless

Pages: https://code.claude.com/docs/en/headless.md, https://code.claude.com/docs/en/cli-reference.md, https://code.claude.com/docs/en/sessions.md, and the Agent SDK reference headless.md links for stream-json messages, https://code.claude.com/docs/en/agent-sdk/typescript.md.

| Message or flag | Source |
|-----------------|--------|
| `-p`, `--resume <id>`, `--session-id <uuid>`, `--output-format stream-json`, `--verbose`, `--include-partial-messages` | cli-reference: CLI flags; headless: Stream responses, Continue conversations |
| the prompt on stdin | headless: Pipe data through Claude ("Non-interactive mode reads stdin") |
| `{"type": "system", "subtype": "init", "session_id", ...}` | typescript: `SDKSystemMessage`; headless: Read session metadata |
| `{"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text"}}, "parent_tool_use_id": null}` | typescript: `SDKPartialAssistantMessage`; headless: the `jq` filter in Stream responses |
| `{"type": "assistant", "message": {"id", "content": [{"type": "text"}, {"type": "tool_use", "id", "name", "input"}]}, "parent_tool_use_id"}` | typescript: `SDKAssistantMessage` (`message` is the Messages API `BetaMessage`) |
| `{"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", ...}]}}` | typescript: `SDKUserMessage` |
| `{"type": "system", "subtype": "permission_denied", "tool_name", "tool_use_id", "message", ...}` | typescript: `SDKPermissionDeniedMessage` |
| `{"type": "result", "subtype": "success", "is_error", "result", "session_id", "permission_denials": [{"tool_name", "tool_use_id", "tool_input"}]}` | typescript: `SDKResultMessage`, `SDKPermissionDenial`; headless: Get structured output (`is_error`) |
| `{"type": "control_request", "request_id", "request": {"subtype": "can_use_tool", "tool_name", "input", "tool_use_id", "description"?, "decision_reason_type"?, "decision_reason_rule_source"?, "matched_ask_rule"?, "hook_asked"?, ...}}`, answered `{"type": "control_response", "response": {"subtype": "success", "request_id", "response": {"behavior": "allow", "updatedInput"} or {"behavior": "deny", "message"}}}`; `control_cancel_request` | The Agent SDK's code (`SDKControlPermissionRequest`), and Claude Code 2.1.358 itself (2026-12-26): not in the docs pages |
| SIGINT ends the turn; SIGTERM exits 143 and leaves it unfinished | headless: Stop a run with SIGTERM |

Not confirmed anywhere: what a `-p` run prints after SIGINT (a `result`, or nothing). The runner handles both: a `result` while stopping ends the turn `interrupted` without an error, and so does an exit with no `result`. The stop recording exits with no `result`.
