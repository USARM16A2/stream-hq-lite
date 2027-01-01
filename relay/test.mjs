// Runs the real Worker in Cloudflare's local runtime. Discord is a stand-in, so nothing leaves this computer.
import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {readFileSync} from "node:fs";
const {Miniflare, Response, convertV4MiniflareOptions} = createRequire(createRequire(import.meta.url).resolve("wrangler"))("miniflare");

const hook = "https://discord.com/api/webhooks/123/abc-DEF_9", posts = [];
let discord = () => new Response("{}", {status: 200});
const start = webhook => new Miniflare(convertV4MiniflareOptions({modules: true, script: readFileSync(new URL("src/index.js", import.meta.url), "utf8"), compatibilityDate: "2026-09-01",
  durableObjects: {LIMITS: {className: "Limits", useSQLite: true}}, bindings: {DISCORD_WEBHOOK: webhook},
  outboundService: async request => { posts.push({url: request.url, form: await request.formData()}); return discord(); }}));
const send = (app, body, from = "1.2.3.4", more = {}) => app.dispatchFetch("http://relay/", {method: "POST", body: typeof body === "string" ? body : JSON.stringify(body),
  headers: {"X-Stream-HQ": "1", "CF-Connecting-IP": from, ...more}});
const good = {what: "It broke @everyone [x](https://e.example)", who: "me_1", version: "1.9.7", details: "Log:\nline é"};

let app = start(hook);
try {
  assert.equal(await (await app.dispatchFetch("http://relay/")).text(), "Problem reports are ready.");
  let reply = await send(app, good);
  assert.equal(reply.status, 200); assert.deepEqual(await reply.json(), {ok: true});
  assert.equal(posts[0].url, hook + "?wait=true");
  const sent = JSON.parse(posts[0].form.get("payload_json")), file = posts[0].form.get("files[0]");
  assert.deepEqual(sent.allowed_mentions, {parse: []}); assert.equal(sent.embeds[0].description, "It broke @everyone \\[x\\]\\(https://e.example\\)");
  assert.deepEqual(sent.embeds[0].fields.map(f => f.value), ["me\\_1", "1.9.7"]);
  assert.equal(file.name, "problem-report.txt"); assert.match(await file.text(), /^What happened:\nIt broke[^]*Reach me: me_1[^]*Log:\nline é$/);

  for (const [body, more, status] of [["{", {}, 400], ["null", {}, 400], [{what: "  "}, {}, 400], [{what: 5}, {}, 400], [good, {"X-Stream-HQ": "0"}, 403], [{...good, details: "x".repeat(200_001)}, {}, 413]])
    assert.equal((await send(app, body, "9.9.9.9", more)).status, status);
  assert.equal((await app.dispatchFetch("http://relay/", {method: "PUT", body: "x"})).status, 403);
  assert.equal(posts.length, 1);

  // A sender gets 6 an hour, and others still get through. IPv6 addresses of one home count as one sender.
  for (let i = 0; i < 5; i++) assert.equal((await send(app, good)).status, 200);
  assert.equal((await send(app, good)).status, 429); assert.equal(posts.length, 6);
  for (let i = 0; i < 6; i++) assert.equal((await send(app, good, `2001:db8:1:2::${i}`)).status, 200);
  assert.equal((await send(app, good, "2001:db8:1:2:5::9")).status, 429); assert.equal((await send(app, good, "2001:db8:1:3::1")).status, 200);

  // Busy Discord: waits and tries again. Other troubles are told to the app, without the address.
  let turn = 0; discord = () => turn++ ? new Response("{}") : new Response("{}", {status: 429, headers: {"Retry-After": "0.2"}});
  assert.equal((await send(app, good, "5.5.5.1")).status, 200); assert.equal(turn, 2);
  for (const bad of [() => new Response("", {status: 429, headers: {"Retry-After": "900"}}), () => new Response("gone", {status: 404})]) {
    discord = bad; reply = await send(app, good, "5.5.5.2"); assert.equal(reply.status, 502); assert.doesNotMatch(await reply.text(), /webhook|abc-DEF/);
  }
  // Everybody together: 40 an hour.
  discord = () => new Response("{}"); const before = posts.length; let through = 0;
  for (let i = 0; i < 45; i++) through += (await send(app, good, `7.7.7.${i}`)).status === 200;
  assert.equal(through, posts.length - before); assert.equal(through, 40 - 16); assert.equal((await send(app, good, "8.8.8.8")).status, 429);
} finally { await app.dispose(); }

for (const wrong of ["", "https://evil.example/api/webhooks/1/a", "http://discord.com/api/webhooks/1/a"]) {
  app = start(wrong); const count = posts.length;
  try { assert.equal((await app.dispatchFetch("http://relay/")).status, 503); assert.equal((await send(app, good)).status, 503); assert.equal(posts.length, count); } finally { await app.dispose(); }
}
console.log("All relay checks passed.");
