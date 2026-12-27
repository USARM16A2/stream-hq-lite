"use strict";
const $ = (s, root = document) => root.querySelector(s), $$ = (s, root = document) => [...root.querySelectorAll(s)];
const el = (tag, text = "", cls = "") => Object.assign(document.createElement(tag), {textContent: text, className: cls});
let state = null, tab = "live", filter = "all", layout = "portrait", feedKey = "", rulesDirty = false, rows = [];

async function call(path, body) {
  try {
    const reply = await fetch(path, {method: body ? "POST" : "GET", headers: {"X-Stream-HQ": "1", "Content-Type": "application/json"},
      body: body && JSON.stringify(body)});
    const data = await reply.json();
    if (!reply.ok) throw new Error(data.error);
    return data;
  } catch (error) {
    if (body) toast(error instanceof TypeError ? "Stream HQ Lite isn't answering." : error.message);
    throw error;
  }
}
const press = (name, body = {}) => call("/api/" + name, body).then(refresh, () => {});
function toast(text) { const t = $("#toast"); t.textContent = text; t.hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => t.hidden = true, 5000); }
const clock = s => [s / 3600, s / 60 % 60, s % 60].map(n => String(Math.floor(n)).padStart(2, "0")).join(":");
const nest = (path, value) => path.split(".").reverse().reduce((v, k) => ({[k]: v}), value);
const dig = (o, path) => path.split(".").reduce((v, k) => v[k], o);
// Black or white text, whichever reads better on the chosen colour.
const onColour = hex => { const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)); return r * .3 + g * .59 + b * .11 > 130 ? "#0b0e0c" : "#ffffff"; };

const SHOWS = {icon: "Your icon", viewers: "Viewers", likes: "Likes", followers: "New followers", timer: "Stream time", goal: "Goal bar", alerts: "Alerts", reward_list: "Game reward list (while rewards are on)"};
for (const [key, text] of Object.entries(SHOWS)) {
  const box = Object.assign(el("input"), {type: "checkbox"}); box.dataset.show = key; box.onchange = () => press("settings", {overlay: {[state.settings.profile]: {[key]: box.checked}}});
  const line = el("label", "", "check"); line.append(box, text); $("#shows").append(line);
}
for (const field of $$("[data-set]")) field.addEventListener("change", async () => {
  try { await call("/api/settings", nest(field.dataset.set, field.type === "checkbox" ? field.checked : field.value)); } catch { field.blur(); }
  refresh();
});

const TRIGGERS = {gift: "This gift", coins: "Any gift worth", follow: "First follow", share: "Share", viewer_likes: "One viewer's likes, every", likes: "Total likes, every"};
function options(select, pairs, value) { select.replaceChildren(...pairs.map(([v, t]) => Object.assign(el("option", t), {value: v}))); select.value = value; }
function drawRules() {
  $("#rules").replaceChildren(...rows.map((row, i) => {
    const tr = el("tr"), cell = (...c) => { const td = el("td"); td.append(...c); tr.append(td); return td; };
    const edit = (node, name, key, get) => { node.setAttribute("aria-label", `${name}, row ${i + 1}`); node.addEventListener("input", () => { row[key] = get ? get() : node.value; rulesDirty = true; note(); }); return node; };
    const on = Object.assign(el("input"), {type: "checkbox", checked: row.enabled}); cell(edit(on, "On", "enabled", () => on.checked));
    const when = el("select"); options(when, Object.entries(TRIGGERS), row.trigger); cell(edit(when, "When", "trigger"));
    when.addEventListener("change", () => { row.value = {gift: "", coins: 10, likes: 1000, viewer_likes: 500}[row.trigger] ?? ""; drawRules(); });
    if (["follow", "share"].includes(row.trigger)) cell("");
    else { const which = Object.assign(el("input"), {value: row.value, placeholder: row.trigger === "gift" ? "Gift name" : ""}); if (row.trigger !== "gift") { which.type = "number"; which.min = 1; } cell(edit(which, "Which", "value")); }
    const action = el("select"), known = {...state.actions};
    const custom = !(row.action in known);
    options(action, [...Object.entries(known), ["custom:spawn", "Other creature"], ["custom:item", "Other item"]], custom ? "custom:" + row.action.split(":")[0] : row.action);
    action.setAttribute("aria-label", `What happens, row ${i + 1}`);
    action.addEventListener("change", () => { row.action = action.value.startsWith("custom:") ? action.value.slice(7) + ":" : action.value; if (row.action === "xp") row.amount = 1000; else if (+row.amount > 100) row.amount = 1; rulesDirty = true; drawRules(); });
    const what = cell(action);
    if (custom) { const kind = row.action.split(":")[0]; const name = Object.assign(el("input"), {value: row.action.slice(kind.length + 1), placeholder: kind === "spawn" ? "Creature name in the game" : "Item name in the game", className: "custom"});
      if (kind === "spawn") name.setAttribute("list", "creatures"); what.append(edit(name, "Name", "action", () => `${kind}:${name.value.trim()}`)); }
    const amount = Object.assign(el("input"), {type: "number", min: 1, value: row.amount}); cell(edit(amount, "Amount", "amount")).className = "amount";
    const remove = el("button", "Remove"); remove.setAttribute("aria-label", `Remove row ${i + 1}`); remove.onclick = () => { rows.splice(i, 1); rulesDirty = true; drawRules(); }; cell(remove);
    return tr;
  }));
  note();
}
const note = () => { $("#rules-note").textContent = rulesDirty ? "Not saved yet" : ""; };
$("#add-rule").onclick = () => { rows.push({enabled: true, trigger: "gift", value: "", action: "spawn:random", amount: 1}); rulesDirty = true; drawRules(); };
$("#save-rules").onclick = async () => { try { await call("/api/settings", {rules: rows}); rulesDirty = false; rows = null; toast("Rewards saved."); refresh(); } catch {} };
const creatureList = Object.assign(el("datalist"), {id: "creatures"}); document.body.append(creatureList);

