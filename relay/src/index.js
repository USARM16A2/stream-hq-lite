// Passes problem reports from Stream HQ Lite on to one private Discord channel.
//
// The channel's address (DISCORD_WEBHOOK) is a secret of this Worker. It is never in the app, the repository, an answer or a log.
// Nothing from a report is kept here. Only the times of the last day's reports are, with a scrambled mark for each sender, to stop spam.
import {DurableObject} from "cloudflare:workers";

const SIZE = 200_000, HOUR = 3600_000;
const SENDER = {hour: 6, day: 20}, ALL = {hour: 40, day: 200};
const WEBHOOK = /^https:\/\/(?:canary\.|ptb\.)?discord(?:app)?\.com\/api\/(?:v\d+\/)?webhooks\/\d+\/[\w-]+$/;

const answer = (status, body) => Response.json(body, {status, headers: {"Cache-Control": "no-store"}});
const clean = (value, length) => typeof value === "string" ? value.replace(/\r\n?/g, "\n").replace(/[^\P{C}\n\t]/gu, "").trim().slice(0, length) : "";
const plain = text => text.replace(/[\\*_~`|>\[\]()#]/g, "\\$&");  // Discord shows it as typed

/** One counter for everybody, so the limits hold in every place the Worker runs. */
export class Limits extends DurableObject {
  constructor(state, env) {
    super(state, env);
    this.sql = state.storage.sql;
    this.sql.exec("CREATE TABLE IF NOT EXISTS sent (at INTEGER, who TEXT)");
  }
  allow(who) {
    const now = Date.now();
    this.sql.exec("DELETE FROM sent WHERE at < ?", now - 24 * HOUR);
    const count = (since, name) => this.sql.exec("SELECT COUNT(*) AS n FROM sent WHERE at > ? AND (? = '' OR who = ?)", since, name, name).one().n;
    if (count(now - HOUR, who) >= SENDER.hour || count(0, who) >= SENDER.day || count(now - HOUR, "") >= ALL.hour || count(0, "") >= ALL.day) return false;
    this.sql.exec("INSERT INTO sent VALUES (?, ?)", now, who);
    return true;
  }
}

async function mark(address, secret) {
  const home = address.includes(":") ? address.split(":").slice(0, 4).join(":") : address;  // one home has many IPv6 addresses
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  return [...new Uint8Array(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(home)))].slice(0, 12).map(b => b.toString(16).padStart(2, "0")).join("");
}

function message({what, who, version, details}) {
  const form = new FormData();
  form.set("payload_json", JSON.stringify({
    username: "Stream HQ Lite reports", allowed_mentions: {parse: []},
    embeds: [{title: "Problem report", color: 0xE6BD67, description: plain(what).slice(0, 4000), timestamp: new Date().toISOString(),
      fields: [{name: "Reach them", value: plain(who) || "Not given", inline: true}, {name: "Version", value: plain(version) || "Unknown", inline: true}]}]}));
  form.set("files[0]", new Blob([`What happened:\n${what}\n\nReach me: ${who || "not given"}\n\n----------\n${details}`], {type: "text/plain; charset=utf-8"}), "problem-report.txt");
  return form;
}

async function post(webhook, report) {
  for (let turn = 0; turn < 3; turn++) {
    let reply;
    try { reply = await fetch(webhook + "?wait=true", {method: "POST", body: message(report)}); } catch { return false; }  // it may have arrived, so not again
    if (reply.ok) return true;
    console.log("Discord answered", reply.status);
    if (reply.status !== 429) return false;
    const wait = Number(reply.headers.get("Retry-After")) || 1;
    if (wait > 5) return false;
    await new Promise(done => setTimeout(done, wait * 1000));
  }
  return false;
}

export default {
  async fetch(request, env) {
    const webhook = (env.DISCORD_WEBHOOK || "").trim(), ready = WEBHOOK.test(webhook);
    if (request.method === "GET") return new Response(ready ? "Problem reports are ready." : "The Discord address (DISCORD_WEBHOOK) is missing or isn't a webhook address.", {status: ready ? 200 : 503});
    if (request.method !== "POST" || request.headers.get("X-Stream-HQ") !== "1") return answer(403, {error: "not allowed"});
    if (Number(request.headers.get("Content-Length")) > SIZE) return answer(413, {error: "too big"});
    const text = await request.text();
    if (text.length > SIZE) return answer(413, {error: "too big"});
    let body;
    try { body = JSON.parse(text); } catch { return answer(400, {error: "not a report"}); }
    const report = {what: clean(body?.what, 2000), who: clean(body?.who, 100), version: clean(body?.version, 20), details: clean(body?.details, SIZE)};
    if (!report.what) return answer(400, {error: "not a report"});
    if (!ready) return answer(503, {error: "not set up"});
    const limits = env.LIMITS.get(env.LIMITS.idFromName("all"));
    if (!await limits.allow(await mark(request.headers.get("CF-Connecting-IP") || "", webhook))) return answer(429, {error: "too many"});
    return await post(webhook, report) ? answer(200, {ok: true}) : answer(502, {error: "not delivered"});
  },
};
