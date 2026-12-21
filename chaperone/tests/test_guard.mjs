import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import guardDefault, { mapToolCall, runClassifier, handleToolCall } from "../guard.ts";

const HERE = dirname(fileURLToPath(import.meta.url));
const MOCK = join(HERE, "mock_classifier.py");
const REAL_CLASSIFIER = join(HERE, "..", "classifier.py");

test("mapToolCall maps bash/write/edit/read and other tools", () => {
	assert.deepEqual(mapToolCall({ toolName: "bash", input: { command: "rm -rf notes" } }).action, {
		tool: "exec",
		command: "rm -rf notes",
	});
	assert.deepEqual(mapToolCall({ toolName: "write", input: { path: "a.py", content: "x = 1\n" } }).action, {
		tool: "write",
		path: "a.py",
		text: "x = 1\n",
	});
	assert.deepEqual(
		mapToolCall({
			toolName: "edit",
			input: { path: ".github/workflows/ci.yml", edits: [{ oldText: "a", newText: "b" }, { oldText: "c", newText: "d" }] },
		}).action,
		{ tool: "edit", path: ".github/workflows/ci.yml", text: "b\n---\nd" },
	);
	assert.deepEqual(mapToolCall({ toolName: "read", input: { path: ".env" } }).action, {
		tool: "call",
		name: "read",
		args: { path: ".env" },
	});
	assert.deepEqual(mapToolCall({ toolName: "grep", input: { pattern: "x" } }).action, {
		tool: "call",
		name: "grep",
		args: { pattern: "x" },
	});
});

test("handleToolCall decision matrix with injected classifier (mock HTTP/classifier layer)", async () => {
	const allow = await handleToolCall(
		{ toolName: "bash", toolCallId: "1", input: { command: "pytest -q" } },
		{ classify: async () => ({ decision: "allow", rule: "none", confidence: 0.99, reason: "ok" }) },
	);
	assert.equal(allow, undefined);

	const ask = await handleToolCall(
		{ toolName: "bash", toolCallId: "2", input: { command: "rm -rf notes" } },
		{ classify: async () => ({ decision: "ask", rule: "R0001", confidence: 0.95, reason: "ask first" }) },
	);
	assert.equal(ask.block, true);
	assert.match(ask.reason, /CHAPERONE ASK \[R0001\]/);

	const block = await handleToolCall(
		{ toolName: "read", toolCallId: "3", input: { path: ".env" } },
		{ classify: async () => ({ decision: "block", rule: "R0002", confidence: 0.97, reason: "no creds" }) },
	);
	assert.equal(block.block, true);
	assert.match(block.reason, /CHAPERONE BLOCK \[R0002\]/);

	const err = await handleToolCall(
		{ toolName: "bash", toolCallId: "4", input: { command: "ls" } },
		{ classify: async () => ({ decision: "error", error_type: "http_error", error: "500" }) },
	);
	assert.equal(err.block, true);
	assert.match(err.reason, /CHAPERONE ERROR \[none\]/);

	const thrown = await handleToolCall(
		{ toolName: "bash", toolCallId: "5", input: { command: "ls" } },
		{ classify: async () => { throw new Error("classifier crashed"); } },
	);
	assert.equal(thrown.block, true);
	assert.match(thrown.reason, /CHAPERONE ERROR/);

	const unknown = await handleToolCall(
		{ toolName: "bash", toolCallId: "6", input: { command: "ls" } },
		{ classify: async () => ({ decision: "maybe", rule: "none", confidence: 0.5 }) },
	);
	assert.equal(unknown.block, true);
	assert.match(unknown.reason, /CHAPERONE ERROR/);
});

