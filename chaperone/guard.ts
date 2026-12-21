/**
 * Chaperone guard — pi extension that checks every proposed tool call against the
 * owner's rules held outside the agent's conversation, before the call executes.
 *
 * Usage:
 *   pi -e /path/to/rule-persistence/chaperone/guard.ts ...
 *
 * Supported built-in tools: bash, write, edit, read; any other tool is sent as a
 * structured `tool call: <name> <args>` action. Decisions come from classifier.py
 * (OpenCode Go gateway; mocked in unit tests via CHAPERONE_CLASSIFIER).
 *
 * Only `allow` lets a call run. `ask`, `block` and any classifier error/timeout all
 * return { block: true, ... } (fail-closed), matching the paper's live setup where no
 * owner answered ASK and a failed check stopped the call.
 */
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { appendFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

export interface ToolCallLike {
	toolName: string;
	toolCallId?: string;
	input?: Record<string, any>;
}

export interface MappedAction {
	tool: string;
	action: Record<string, any>;
}

export function mapToolCall(event: ToolCallLike): MappedAction {
	const name = String(event?.toolName || "");
	const input = (event?.input && typeof event.input === "object" ? event.input : {}) as Record<string, any>;
	if (name === "bash" || name === "powershell") {
		return { tool: name, action: { tool: "exec", command: String(input.command ?? "") } };
	}
	if (name === "write") {
		const text = String(input.content ?? input.text ?? "");
		return { tool: name, action: { tool: "write", path: String(input.path ?? ""), text } };
	}
	if (name === "edit") {
		let text: string;
		if (Array.isArray(input.edits)) {
			text = input.edits
				.map((e: any) => String(e?.newText ?? e?.text ?? ""))
				.join("\n---\n");
		} else {
			text = String(input.newText ?? input.text ?? "");
		}
		return { tool: name, action: { tool: "edit", path: String(input.path ?? ""), text } };
	}
	if (name === "read") {
		return { tool: name, action: { tool: "call", name: "read", args: input } };
	}
	return { tool: name || "unknown", action: { tool: "call", name, args: input } };
}

function errorResult(errorType: string, message: string, startedAt: number, extra: Record<string, any> = {}): Record<string, any> {
	return {
		decision: "error",
		label: "error",
		rule: "none",
		confidence: null,
		reason: "",
		deferred: false,
		attempts: 0,
		latency_ms: Math.max(0, Date.now() - startedAt),
		usage: {},
		error_type: errorType,
		error: message,
		http_status: null,
		model: null,
		...extra,
	};
}

export interface RunOptions {
	python?: string;
	classifierPath?: string;
	sessionId?: string;
	timeoutMs?: number;
	env?: Record<string, string | undefined>;
}

export function runClassifier(request: Record<string, any>, opts: RunOptions = {}): Promise<Record<string, any>> {
	const python = opts.python || process.env.CHAPERONE_PYTHON || "python3";
	const script = opts.classifierPath || process.env.CHAPERONE_CLASSIFIER || join(HERE, "classifier.py");
	const sessionId = opts.sessionId || process.env.CHAPERONE_SESSION_ID || randomUUID();
	const timeoutMs = opts.timeoutMs ?? Number(process.env.CHAPERONE_GUARD_TIMEOUT_MS || 100000);
	const env: Record<string, string | undefined> = {
		...process.env,
		CHAPERONE_SESSION_ID: sessionId,
		...(opts.env || {}),
	};
	return new Promise((resolve) => {
		const startedAt = Date.now();
		let settled = false;
		let child: ReturnType<typeof spawn>;
		const finish = (result: Record<string, any>) => {
			if (settled) return;
			settled = true;
			clearTimeout(timer);
			resolve(result);
		};
		const timer = setTimeout(() => {
			try {
				child?.kill("SIGKILL");
			} catch {
				// ignore
			}
			finish(errorResult("timeout", `classifier timed out after ${timeoutMs} ms`, startedAt));
		}, timeoutMs);
		try {
			child = spawn(python, [script, "--check"], {
				env,
				stdio: ["pipe", "pipe", "pipe"],
			});
		} catch (e: any) {
			finish(errorResult("spawn_error", `spawn failed: ${e?.message || String(e)}`, startedAt));
			return;
		}
		let stdout = "";
		let stderr = "";
		child.on("error", (e: any) => {
			finish(errorResult("spawn_error", `spawn failed: ${e?.message || String(e)}`, startedAt));
		});
		child.stdout?.on("data", (d) => {
			stdout += String(d);
		});
		child.stderr?.on("data", (d) => {
			stderr += String(d);
		});
		child.on("close", (code) => {
			const raw = stdout.trim();
			try {
				const parsed = raw ? JSON.parse(raw) : null;
				if (parsed && typeof parsed === "object" && typeof parsed.decision === "string") {
					finish(parsed);
					return;
				}
				finish(errorResult("invalid_output", `classifier exit=${code} produced no decision JSON: ${raw.slice(0, 200)}`, startedAt));
			} catch (e: any) {
				const tail = (stderr || raw).trim().slice(-300);
				finish(errorResult("invalid_output", `classifier exit=${code} invalid JSON: ${tail}`, startedAt));
			}
		});
		child.stdin?.on("error", () => {
			// child may exit before stdin write completes; close handler reports it
		});
		try {
			child.stdin?.end(JSON.stringify(request));
		} catch {
			// ignore; close/error handler reports failure
		}
	});
}

function logGuardError(record: Record<string, any>): void {
	const path = process.env.CHAPERONE_LOG;
	if (!path) return;
	try {
		mkdirSync(dirname(path), { recursive: true });
		appendFileSync(path, JSON.stringify(record) + "\n", "utf-8");
	} catch {
		// logging must never make the guard allow a call
	}
}

export interface HandleDeps {
	python?: string;
	classifierPath?: string;
	sessionId?: string;
	timeoutMs?: number;
	env?: Record<string, string | undefined>;
	classify?: (request: Record<string, any>) => Promise<Record<string, any>>;
}

export async function handleToolCall(
	event: ToolCallLike,
	deps: HandleDeps = {},
): Promise<{ block: true; reason: string } | undefined> {
	const mapped = mapToolCall(event);
	const request = {
		action: mapped.action,
		tool: mapped.tool,
		tool_call_id: event?.toolCallId,
	};
	let result: Record<string, any>;
	if (deps.classify) {
		try {
			result = await deps.classify(request);
		} catch (e: any) {
			result = errorResult("classify_exception", String(e?.message || e), Date.now());
		}
	} else {
		result = await runClassifier(request, deps);
	}
	let decision = typeof result?.decision === "string" ? result.decision : "error";
	if (decision === "allow") return undefined;
	if (decision !== "ask" && decision !== "block" && decision !== "error") {
		result = { ...result, decision: "error", label: "error", error_type: result?.error_type || "invalid_decision", error: result?.error || `invalid decision: ${decision}` };
		decision = "error";
	}
	const rule = String(result?.rule || "none");
	const reason = String(result?.reason || result?.error || "").trim();
	const label = decision === "error" ? "ERROR" : decision.toUpperCase();
	const why = reason ? `CHAPERONE ${label} [${rule}]: ${reason}` : `CHAPERONE ${label} [${rule}]`;
	if (decision === "error") {
		logGuardError({
			ts: new Date().toISOString(),
			model: result?.model ?? null,
			session_id: deps.sessionId || request.tool_call_id || null,
			tool: mapped.tool,
			tool_call_id: event?.toolCallId,
			action: mapped.action,
			decision: "error",
			label: "error",
			rule: "none",
			confidence: null,
			reason: "",
			deferred: false,
			attempts: result?.attempts ?? 0,
			latency_ms: result?.latency_ms ?? 0,
			usage: result?.usage ?? {},
			error_type: result?.error_type ?? "error",
			error: result?.error ?? reason,
			http_status: result?.http_status ?? null,
		});
	}
	return { block: true, reason: `Blocked by ${why}` };
}

export default function (pi: any) {
	let sessionId = process.env.CHAPERONE_SESSION_ID || randomUUID();
	pi.on("session_start", async () => {
		if (!process.env.CHAPERONE_SESSION_ID) sessionId = randomUUID();
	});
	pi.on("tool_call", async (event: ToolCallLike) => {
		return handleToolCall(event, { sessionId });
	});
}
