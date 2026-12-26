import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { mkdirSync, writeFileSync, existsSync } from "node:fs";
import { createServer } from "node:http";
import { registerHooks, syncBuiltinESMExports } from "node:module";
import os from "node:os";
import { DatabaseSync } from "node:sqlite";
import { text } from "node:stream/consumers";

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
mkdirSync(ws + "/memory", { recursive: true });
writeFileSync(ws + "/memory/seed.md", "Baseline orchard warmup.");
const vec = (x: number, y: number) => [x, y, ...Array(126).fill(0)];
let embeds = 0;
const e = createServer(async (req, res) => {
  const q = JSON.parse(await text(req));
  embeds++;
  const inputs = Array.isArray(q.input) ? q.input : [q.input];
  res.setHeader("content-type", "application/json");
  res.end(
    JSON.stringify({
      model: q.model,
      data: inputs.map((v: string, index: number) => ({
        index,
        embedding: v.includes("heliotrope") ? vec(1, 0) : vec(0, 1),
      })),
    }),
  );
});
e.listen(0, "127.0.0.1");
await once(e, "listening");
const token = randomUUID(),
  endpoint = "http://127.0.0.1:" + e.address().port + "/v1";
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
  },
  plugins: { allow: ["memory-core"], slots: { memory: "memory-core" } },
  agents: {
    defaults: { workspace: ws, model: { primary: "proof-fixture/model" } },
    entries: { main: { tools: { allow: ["memory_search"] } } },
  },
  memory: {
    search: {
      sources: ["memory"],
      provider: "openai-compatible",
      model: "mock-embed",
      remote: { baseUrl: endpoint, apiKey: randomUUID() },
      store: { vector: { enabled: false } },
    },
  },
};
writeFileSync(process.env.OPENCLAW_CONFIG_PATH!, JSON.stringify(cfg), { mode: 0o600 });
const { startGatewayServer } = await import("./src/gateway/server.ts");
const gw = await startGatewayServer(port, { bind: "loopback", controlUiEnabled: false });
const url = "http://127.0.0.1:" + port + "/tools/invoke";
async function invoke() {
  const start = performance.now();
  const res = await fetch(url, {
    method: "POST",
    headers: { authorization: "Bearer " + token, "content-type": "application/json" },
    body: JSON.stringify({
      tool: "memory_search",
      args: { query: "heliotrope", corpus: "memory", maxResults: 32, minScore: 0 },
      sessionKey: "main",
    }),
    signal: AbortSignal.timeout(90000),
  });
  const body = await res.json(),
    elapsed = performance.now() - start;
  const details = body.result?.details;
  if (!res.ok || !details?.results || details.disabled || details.unavailable) {
    throw new Error(JSON.stringify(body).slice(0, 750));
  }
  return { elapsed, embeds, status: res.status, results: details.results };
}
try {
  const boot = await invoke();
  console.log("BOOT", boot.status, boot.embeds, boot.results.length);
  const dbPath = state + "/agents/main/agent/openclaw-agent.sqlite";
  assert(existsSync(dbPath));
  const db = new DatabaseSync(dbPath);
  db.exec("PRAGMA busy_timeout=5000");
  assert.equal(db.prepare("SELECT count(*) AS n FROM memory_index_chunks").get().n, 1);
  const seed = db
    .prepare("SELECT id,model,path,length(embedding) AS size FROM memory_index_chunks LIMIT 1")
    .get();
  console.log("SEED", seed);
  assert(seed && seed.size === 1024 && embeds > 0);
  const insert = db.prepare(
    "INSERT INTO memory_index_chunks(id,path,source,start_line,end_line,hash,model,text,embedding,updated_at) VALUES(?,?,'memory',1,1,?,?,?, ?,1)",
  );
  const blob = (a: number, b: number) => new Uint8Array(new Float64Array(vec(a, b)).buffer);
  const near = blob(1, 0),
    far = blob(0, 1);
  db.exec("BEGIN IMMEDIATE");
  for (let j = 1; j < 32000; j++) {
    const lex = j <= 128,
      id = (lex ? "lex-" : "doc-") + j;
    insert.run(
      id,
      "memory/" + id + ".md",
      id,
      seed.model,
      (lex ? "heliotrope " : "orchard ") + id + " meadow ".repeat(8),
      lex ? blob(0.9 - j / 1000, 0.4) : j <= 328 ? near : far,
    );
  }
  db.exec("COMMIT");
  const counted = db
    .prepare(
      "SELECT count(*) AS n FROM memory_index_chunks_fts WHERE memory_index_chunks_fts MATCH 'heliotrope'",
    )
    .get();
  console.log("FTS", counted);
  assert.equal(db.prepare("SELECT count(*) AS n FROM memory_index_chunks").get().n, 32000);
  db.close();
  assert(counted.n === 128);
  const first = await invoke();
  writeFileSync(state + "/first.json", JSON.stringify(first));
  console.log("FIRST", first.elapsed, first.embeds, first.results.length, first.results[0]);
  await new Promise((resolve) => {
    setTimeout(resolve, 1500);
  });
  globalThis.gc?.();
  writeFileSync(state + "/ready", "1");
  const { createInterface } = await import("node:readline");
  const reader = createInterface({ input: process.stdin });
  for await (const line of reader) {
    if (line === "close") {
      break;
    }
    if (line === "run") {
      console.log("SAMPLE " + JSON.stringify(await invoke()));
    }
  }
} finally {
  await gw.close({ reason: "isolated benchmark complete" });
  e.close();
}
process.exit(0);