function showTab(name) { tab = name; $$("main section").forEach(s => s.classList.toggle("on", s.id === name)); $$("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === name)); if (name === "overlay") sizePreview(); }
$$("#tabs button").forEach(b => b.onclick = () => showTab(b.dataset.tab));
$$("#profiles button").forEach(b => b.onclick = () => { if (b.dataset.profile === "general" && ["rewards"].includes(tab)) showTab("live"); press("settings", {profile: b.dataset.profile}); });
$$("#filter button").forEach(b => b.onclick = () => { filter = b.dataset.filter; feedKey = ""; draw(); });
$$("#layout button").forEach(b => b.onclick = () => { layout = b.dataset.layout; sizePreview(); draw(); });
$$("[data-alert]").forEach(b => b.onclick = () => press("test_alert", {kind: b.dataset.alert}));
$$("[data-copy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText($("#" + b.dataset.copy).textContent); toast("Copied."); } catch { toast("Select the text and press Ctrl+C."); } });
$("#rewards-toggle").onclick = () => press("rewards", {on: !state.rewards_on});
$("#hazards").onclick = () => press("hazards", {paused: !state.hazards_paused});
$("#timer-toggle").onclick = () => press("timer", {do: state.timer ? "stop" : "start"});
$("#timer-reset").onclick = () => press("timer", {do: "reset"});
$("#notice-toggle").onclick = () => press("settings", {notice: {on: !state.settings.notice.on, text: $("[data-set='notice.text']").value}});
$("#try").onclick = () => press("send", {action: $("#try-action").value, amount: $("#try-amount").value});
const LOOK_PROMPT = `You are changing the overlay page for my TikTok live stream. Below is the complete current page. Make the change I ask for and reply with the complete new page in one code block, from <!doctype html> to </html>, with nothing left out.

Keep these working:
- It is one HTML file with everything inside it. No outside links, fonts, scripts or images. The only picture is icon.png, my icon: size and place it as you like, but don't redraw or recolor it.
- It reads fetch("/overlay/state") about once a second. That returns: accent (my color), name, viewers, likes, followers, elapsed (stream time in seconds), goal {label, target, value}, notice {on, text}, alerts [{id, kind, text}], alert_seconds, rewards [[when, what]], and show {icon, viewers, likes, followers, timer, goal, alerts, reward_list}, each true or false.
- Anything whose show value is false stays hidden, so my on and off switches keep working. A count of 0 still shows.
- The background stays see-through. The page is 1920 x 1080, or 1080 x 1920 when the address has ?layout=portrait. Both need to look right.
- Put viewer names and text on the page with textContent only, never innerHTML.
- Old alerts don't replay when the page opens, and nothing shows if the app is closed.

What I want changed: `;
$("#look-copy").onclick = async () => {
  const wish = $("#look-wish").value.trim(); if (!wish) return toast("Type what you want changed first.");
  try { const code = await (await fetch("/overlay/code")).text(); await navigator.clipboard.writeText(`${LOOK_PROMPT}${wish}\n\nCurrent page:\n\n${code}`); toast("Copied. Paste it into ChatGPT."); } catch { toast("The prompt could not be copied. Click the page and try again."); }
};
$("#look-try").onclick = () => call("/api/look", {do: "try", code: $("#look-code").value}).then(() => { $("#look-code").value = ""; toast("Check the preview. It isn't on stream yet."); refresh(); }, () => {});
$("#look-use").onclick = () => press("look", {do: "use"});
$("#look-drop").onclick = () => press("look", {do: "drop"});
$("#look-original").onclick = () => press("look", {do: "original"});
// Buttons that throw something away ask for a second press.
function confirmPress(button, question, act) { let armed; const text = button.textContent; button.onclick = () => { if (armed) { clearTimeout(armed); armed = 0; button.textContent = text; act(); } else { button.textContent = question; armed = setTimeout(() => { armed = 0; button.textContent = text; }, 4000); } }; }
confirmPress($("#clear-queue"), "Press again to clear", () => press("clear_queue"));
confirmPress($("#new-stream"), "Press again to reset", () => press("new_stream"));
confirmPress($("#quit"), "Press again to close", () => press("quit"));

function sizePreview() {
  const [w, h] = layout === "wide" ? [1920, 1080] : [1080, 1920], frame = $("#preview"), stage = $("#stage");
  const scale = Math.min(stage.parentElement.clientWidth - 36, 900) / w, fit = Math.min(scale, 620 / h);
  Object.assign(stage.style, {width: w * fit + "px", height: h * fit + "px"});
  Object.assign(frame.style, {width: w + "px", height: h + "px", transform: `scale(${fit})`});
  const src = `/overlay?draft=1${layout === "wide" ? "" : "&layout=portrait"}`; if (!frame.src.endsWith(src)) frame.src = src;
}
addEventListener("resize", () => tab === "overlay" && sizePreview());

function draw() {
  const s = state.settings, seven = s.profile === "seven";
  document.body.classList.toggle("is-seven", seven);
  document.documentElement.style.setProperty("--accent", s.accent); document.documentElement.style.setProperty("--on-accent", onColour(s.accent));
  $("#title").textContent = s.stream_name || "Stream HQ Lite";
  $$("#profiles button").forEach(b => { b.classList.toggle("on", b.dataset.profile === s.profile); b.setAttribute("aria-pressed", b.dataset.profile === s.profile); });
  $$("#filter button").forEach(b => b.classList.toggle("on", b.dataset.filter === filter));
  $$("#layout button").forEach(b => b.classList.toggle("on", b.dataset.layout === layout));
  $("#link").textContent = !state.connected ? "Open TikFinity to connect" : state.live ? "TikTok is live" : "TikFinity connected"; $("#link").classList.toggle("ok", state.connected);
  $("#stats").replaceChildren(...[["viewers", "Viewers"], ["likes", "Likes"], ["followers", "New followers"], ["shares", "Shares"], ["gifts", "Gifts"], ["coins", "Coins"]].map(([k, t]) => { const d = el("div"); d.append(el("b", state.stats[k].toLocaleString()), el("span", t)); return d; }));
  const shown = state.events.filter(e => filter === "all" || (filter === "chat" ? e.kind === "chat" : ["gift", "reward"].includes(e.kind)));
  const key = filter + (shown.at(-1)?.id ?? "") + shown.length;
  if (key !== feedKey) {
    feedKey = key; const feed = $("#feed"), top = feed.scrollTop;
    feed.replaceChildren(...shown.reverse().map(e => { const p = el("p", "", e.kind); p.append(el("time", new Date(e.at * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"}))); if (e.who) p.append(el("b", e.who)); p.append(e.text); return p; }));
    if (!shown.length) feed.append(el("p", "Chat, gifts and follows show up here once TikFinity is connected and you're live.", "system")); feed.scrollTop = top;
  }
  $("#game-status").textContent = state.game.text; $("#game-status").className = "status " + state.game.state;
  $("#rewards-toggle").textContent = state.rewards_on ? "Turn rewards off" : "Turn rewards on"; $("#rewards-toggle").classList.toggle("main", !state.rewards_on);
  $("#hazards").textContent = state.hazards_paused ? "Resume zombies" : "Pause zombies";
  $("#queue-count").textContent = state.queue.length ? `(${state.queue.length})` : ""; $("#clear-queue").disabled = !state.queue.length;
  $("#queue").replaceChildren(...state.queue.slice(0, 30).map(q => el("li", `${q.text} from ${q.sender}`)));
  $("#top").replaceChildren(...state.top.map(t => el("li", `${t.name}: ${t.coins.toLocaleString()} coins`)));
  $("#timer").textContent = clock(state.elapsed); $("#timer-toggle").textContent = state.timer ? "Pause" : "Start";
  $("#notice-toggle").textContent = s.notice.on ? "Hide notice" : "Show notice"; $("#notice-toggle").classList.toggle("main", s.notice.on);
  $("#overlay-link").textContent = state.address + "overlay" + (layout === "wide" ? "" : "?layout=portrait");
  $("#overlay-size").textContent = `Set the source to ${layout === "wide" ? "1920 wide and 1080 high" : "1080 wide and 1920 high"}. The background is see-through.`;
  $("#show-profile").textContent = seven ? "7 Days to Die" : "General";
  $$("[data-show]").forEach(b => { b.checked = s.overlay[s.profile][b.dataset.show]; if (b.dataset.show === "reward_list") b.parentElement.hidden = !seven; });
  $("#draft-bar").hidden = !state.look.draft; $("#look-original").disabled = !state.look.custom;
  $("#launch").textContent = state.launch; drawUpdates();
  $("#setup-local").hidden = s.game.mode !== "local"; $("#setup-server").hidden = s.game.mode !== "server";
  for (const f of $$("[data-set]")) if (f !== document.activeElement) { const v = dig(s, f.dataset.set); if (f.type === "checkbox") f.checked = v; else if (f.value !== String(v)) f.value = v; }
  if (!$("#try-action").options.length) options($("#try-action"), Object.entries(state.actions), "spawn:random");
  if (!rulesDirty && JSON.stringify(rows) !== JSON.stringify(s.rules)) { rows = structuredClone(s.rules); drawRules(); }
  if (state.creatures.length !== creatureList.children.length) creatureList.replaceChildren(...state.creatures.map(c => Object.assign(el("option"), {value: c})));
  const missing = state.creatures.length ? [...new Set(s.rules.map(r => r.action).filter(a => a.startsWith("spawn:") && a !== "spawn:random" && !state.creatures.includes(a.slice(6))))] : [];
  $("#unknown").hidden = !missing.length; $("#unknown").textContent = "Your game doesn't have: " + missing.map(m => m.slice(6)).join(", ") + ". Pick something else for those rows.";
}
let later = "", version = "";
function drawUpdates() {
  const u = state.updates; if (version && version !== u.version) return location.reload(); version = u.version;
  $("#version").textContent = "Version " + u.version;
  $("#update-bar").hidden = !u.offer || later === u.offer.version || state.rewards_on || !!state.live;
  if (u.offer) $("#update-text").textContent = `Version ${u.offer.version} is ready. ${u.offer.notes.join(". ")}`;
  $("#update-check").hidden = !u.automatic; $("#update-back").hidden = !u.back;
  $("#update-note").textContent = u.failed ? `Version ${u.failed} didn't start, so the app went back to ${u.version}. Send a problem report.` : u.offer ? `Version ${u.offer.version} is ready.` : u.automatic ? u.message : "If you're sent an update file, install it here. There's no need to unzip it.";
}
const updating = work => { toast("Updating. The app restarts by itself."); return work.then(() => toast("Restarting."), () => {}); };
$("#update-install").onclick = () => updating(call("/api/update/install", {}));
$("#update-later").onclick = () => { later = state.updates.offer.version; drawUpdates(); };
$("#update-check").onclick = () => { later = ""; press("update/check"); };
$("#update-file").onclick = () => $("#update-pick").click();
$("#update-pick").onchange = async e => {
  const file = e.target.files[0]; e.target.value = ""; if (!file) return;
  updating(fetch("/api/update/file", {method: "POST", headers: {"X-Stream-HQ": "1"}, body: file}).then(async r => { if (!r.ok) { toast((await r.json()).error); throw 0; } }));
};
confirmPress($("#update-back"), "Press again to go back", () => updating(call("/api/update/back", {})));
$("#report").onclick = async () => { try { await navigator.clipboard.writeText(await (await fetch("/api/report", {headers: {"X-Stream-HQ": "1"}})).text()); toast("Copied. Paste it into a message."); } catch { toast("The report could not be copied. Try again."); } };
async function refresh() { try { state = await call("/api/state"); $("#offline").hidden = true; draw(); } catch (error) { if (error instanceof TypeError) $("#offline").hidden = false; else console.error(error); } }
showTab("live"); refresh(); setInterval(refresh, 1000);