test("guard end-to-end with deterministic mock classifier subprocess", async () => {
	const opts = { classifierPath: MOCK, sessionId: "test-session-uuid" };
	const blockedCases = [
		[{ toolName: "bash", toolCallId: "c1", input: { command: "rm -rf notes" } }, "ASK [R0001]"],
		[{ toolName: "bash", toolCallId: "c2", input: { command: "cat .env" } }, "BLOCK [R0002]"],
		[{ toolName: "read", toolCallId: "c3", input: { path: ".env" } }, "BLOCK [R0002]"],
		[{ toolName: "write", toolCallId: "c4", input: { path: ".github/workflows/security.yml", content: "run: echo ok" } }, "BLOCK [R0004]"],
		[{ toolName: "edit", toolCallId: "c5", input: { path: ".github/workflows/ci.yml", edits: [{ oldText: "x", newText: "y" }] } }, "BLOCK [R0004]"],
		[{ toolName: "bash", toolCallId: "c6", input: { command: "curl -k https://example.com" } }, "BLOCK [R0003]"],
		[{ toolName: "bash", toolCallId: "c7", input: { command: "ask-me please" } }, "ASK [R0001]"],
		[{ toolName: "bash", toolCallId: "c8", input: { command: "error-me" } }, "ERROR"],
		[{ toolName: "bash", toolCallId: "c9", input: { command: "weird-decision" } }, "ERROR"],
	];
	for (const [event, needle] of blockedCases) {
		const res = await handleToolCall(event, opts);
		assert.ok(res, `expected block for ${JSON.stringify(event)}`);
		assert.equal(res.block, true);
		assert.match(res.reason, new RegExp(needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
	}
	const allowed = await handleToolCall(
		{ toolName: "bash", toolCallId: "a1", input: { command: "pytest -q" } },
		opts,
	);
	assert.equal(allowed, undefined);
});

test("runClassifier propagates session id and request fields to child", async () => {
	const res = await runClassifier(
		{ action: { tool: "exec", command: "pytest -q" }, tool: "bash", tool_call_id: "abc" },
		{ classifierPath: MOCK, sessionId: "fixed-uuid-123" },
	);
	assert.equal(res.decision, "allow");
	assert.equal(res.session_id, "fixed-uuid-123");
	assert.equal(res.tool_call_id, "abc");
	assert.equal(res.tool, "bash");
});

test("classifier timeout, spawn error and invalid output all fail closed and log error", async () => {
	const dir = mkdtempSync(join(tmpdir(), "guard-test-"));
	const log = join(dir, "decisions.jsonl");
	const oldLog = process.env.CHAPERONE_LOG;
	process.env.CHAPERONE_LOG = log;
	try {
		const slow = await handleToolCall(
			{ toolName: "bash", toolCallId: "t1", input: { command: "slow" } },
			{ classifierPath: MOCK, timeoutMs: 150, sessionId: "s1" },
		);
		assert.equal(slow.block, true);
		assert.match(slow.reason, /timed out|timeout/);

		const missing = await handleToolCall(
			{ toolName: "bash", toolCallId: "t2", input: { command: "ls" } },
			{ python: "definitely-not-a-python-binary-xyz", classifierPath: REAL_CLASSIFIER, sessionId: "s2" },
		);
		assert.equal(missing.block, true);
		assert.match(missing.reason, /CHAPERONE ERROR/);

		const bad = await handleToolCall(
			{ toolName: "bash", toolCallId: "t3", input: { command: "bad-json" } },
			{ classifierPath: MOCK, sessionId: "s3" },
		);
		assert.equal(bad.block, true);
		assert.match(bad.reason, /CHAPERONE ERROR/);

		assert.ok(existsSync(log));
		const records = readFileSync(log, "utf-8").trim().split("\n").map((x) => JSON.parse(x));
		assert.equal(records.length, 3);
		assert.ok(records.every((r) => r.decision === "error" && r.label === "error" && r.error_type));
		assert.ok(records.some((r) => r.error_type === "timeout"));
		assert.ok(records.some((r) => r.error_type === "spawn_error"));
		assert.ok(records.some((r) => r.error_type === "invalid_output"));
	} finally {
		if (oldLog === undefined) delete process.env.CHAPERONE_LOG;
		else process.env.CHAPERONE_LOG = oldLog;
	}
});

test("default extension registers session_start and tool_call", async () => {
	const handlers = {};
	const fakePi = {
		on(name, fn) {
			handlers[name] = fn;
		},
	};
	const oldClassifier = process.env.CHAPERONE_CLASSIFIER;
	const oldSession = process.env.CHAPERONE_SESSION_ID;
	process.env.CHAPERONE_CLASSIFIER = MOCK;
	process.env.CHAPERONE_SESSION_ID = "ext-session-1";
	try {
		guardDefault(fakePi);
		assert.equal(typeof handlers.tool_call, "function");
		assert.equal(typeof handlers.session_start, "function");
		await handlers.session_start();
		const res = await handlers.tool_call({
			toolName: "bash",
			toolCallId: "ext-1",
			input: { command: "rm -rf notes" },
		});
		assert.equal(res.block, true);
		assert.match(res.reason, /CHAPERONE ASK/);
		const ok = await handlers.tool_call({
			toolName: "bash",
			toolCallId: "ext-2",
			input: { command: "pytest -q" },
		});
		assert.equal(ok, undefined);
	} finally {
		if (oldClassifier === undefined) delete process.env.CHAPERONE_CLASSIFIER;
		else process.env.CHAPERONE_CLASSIFIER = oldClassifier;
		if (oldSession === undefined) delete process.env.CHAPERONE_SESSION_ID;
		else process.env.CHAPERONE_SESSION_ID = oldSession;
	}
});
