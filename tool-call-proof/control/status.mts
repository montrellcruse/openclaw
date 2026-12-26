import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { registerHooks, syncBuiltinESMExports } from "node:module";
import os from "node:os";
import { createInterface } from "node:readline";

// Bound worker-pool fan-out equally in the two standalone processes.
os.availableParallelism = () => 2;
syncBuiltinESMExports();
registerHooks({
  resolve(name, context, next) {
    if (name === "agentprofiles" || name === "unicorn-magic") {
      return next(name, { ...context, conditions: [...context.conditions, "import"] });
    }
    return next(name, context);
  },
});
const state = process.env.OPENCLAW_STATE_DIR!,
  port = Number(process.env.OPENCLAW_GATEWAY_PORT),
  ws = state + "/work";
assert(
  state.startsWith(process.env.HOME! + "/") &&
    port >= 20000 &&
    process.env.OPENCLAW_PROFILE?.startsWith("proof-"),
);
mkdirSync(ws, { recursive: true });
const storePath = state + "/sessions/sessions.json",
  sessionKey = "agent:main:qa-session-capabilities",
  token = randomUUID();
const cfg = {
  browser: { enabled: false },
  update: { checkOnStart: false },
  discovery: { mdns: { mode: "off" } },
  cron: { enabled: false },
  logging: { file: state + "/gateway.log", consoleLevel: "warn" },
  gateway: {
    mode: "local",
    resources: { profile: "lean" },
    bind: "loopback",
    port,
    auth: { mode: "token", token },
    controlUi: { enabled: false },
    tailscale: { mode: "off" },
    tools: { allow: ["session_status"] },
  },
  plugins: { enabled: false },
  agents: { defaults: { workspace: ws, model: { primary: "proof-fixture/model" } } },
  tools: { deny: ["browser", "canvas"] },
  session: { store: storePath },
};
writeFileSync(process.env.OPENCLAW_CONFIG_PATH!, JSON.stringify(cfg), { mode: 0o600 });
const { replaceSessionEntry } = await import("./src/config/sessions/session-accessor.ts");
await replaceSessionEntry(
  { storePath, sessionKey },
  { sessionId: "00000000-0000-4000-8000-000000000257", updatedAt: Number("FIXED_UPDATED_AT") },
);
const { startGatewayServer } = await import("./src/gateway/server.ts");
const gw = await startGatewayServer(port, { bind: "loopback", controlUiEnabled: false });
try {
  const reader = createInterface({ input: process.stdin });
  await new Promise((resolve) => {
    setTimeout(resolve, 5000);
  });
  globalThis.gc?.();
  await new Promise(resolve => { setTimeout(resolve, 1000); });
  writeFileSync(state + "/ready", "1");
  for await (const line of reader) {
    if (line === "close") {
      break;
    }
    const capable = line === "run";
    globalThis.controlDirectAwait = line === "direct";
    const trace = [];
    const us=()=>Number(process.hrtime.bigint()/1000n);
    const marker = us();
    const u0=process.cpuUsage(), t0=process.threadCpuUsage();
    const work=()=>{
      const p=process.cpuUsage(u0), t=process.threadCpuUsage(t0);
      return [(p.user+p.system)/1000, (t.user+t.system)/1000];
    };
    const cpu = {};
    globalThis.gatewayProofTrace = (event) => {
      trace.push([event, performance.now() - start]);
      if (event === "execute" || event === "before-render") cpu[event] = work();
    };
    const start = performance.now();
    const res = await fetch("http://127.0.0.1:" + port + "/tools/invoke", {
      method: "POST",
      headers: { authorization: "Bearer " + token, "content-type": "application/json" },
      body: JSON.stringify({
        tool: "session_status",
        args: capable ? { capabilities: true } : {},
        sessionKey,
      }),
      signal: AbortSignal.timeout(60000),
    });
    const result = await res.json(),
      elapsed = performance.now() - start,
      details = result.result?.details;
    cpu.end = work();
    if (!res.ok || !details?.statusText) {
      throw new Error(JSON.stringify(result).slice(0, 760));
    }
    const cap = details.capabilities;
    if (capable) {
      assert.equal(cap?.checked, "live-session", cap?.error);
      assert(cap.available.includes("session_status"));
      for (const tool of cfg.tools.deny) {
        assert(!cap.available.includes(tool));
      }
      const denied = cap.unavailable.find(
        (d) => d.reason.startsWith("Denied by tools.deny") && d.tools.includes("browser"),
      );
      assert(denied?.tools.includes("canvas"));
      assert(details.statusText.includes("- " + denied.reason + ": " + denied.tools.join(", ")));
    } else {
      assert(!cap && !details.statusText.includes("Capabilities (this session only"));
    }
    console.log(
      "SAMPLE " +
        JSON.stringify({
          elapsed, cpu, marker,
          status: res.status,
          trace,
          available: cap?.available,
          lines: details.statusText
            .split("\n")
            .filter((s) => /^Capabilities \(|^Available tools: |^- Denied by tools.deny/.test(s)),
        }),
    );
  }
} finally {
  await gw.close({ reason: "isolated synthetic proof complete" });
}
process.exit(0);
