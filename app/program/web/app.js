"use strict";
const $ = (s, root = document) => root.querySelector(s), $$ = (s, root = document) => [...root.querySelectorAll(s)];
const el = (tag, text = "", cls = "") => Object.assign(document.createElement(tag), {textContent: text, className: cls});
let state = null, tab = "live", filter = "all", layout = "portrait", feedKey = "", rulesDirty = false, rows = [], commandsDirty = false, commandRows = [];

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

const SHOWS = {icon: "Your logo", name: "Your stream name", gift_strip: "Gift effects, with what each gift does", socials: "Socials, taking turns with your logo", viewers: "Viewers", likes: "Likes", followers: "New followers", subs: "New subs", bits: "Bits", timer: "Stream time", goal: "Goal bar", alerts: "Alerts", reward_list: "Game reward list (while rewards are on)"};
for (const [key, text] of Object.entries(SHOWS)) {
  const box = Object.assign(el("input"), {type: "checkbox"}); box.dataset.show = key; box.onchange = () => press("settings", {overlay: {[state.settings.profile]: {[key]: box.checked}}});
  const line = el("label", "", "check"); line.append(box, text); $("#shows").append(line);
}
for (const field of $$("[data-set]")) field.addEventListener("change", async () => {
  try { await call("/api/settings", nest(field.dataset.set, field.type === "checkbox" ? field.checked : field.value)); } catch { field.blur(); }
  refresh();
});

for (const box of $$("[data-shown]")) box.onchange = () => press("settings", {overlay: {[state.settings.profile]: {[box.dataset.shown]: box.checked}}});

const TRIGGERS = {gift: "This gift", coins: "Any gift worth", follow: "First follow", share: "Share", viewer_likes: "One viewer's likes, every", likes: "Total likes, every",
  bits: "Bits, at least", sub: "Sub", giftsub: "Each gifted sub", raid: "Raid, viewers at least", redeem: "Channel point reward", superchat: "Super Chat, at least", jewels: "Gift, Jewels at least", member: "Membership", giftmember: "Each gifted membership"};
const NO_VALUE = ["follow", "share", "sub", "giftsub", "member", "giftmember"], NAMES = {tiktok: "TikTok", twitch: "Twitch", youtube: "YouTube"};
const LEVELS = [[1, "Any"], [2, "Light blue (about $2)"], [3, "Green (about $5)"], [4, "Yellow (about $10)"], [5, "Orange (about $20)"], [6, "Pink (about $50)"], [7, "Red (about $100)"]]; // the same colors in every currency
// More than one platform: say which one a row is for.
const triggerName = t => t === "follow" && only("youtube") ? "First subscribe" : TRIGGERS[t];
const uses = p => state.settings.platforms[p], chosen = () => Object.keys(NAMES).filter(uses), only = p => chosen().join() === p;
function options(select, pairs, value) { select.replaceChildren(...pairs.map(([v, t]) => Object.assign(el("option", t), {value: v}))); select.value = value; }
const LIKE_TRIGGERS = ["likes", "viewer_likes"], MESSAGE = "@message";
const free = () => state.kind === "seven"; // other creatures and items can be typed in
/* The "what happens" and "amount" cells, the same for gifts, likes and commands. */
function whatCells(row, i, cell, edit, changed, offered = state.actions) {
  const known = {...offered}, custom = !(row.action in known), kind = row.action.split(":")[0], gone = custom && free() && !["spawn", "item"].includes(kind), action = el("select"); // gone: a saved reward whose add-on is missing
  options(action, [...Object.entries(known), ...(free() ? [["custom:spawn", "Other creature"], ["custom:item", "Other item"]] : custom ? [["custom:" + kind, "Choose a reward"]] : []), ...(gone ? [[row.action, "Needs its add-on: " + row.action.split(":").pop().replaceAll("_", " ")]] : [])], gone ? row.action : custom ? "custom:" + kind : row.action);
  action.setAttribute("aria-label", `What happens, row ${i + 1}`);
  action.addEventListener("change", () => { row.action = action.value.startsWith("custom:") ? action.value.slice(7) + ":" : action.value; if (row.action === "xp") row.amount = 1000; else if (row.action === "safetime") row.amount = 60; else if (+row.amount > 100) row.amount = 1; changed(true); });
  const what = cell(action);
  if (row.action === MESSAGE) { what.append(edit(Object.assign(el("input"), {value: row.text ?? "", maxLength: 120, placeholder: "{name} is here!", className: "custom"}), "Message", "text")); cell(""); return; }
  if (custom && free() && !gone) { const name = Object.assign(el("input"), {value: row.action.slice(kind.length + 1), placeholder: kind === "spawn" ? "Creature name in the game" : "Item name in the game", className: "custom"});
    if (kind === "spawn") name.setAttribute("list", "creatures"); what.append(edit(name, "Name", "action", () => `${kind}:${name.value.trim()}`)); }
  cell(edit(Object.assign(el("input"), {type: "number", min: 1, value: row.amount}), "Amount", "amount")).className = "amount";
}
function rowTools(tr, row, i, dirty) {
  return {cell: (...c) => { const td = el("td"); td.append(...c); tr.append(td); return td; },
    edit: (node, name, key, get) => { node.setAttribute("aria-label", `${name}, row ${i + 1}`); node.addEventListener("input", () => { row[key] = get ? get() : node.value; dirty(); }); return node; }};
}
function drawRules() {
  const dirty = redraw => { rulesDirty = true; if (redraw === true) drawRules(); else note(); };
  const line = (row, i) => {
    const tr = el("tr"), {cell, edit} = rowTools(tr, row, i, dirty), likes = LIKE_TRIGGERS.includes(row.trigger);
    const on = Object.assign(el("input"), {type: "checkbox", checked: row.enabled}); cell(edit(on, "On", "enabled", () => on.checked));
    if (!likes) cell(uses("tiktok") ? iconButton(row, i, dirty) : el("span", SYMBOLS[row.trigger])); const when = el("select"); options(when, state.available.triggers.filter(k => LIKE_TRIGGERS.includes(k) === likes).map(k => [k, triggerName(k)]), row.trigger); cell(edit(when, "When", "trigger"));
    when.addEventListener("change", () => { row.value = START[row.trigger] ?? ""; drawRules(); });
    if (NO_VALUE.includes(row.trigger)) cell("");
    else if (row.trigger === "superchat") { const level = el("select"); options(level, LEVELS, Math.min(7, row.value)); cell(edit(level, "Which", "value")); }
    else if (row.trigger === "redeem") cell(edit(Object.assign(el("input"), {value: row.value, placeholder: "Reward's name on Twitch", maxLength: 60}), "Which", "value"));
    else { const which = Object.assign(el("input"), {value: row.value, placeholder: row.trigger === "gift" ? "Gift name" : ""}); if (row.trigger !== "gift") { which.type = "number"; which.min = 1; } else { which.setAttribute("list", "gift-names"); which.addEventListener("change", () => { delete row.icon; drawRules(); }); } cell(edit(which, "Which", "value")); }
    whatCells(row, i, cell, edit, dirty);
    const remove = el("button", "Remove"); remove.setAttribute("aria-label", `Remove row ${i + 1}`); remove.onclick = () => { rows.splice(rows.indexOf(row), 1); dirty(true); }; cell(remove);
    return tr;
  };
  $("#gift-rows").replaceChildren(...rows.filter(r => !LIKE_TRIGGERS.includes(r.trigger)).map(line));
  $("#like-rows").replaceChildren(...rows.filter(r => LIKE_TRIGGERS.includes(r.trigger)).map(line));
  note();
}
// ---------- gift icons ----------
let giftList = [], giftStamp = "", picking = null;
const giftKey = name => [...String(name).toLowerCase()].filter(c => /[\p{L}\p{N}]/u.test(c)).join(""), SYMBOLS = {gift: "🎁", coins: "💰", follow: "👤", share: "📣", bits: "💎", sub: "⭐", giftsub: "🎁", raid: "🚀", redeem: "✨", superchat: "💬", jewels: "💎", member: "⭐", giftmember: "🎁"};
const iconFor = row => row.icon && giftList.some(g => g.id === row.icon) ? row.icon : row.trigger === "gift" ? giftList.find(g => g.id && giftKey(g.name) === giftKey(row.value))?.id ?? "" : "";
const giftImage = id => Object.assign(new Image(), {src: "/gift-icon?id=" + encodeURIComponent(id), alt: "", loading: "lazy"});
function iconButton(row, i, dirty) {
  const b = el("button", "", "gift-icon"), id = iconFor(row); b.append(id ? giftImage(id) : el("span", SYMBOLS[row.trigger])); b.title = "Choose a gift or icon"; b.setAttribute("aria-label", `Choose icon, row ${i + 1}`);
  b.onclick = () => { picking = {row, dirty}; $("#gift-search").value = ""; $("#gift-dialog").showModal(); drawGrid(); }; return b;
}
function drawGrid() {
  const want = giftKey($("#gift-search").value), found = giftList.filter(g => giftKey(g.name).includes(want)).slice(0, 240); $("#gift-none").hidden = found.length > 0;
  $("#gift-grid").replaceChildren(...found.map(g => { const b = el("button"); b.append(g.id ? giftImage(g.id) : el("span", "🎁"), el("small", g.name + (g.coins ? ` (${g.coins})` : "")));
    b.onclick = () => { if (picking.row.trigger === "gift") picking.row.value = g.name; if (g.id) picking.row.icon = g.id; else delete picking.row.icon; $("#gift-dialog").close(); picking.dirty(true); }; return b; }));
}
$("#gift-search").oninput = drawGrid; $("#gift-cancel").onclick = () => $("#gift-dialog").close(); $("#gift-auto").onclick = () => { delete picking.row.icon; $("#gift-dialog").close(); picking.dirty(true); };
const giftNames = Object.assign(el("datalist"), {id: "gift-names"}); document.body.append(giftNames);
async function loadGifts() { giftList = await (await fetch("/api/gifts", {headers: {"X-Stream-HQ": "1"}})).json(); giftNames.replaceChildren(...[...new Set(giftList.map(g => g.name))].map(value => Object.assign(el("option"), {value}))); if (rows && !$("#gift-rows").contains(document.activeElement)) drawRules(); }
$("#icons-get").onclick = () => press("gifts/get");
$("#icons-add").onclick = () => $("#icons-pick").click();
$("#icons-pick").onchange = async e => {
  const files = [...e.target.files]; e.target.value = ""; let added = 0; if (files.length) toast("Adding the icons. A big pack takes a moment.");
  for (const file of files) try { const r = await fetch("/api/gifts/add?name=" + encodeURIComponent(file.name), {method: "POST", headers: {"X-Stream-HQ": "1"}, body: file}), d = await r.json(); if (!r.ok) return toast(d.error); added += d.added; } catch { return toast("The icons could not be added."); }
  if (added) toast(`${added.toLocaleString()} gift icons added.`); refresh();
};
$("#strip-on").onchange = () => press("settings", {overlay: {[state.settings.profile]: {gift_strip: $("#strip-on").checked}}});
const START = {gift: "", coins: 10, likes: 1000, viewer_likes: 500, bits: 100, raid: 5, superchat: 1, jewels: 100, redeem: ""};
const note = () => { $$(".rules-note").forEach(n => n.textContent = rulesDirty ? "Not saved yet" : ""); $$(".undo-rules").forEach(b => b.hidden = !rulesDirty); };
$$(".undo-rules").forEach(b => b.onclick = () => { rulesDirty = false; rows = structuredClone(state.rules); drawRules(); });
$$(".add-rule").forEach(b => b.onclick = () => { rows.push({enabled: true, trigger: b.dataset.trigger, value: START[b.dataset.trigger] ?? "", action: Object.keys(state.actions)[0], amount: 1}); rulesDirty = true; drawRules(); });
$$(".save-rules").forEach(b => b.onclick = async () => { try { await call("/api/rules", {rows}); rulesDirty = false; rows = null; toast("Saved."); refresh(); } catch {} });
function drawCommands() {
  const dirty = redraw => { commandsDirty = true; if (redraw === true) drawCommands(); else commandNote(); };
  $("#command-rows").replaceChildren(...commandRows.map((row, i) => {
    const tr = el("tr"), {cell, edit} = rowTools(tr, row, i, dirty), field = (name, key, more) => edit(Object.assign(el("input"), {value: row[key] ?? "", ...more}), name, key), num = {type: "number", min: 0};
    const on = Object.assign(el("input"), {type: "checkbox", checked: row.enabled}); cell(edit(on, "On", "enabled", () => on.checked));
    cell(field("Command", "command", {placeholder: "!hello", maxLength: 30}));
    whatCells(row, i, cell, edit, dirty);
    cell(field("Points", "cost", num)).className = "amount points"; cell(field("Seconds to wait for everyone", "all_wait", num)).className = "amount"; cell(field("Seconds to wait for each viewer", "each_wait", num)).className = "amount";
    cell(field("Only for", "viewer", {placeholder: "Everyone", maxLength: 60}));
    const test = el("button", "Test"), remove = el("button", "Remove"); test.disabled = !row.id; test.onclick = () => commandsDirty ? toast("Save your commands first.") : press("command_test", {id: row.id});
    remove.setAttribute("aria-label", `Remove row ${i + 1}`); remove.onclick = () => { commandRows.splice(i, 1); dirty(true); }; const last = cell(test, " ", remove); last.className = "tools";
    return tr;
  }));
  commandNote();
}
const commandNote = () => { $("#commands-note").textContent = commandsDirty ? "Not saved yet" : ""; $("#undo-commands").hidden = !commandsDirty; };
$("#undo-commands").onclick = () => { commandsDirty = false; commandRows = structuredClone(state.commands); drawCommands(); };
$("#add-command").onclick = () => { commandRows.push({enabled: true, command: "", action: Object.keys(state.actions)[0], amount: 1, cost: 0, all_wait: 30, each_wait: 120, viewer: "", profile: ""}); commandsDirty = true; drawCommands(); };
$("#save-commands").onclick = async () => { try { await call("/api/commands", {rows: commandRows}); commandsDirty = false; commandRows = null; toast("Saved."); refresh(); } catch {} };
const creatureList = Object.assign(el("datalist"), {id: "creatures"}); document.body.append(creatureList);

function showTab(name) { tab = name; $$("main section").forEach(s => s.classList.toggle("on", s.id === name)); $$("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === name)); if (name === "overlay") sizePreview(); }
$$("#tabs button").forEach(b => b.onclick = () => showTab(b.dataset.tab));
/* ---------- the menus in Actions, Overlay and Setup: one page at a time ---------- */
// Each page: its id, its name, its drawing, and where viewers have to come from for it to show (see wanted()).
const MENUS = {
  actions: [["events", "Gifts and follows", "M4 11h16v9H4zM3 7.5h18V11H3zM12 7.5V20M12 7.5C9 7.5 7 6.5 7 5s2-2 3.2-.8S12 7.5 12 7.5s.6-2 1.8-3.3S17 3.5 17 5s-2 2.5-5 2.5z"],
    ["likes", "Likes", "M12 20s-8-4.8-8-10.5A4.5 4.5 0 0 1 12 7a4.5 4.5 0 0 1 8 2.5C20 15.2 12 20 12 20z", "tiktok youtube"],
    ["commands", "Chat commands", "M4 5h16v11H10l-4 3.5V16H4zM8 9h8M8 12h5"],
    ["points", "Viewer points", "M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"],
    ["strip", "Show effects on stream", "M3 5h18v14H3zM3 14h18M6 16.5h4"],
    ["icons", "Gift icons", "M4 4h16v16H4zM4 15l4.5-4.5L13 15l3-3 4 4M15.5 8.5h.01", "tiktok"]],
  overlay: [["show", "Show on stream", "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z"],
    ["link", "Link for your stream", "M10 14a4 4 0 0 0 6 .5l3-3a4 4 0 0 0-5.7-5.7l-1.3 1.3M14 10a4 4 0 0 0-6-.5l-3 3a4 4 0 0 0 5.7 5.7l1.3-1.3"],
    ["name", "Name and logo", "M5 20V4h9l5 5v11zM8.5 16.5h7M8.5 12.5h7"],
    ["colors", "Colors", "M12 3.5S5.5 10 5.5 14.5a6.5 6.5 0 0 0 13 0C18.5 10 12 3.5 12 3.5z"],
    ["design", "Design", "M4 20l1-4.5L16 4.5 19.5 8 8.5 19zM13.5 7l3.5 3.5"],
    ["socials", "Socials", "M8.5 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21.5 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21.5 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM8.2 10.7l7.6-3.4M8.2 13.3l7.6 3.4"],
    ["goal", "Goal", "M6 21V4M6 4.5h12l-2.5 4L18 12.5H6"],
    ["alerts", "Alerts", "M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5h4"]],
  setup: [["stream", "Where you stream", "M4 9a11 11 0 0 1 16 0M7 12.5a7 7 0 0 1 10 0M9.5 16a3.5 3.5 0 0 1 5 0M12 19.5h.01"],
    ["game", "7 Days to Die", "M7 7h10a5 5 0 0 1 4.8 6.3l-.8 3a2.6 2.6 0 0 1-4.6.8L15 15H9l-1.4 2.1a2.6 2.6 0 0 1-4.6-.8l-.8-3A5 5 0 0 1 7 7zM8 9.5v3M6.5 11h3M15.5 11h.01M18 11h.01"],
    ["try", "Try a reward", "M4 11h16v9H4zM3 7.5h18V11H3zM12 7.5V20M12 7.5C9 7.5 7 6.5 7 5s2-2 3.2-.8S12 7.5 12 7.5s.6-2 1.8-3.3S17 3.5 17 5s-2 2.5-5 2.5z"],
    ["addons", "Games and add-ons", "M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"],
    ["profiles", "Profiles", "M12 3l9 5-9 5-9-5zM3 12.5l9 5 9-5M3 17l9 5 9-5"],
    ["phone", "Phone control", "M7 2.5h10v19H7zM11 18.5h2"],
    ["icon", "Shortcut and icon", "M4 4h16v16H4zM4 15l4.5-4.5L13 15l3-3 4 4M15.5 8.5h.01"],
    ["updates", "Updates", "M12 3v11M7.5 10l4.5 4.5L16.5 10M4 19.5h16"],
    ["help", "Something not working?", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.7M12 16.5h.01"]]};
const openedIn = {actions: "events", overlay: "show", setup: "stream"};
const menuButton = ([id, name, drawing, where]) => {
  const b = el("button", "", id === "game" ? "seven" : ""), svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true"); path.setAttribute("d", drawing); svg.append(path);
  b.dataset.page = id; if (where) b.dataset.for = where; b.append(svg, el("span", name)); b.onclick = () => openPage(id); return b;
};
for (const [menu, pages] of Object.entries(MENUS)) $(`#${menu}-items`).replaceChildren(...pages.map(menuButton));
function openPage(id) {
  const menu = Object.keys(MENUS).find(m => MENUS[m].some(p => p[0] === id)); openedIn[menu] = id;
  $$(`#${menu} .page`).forEach(p => p.classList.toggle("on", p.id === "page-" + id));
  $$(`#${menu}-items button`).forEach(b => { b.classList.toggle("on", b.dataset.page === id); b.setAttribute("aria-pressed", b.dataset.page === id); });
  return menu;
}
const goTo = id => { showTab(openPage(id)); scrollTo(0, 0); };
Object.values(openedIn).forEach(openPage);
/* ---------- add-ons for the stream itself: each brings its own page.js, which calls extraPage and sets EXTRAS[id] = {draw(mine), unsaved()} ---------- */
const EXTRAS = {}, extraLoaded = {};
function extraPage(menu, id, name, drawing) {
  let page = $("#page-" + id); if (page) { page.replaceChildren(); return page; }
  page = el("div", "", "page"); page.id = "page-" + id; $(`#${menu} .pages`).append(page); MENUS[menu].push([id, name, drawing]); $(`#${menu}-items`).append(menuButton([id, name, drawing])); return page;
}
function drawExtras() {
  for (const x of state.extras) {
    if (extraLoaded[x.id] !== x.stamp) { if (extraLoaded[x.id]) return location.reload(); extraLoaded[x.id] = x.stamp; document.body.append(Object.assign(el("script"), {src: `/extra.js?id=${x.id}&v=${encodeURIComponent(x.stamp)}`})); }
    EXTRAS[x.id]?.draw(x);
  }
  if (Object.keys(extraLoaded).some(id => !state.extras.some(x => x.id === id))) location.reload();
}
// ---------- profiles ----------
const unsaved = () => { const waiting = Object.values(EXTRAS).map(x => x.unsaved?.()).find(Boolean); if (waiting) { goTo(waiting); toast("Save your changes here first, or press Undo changes."); return true; } if (rulesDirty || commandsDirty) { goTo(commandsDirty ? "commands" : rows.some((r, i) => !LIKE_TRIGGERS.includes(r.trigger) && JSON.stringify(r) !== JSON.stringify(state.rules[i])) || openedIn.actions !== "likes" ? "events" : "likes"); toast("Save your changes here first, or press Undo changes."); return true; } return false; };
async function switchTo(id) {
  if (!state || id === state.settings.profile) return;
  if (unsaved()) return;
  await press("settings", {profile: id});
}
addEventListener("keydown", e => { const p = e.altKey && !e.ctrlKey && /^Digit[1-9]$/.test(e.code) && state?.settings.profiles[e.code[5] - 1]; if (p) { e.preventDefault(); switchTo(p.id); } });
let profileKey = "", startersKey = "";
function drawProfiles() {
  const s = state.settings, key = JSON.stringify([s.profiles, state.addons, state.has_seven]);
  if (key !== profileKey) {
    profileKey = key;
    $("#profiles").replaceChildren(...s.profiles.map(p => { const b = el("button", p.name); b.dataset.profile = p.id; b.onclick = () => switchTo(p.id); return b; }));
    $("#profile-list").replaceChildren(...s.profiles.map(p => {
      const line = el("div", "", "row"), name = Object.assign(el("input"), {value: p.name, maxLength: 30}); name.setAttribute("aria-label", "Name of " + p.name);
      name.onchange = () => press("profile_rename", {id: p.id, name: name.value}); line.append(name);
      if (p.id !== "general") { const b = el("button", "Remove"); b.setAttribute("aria-label", "Remove " + p.name); b.onclick = () => removeProfile(p); line.append(b); }
      return line;
    }));
    $("#profile-rows").replaceChildren(...s.profiles.map(p => {
      const line = el("li", "", "starter"); line.append(el("b", p.name));
      if (p.id === "general") line.append(el("span", "Always there")); else { const b = el("button", "Remove"); b.setAttribute("aria-label", "Remove " + p.name); b.onclick = () => removeProfile(p); line.append(b); }
      return line;
    }));
    options($("#profile-kind"), [["general", "Overlay, chat and alerts only"], ...(state.has_seven ? [["seven", "7 Days to Die with its own reward list"]] : []), ...state.addons.filter(a => !a.problem && !a.extra).map(a => ["addon:" + a.id, "Add-on: " + a.name])], "general");
  }
  $$("#profiles button").forEach(b => { b.classList.toggle("on", b.dataset.profile === s.profile); b.setAttribute("aria-pressed", b.dataset.profile === s.profile); });
}
function removeProfile(p) {
  if (unsaved()) return $("#profile-dialog").close();
  const n = state.held[p.id] ?? 0;
  ask(`Remove ${p.name}?`, `Its reward list, commands and overlay choices are deleted.${n ? ` So ${n === 1 ? "is 1 reward" : `are ${n} rewards`} waiting or saved there.` : ""} Other profiles and your add-ons stay. This can't be undone.`, "Remove", "Keep it", () => press("profile_remove", {id: p.id}));
}
$("#profile-edit").onclick = () => $("#profile-dialog").showModal();
$("#profile-close").onclick = () => $("#profile-dialog").close();
$("#profile-add").onclick = async () => { if (unsaved()) return $("#profile-dialog").close(); try { await call("/api/profile_add", {name: $("#profile-name").value, kind: $("#profile-kind").value}); $("#profile-name").value = ""; $("#profile-dialog").close(); refresh(); } catch {} };
$$("#filter button").forEach(b => b.onclick = () => { filter = b.dataset.filter; feedKey = ""; draw(); });
$$("#layout button").forEach(b => b.onclick = () => { layout = b.dataset.layout; sizePreview(); draw(); });
$$("[data-alert]").forEach(b => b.onclick = () => press("test_alert", {kind: b.dataset.alert}));
$$("[data-copy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText($("#" + b.dataset.copy).textContent); toast("Copied."); } catch { toast("Select the text and press Ctrl+C."); } });
$("#rewards-toggle").onclick = () => press("rewards", {on: !state.rewards_on});
$("#hazards").onclick = () => press("hazards", {paused: !state.hazards_paused});
const limit = by => { const now = state.settings.game.max_alive; press("settings", {game: {max_alive: Math.min(100, Math.max(1, now === 1 && by > 0 ? by : now + by))}}); };
$("#fewer").onclick = () => limit(-5); $("#more").onclick = () => limit(5);
$("#timer-toggle").onclick = () => press("timer", {do: state.timer ? "stop" : "start"});
$("#timer-reset").onclick = () => press("timer", {do: "reset"});
$("#notice-toggle").onclick = () => press("settings", {notice: {on: !state.settings.notice.on, text: $("[data-set='notice.text']").value}});
$("#try").onclick = () => press("send", {action: $("#try-action").value, amount: $("#try-amount").value, text: $("#try-text").value});
$("#try-action").onchange = () => { const m = $("#try-action").value === MESSAGE; $("#try-text").hidden = !m; $("#try-amount").hidden = m; };
// ---------- prompts ----------
async function context() {
  const text = async path => (await fetch(path, {headers: {"X-Stream-HQ": "1"}})).text(), s = state.settings;
  const [page, guide, report] = await Promise.all([text("/overlay/code"), text("/addon-guide.txt"), text("/api/report")]);
  return {page, guide, report, name: s.stream_name, me: meLine(s, chosen(), state.sources?.twitch.login), where: chosen().map(p => NAMES[p]).join(" and "), tiktok: uses("tiktok"), accent: s.accent, version: state.updates.version, profile: s.profiles.find(p => p.id === s.profile).name,
    profiles: s.profiles.map(p => p.name).join(", "), actions: Object.values(state.actions).join(", "),
    rules: state.rules.filter(r => r.enabled).map(r => `- ${triggerName(r.trigger)} ${r.value} > ${state.actions[r.action] ?? r.action} ${r.text ? `"${r.text}"` : "x" + r.amount}`).join("\n") || "- nothing yet", commands: state.commands.filter(c => c.enabled).map(c => `- ${c.command} > ${state.actions[c.action] ?? c.action} ${c.text ? `"${c.text}"` : "x" + c.amount}`).join("\n") || "- nothing yet"};
}
async function copyPrompt(make, wish) {
  if (!wish.trim()) return toast("Type what you want first.");
  try { await navigator.clipboard.writeText(make(wish.trim(), await context())); toast("Copied. Paste it into your AI assistant."); } catch { toast("The prompt could not be copied. Click the page and try again."); }
}
$("#look-copy").onclick = () => copyPrompt(lookPrompt, $("#look-wish").value);
$("#look-more").onclick = () => { showTab("prompts"); scrollTo(0, 0); };
const NEXT = {look: ["When you have the answer, paste it in the Overlay tab under Design and check the preview.", "Go to Design", () => { goTo("design"); $("#look-code").scrollIntoView({block: "center"}); $("#look-code").focus({preventScroll: true}); }],
  addon: ["When you have the zip, add it in Setup under Games and add-ons.", "Go to Games and add-ons", () => goTo("addons")]};
for (const group of [...new Set(PROMPTS.map(p => p.group))]) {
  const panel = el("div", "", "panel"); panel.append(el("h2", group));
  for (const p of PROMPTS.filter(p => p.group === group)) {
    const box = el("details", "", p.seven ? "prompt only-seven" : "prompt"), head = el("summary"); head.append(el("b", p.title), el("span", p.about));
    const wish = Object.assign(el("textarea"), {rows: 3, placeholder: p.hint}), label = el("label", p.ask); label.append(wish);
    const copy = el("button", "Copy prompt", "main"), row = el("div", "", "row"); copy.onclick = () => copyPrompt(p.make, wish.value); row.append(copy);
    box.append(head, label, row);
    if (p.after) { const [text, button, go] = NEXT[p.after], b = el("button", button); b.onclick = go; row.append(b); box.append(el("p", text)); }
    panel.append(box);
  }
  $("#library").append(panel);
}
let ownKey = "";
const fillIn = text => { const s = state.settings, about = {handle: s.handle, name: s.stream_name, color: s.accent}; return text.replace(/\{(handle|name|color)\}/g, (all, k) => about[k] || all); };
function drawOwn() {
  const own = state.settings.prompts, key = JSON.stringify(own); if (key === ownKey) return; ownKey = key;
  $("#own").replaceChildren(...own.map(p => {
    const box = el("details", "", "prompt"), head = el("summary"), row = el("div", "", "row"), copy = el("button", "Copy prompt", "main"), remove = el("button", "Remove"); head.append(el("b", p.title));
    copy.onclick = async () => { try { await navigator.clipboard.writeText(fillIn(p.text)); toast("Copied."); } catch { toast("Select the text and press Ctrl+C."); } };
    confirmPress(remove, "Press again to remove", () => press("prompt_remove", {title: p.title})); row.append(copy, remove); box.append(head, el("p", p.text, "own"), row); return box;
  }));
}
$("#own-save").onclick = async () => { try { await call("/api/prompt_save", {title: $("#own-title").value, text: $("#own-text").value}); $("#own-title").value = $("#own-text").value = ""; toast("Prompt saved."); refresh(); } catch {} };
// ---------- phone and add-ons ----------
$("#phone-toggle").onclick = () => press("phone", {on: !state.phone.on});
confirmPress($("#phone-key"), "Press again. The old link stops working", () => press("phone", {on: true, new_key: true}));
$("#phone-address").onchange = () => drawPhone(true);
let phoneKey = "";
function drawPhone(again) {
  const p = state.phone; $("#phone-toggle").textContent = p.on ? "Turn phone control off" : "Turn phone control on"; $("#phone-toggle").classList.toggle("main", !p.on);
  $("#phone-problem").hidden = !p.problem && !(p.on && !p.links.length); $("#phone-problem").textContent = p.problem || "This computer isn't on a network.";
  $("#phone-on").hidden = !p.on || !p.links.length; const key = p.links.map(l => l.link).join();
  if (!p.links.length || key === phoneKey && again !== true) return;
  if (key !== phoneKey) { phoneKey = key; options($("#phone-address"), p.links.map((l, i) => [i, l.link.split("/")[2]]), 0); $("#phone-pick").hidden = p.links.length < 2; }
  const shown = p.links[$("#phone-address").value]; $("#phone-link").textContent = shown.link;
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", shown.code.flatMap((r, y) => [...r].map((c, x) => c === "1" ? `M${x} ${y}h1v1h-1z` : "")).join("")); $("#phone-code").replaceChildren(path);
}
/* ---------- looking after add-ons, see addoncare.py ---------- */
let careKey = "", careLater = "", careBusy = false;
async function care(what, body, before) {
  if (careBusy || unsaved()) return; careBusy = true; careKey = ""; toast(before);
  try { const d = await call("/api/addon/" + what, body); toast(d.text); sessionStorage.setItem("told", JSON.stringify([Date.now(), d.text])); } catch {} careBusy = false; careKey = ""; refresh();
}
try { const [at, text] = JSON.parse(sessionStorage.getItem("told")); if (Date.now() - at < 4000) toast(text); } catch {}  // the page loads again when an add-on brought a new page.js
const day = d => d ? new Date(d + "T12:00").toLocaleDateString("en-US", {month: "long", day: "numeric", year: "numeric"}) : "", dated = (v, d) => `Version ${v}${d ? `, released ${day(d)}` : ""}`;
const names = list => list.length < 2 ? list.join() : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`;
const getBack = a => care("restore", {id: a.id}, `Getting ${a.name} back.`);
const removeAddon = a => { if (unsaved()) return; ask(`Remove ${a.name}?`, `Its files are taken out of the app${a.mod === "old" || a.mod === "same" ? ` and out of ${a.game}` : ""}. If it has a world open, the world is saved and closed. Your profile, rewards and worlds stay on this PC, so they're still there if you add it again.`, "Remove", "Keep it", () => care("remove", {id: a.id}, `Removing ${a.name}.`)); };
const gamePart = (a, folder) => care("game", {id: a.id, ...(folder === undefined ? {} : {folder})}, "One moment.");
function careRow(name, text, warn, ...tools) {
  const line = el("li", "", "starter"), about = el("div"), box = el("div", "", "addon-tools"); about.append(el("b", name), ...text.filter(Boolean).map((t, i) => el("span", t, warn && !i ? "warn" : ""))); box.append(...tools); line.append(about, box); return line;
}
const tool = (text, name, go, main) => { const b = el("button", text, main ? "main" : ""); b.setAttribute("aria-label", `${text}: ${name}`); b.onclick = go; return b; };
const GAME_PART = {missing: g => [`For everything it can do, it also needs a part in ${g}. Close the game first.`, "Put it in the game"], old: g => [`${g} still has the older part. Close the game, then update it.`, "Update it in the game"]};
function drawCare() {
  const c = state.addon_care, key = JSON.stringify(c); if (!c) return;
  if (key !== careKey && !$("#addons input:focus")) {
    careKey = key;
    $("#addons").replaceChildren(...c.missing.map(a => a.removed ? careRow(a.name, ["Removed. Its profile and rewards are still here. To use them, add the add-on again. To get rid of them, remove the profile under Profiles."]) :
      careRow(a.name, ["Its files are gone from this PC. Your rewards and worlds are still here.", a.can ? "" : "Download it again, then press Add a downloaded add-on."], true, ...(a.can ? [tool("Get it back", a.name, () => getBack(a), true)] : []), tool("Remove", a.name, () => removeAddon(a)))),
    ...c.rows.map(a => {
      if (!a.installed) return careRow(a.name, [a.problem], true, tool("Check the folder again", a.name, () => $("#addon-check").click()));
      const part = GAME_PART[a.mod]?.(a.game), tools = [], text = [a.problem || (a.version ? dated(a.version, a.date) + (a.newest ? ". You have the newest version." : "") : "")];
      if (a.offer) { text.push(`New: ${dated(a.offer.version, a.offer.date).replace("V", "v")}. ${a.offer.notes.join(". ")}`); tools.push(tool("Update", a.name, () => care("update", {id: a.id}, `Updating ${a.name}.`), true)); }
      if (a.needs) text.push(`Version ${a.needs} is out. Update Stream HQ Lite first, under Updates.`);
      if (part && !a.offer) { text.push(part[0]); tools.push(tool(part[1], a.name, () => gamePart(a), true)); }
      if (a.mod === "lost") {
        text.push(`${a.game} wasn't found. In Steam, right-click it, choose Manage, then Browse local files. Copy that folder's address and paste it here.`);
        const box = Object.assign(el("input"), {placeholder: "The game's folder", maxLength: 400}); box.setAttribute("aria-label", `Folder of ${a.game}`); tools.push(box, tool("Put it in the game", a.name, () => { const folder = box.value; box.blur(); gamePart(a, folder); }));
      }
      return careRow(a.name, text, !!a.problem, ...tools, tool("Remove", a.name, () => removeAddon(a)));
    }));
  }
  $("#addon-message").hidden = !c.message; $("#addon-message").textContent = c.message;
  const here = c.missing.find(a => a.removed && "addon:" + a.id === state.kind), lost = c.missing.filter(a => !a.removed), back = lost.filter(a => a.can), ready = c.rows.filter(a => a.offer), old = c.rows.find(a => a.mod === "old"), gone = here || lost.length;
  const say = lost.length ? [`The files of ${names(lost.map(a => a.name))} are gone from this PC, so the rewards and buttons are missing. Nothing else is lost.`, back.length > 1 ? "Get them back" : back.length ? "Get it back" : "Open Setup", () => back.length > 1 ? care("restore", {}, "Getting them back.") : back.length ? getBack(back[0]) : goTo("addons")] :
    here ? [`${here.name} was removed, so this profile can't do anything in the game. Add it again, or remove the profile.`, "Open Setup", () => goTo("addons")] :
    ready.length ? [ready.map(a => `${a.name} ${a.offer.version} is ready. ${a.offer.notes.join(". ")}`).join(" · "), ready.length > 1 ? "Update add-ons" : "Update add-on", () => care("update", {}, "Updating.")] :
    old ? [`${old.name}: ${GAME_PART.old(old.game)[0]}`, "Update it in the game", () => gamePart(old)] : null;
  const bar = $("#addon-bar"); bar.hidden = !say || careLater === say[0] || (!gone && !$("#update-bar").hidden); if (!say) return;
  if ($("#addon-bar-text").textContent !== say[0]) $("#addon-bar-text").textContent = say[0]; $("#addon-bar-go").textContent = say[1]; $("#addon-bar-go").onclick = say[2]; $("#addon-bar-later").onclick = () => { careLater = say[0]; drawCare(); };
}
$("#addon-folder").onclick = () => press("addon/folder");
$("#addon-check").onclick = () => { if (!unsaved()) call("/api/addon/check", {}).then(d => { toast(d.text); refresh(); }, () => {}); };
$("#addon-file").onclick = $("#package-file").onclick = () => $("#addon-pick").click();
async function addFile(file, ok) {
  try {
    const r = await fetch("/api/addon/file" + (ok ? "?ok=1" : ""), {method: "POST", headers: {"X-Stream-HQ": "1"}, body: file}), d = await r.json();
    if (d.ask) return ask("Before you add this", d.ask, "Continue", "Cancel", () => addFile(file, true));
    toast(!r.ok ? d.error : d.everywhere ? `${d.name} is ready. Its pages are in the Actions tab.` : `${d.name} is ready. It's the profile you're in now.`); refresh();
  } catch { toast("Stream HQ Lite isn't answering."); }
}
$("#addon-pick").onchange = e => { const file = e.target.files[0]; e.target.value = ""; if (file && !unsaved()) addFile(file); };
$("#package-save").onclick = async () => {
  try { const r = await fetch("/api/package", {headers: {"X-Stream-HQ": "1"}}); if (!r.ok) throw 0; const a = el("a"), name = state.settings.profiles.find(p => p.id === state.settings.profile).name; a.href = URL.createObjectURL(await r.blob()); a.download = `${name} package.zip`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); toast("Saved in your Downloads folder."); } catch { toast("The package could not be saved."); }
};
let program = localStorage.getItem("program") || "studio", drawnFor = "";
$$("#program button").forEach(b => b.onclick = () => { program = b.dataset.program; localStorage.setItem("program", program); refresh(); });
// ---------- socials, icon and welcome ----------
// ---------- platforms ----------
/* data-for="tiktok twitch" shows something while one of them is chosen. Also: tiktok-only, no-tiktok, many, and a+b for both. */
const wanted = list => list.split(" ").some(w => w === "many" ? chosen().length > 1 : w === "no-tiktok" ? !uses("tiktok") : w.endsWith("-only") ? only(w.slice(0, -5)) : w.split("+").every(uses));
function picks(place, change) {
  const box = $(place); box.replaceChildren(...Object.entries(NAMES).map(([id, name]) => { const c = Object.assign(el("input"), {type: "checkbox", value: id}), l = el("label", "", "check"); c.onchange = change; l.append(c, name); return l; }));
  return () => Object.fromEntries($$("input", box).map(c => [c.value, c.checked]));
}
const setupPicks = picks("#platforms", () => press("settings", {platforms: setupPicks()}));
const NEXT_STEP = {tiktok: "open TikFinity Desktop and connect it to your TikTok account", twitch: "press Connect Twitch, here or in the Setup tab", youtube: "follow the YouTube steps in the Setup tab, so chat and Super Chats come in"};
function welcomeDraw() {
  const picked = welcomePicks(), t = state?.sources.twitch, list = Object.keys(NAMES).filter(p => picked[p]), next = list.filter(p => p !== "twitch" || !t?.signed_in).map(p => NEXT_STEP[p]).join(", then ");
  for (const p of Object.keys(NAMES)) $("#welcome-" + p).hidden = !picked[p];
  $("#welcome-done").disabled = !list.length; $("#welcome-next").hidden = !next; $("#welcome-next").textContent = `Next, ${next}.${picked.tiktok ? " The Setup tab has the rest." : ""}`;
  if (!t) return;
  $("#welcome-twitch-text").textContent = t.signed_in ? `Connected to ${t.login || "your channel"}.` : t.text || (t.ready ? "" : "This copy can't connect to Twitch yet.");
  $("#welcome-twitch-code").hidden = !t.code; if (t.code) { $("#welcome-twitch-letters").textContent = t.code.code; $("#welcome-twitch-link").href = t.code.link; }
  $("#welcome-twitch-connect").hidden = t.signed_in || !!t.code; $("#welcome-twitch-connect").disabled = !t.ready;
}
// Twitch only connects while it is one of the picked places, so the picks are saved first.
$("#welcome-twitch-connect").onclick = async () => { try { await call("/api/settings", {platforms: welcomePicks()}); await press("twitch/connect"); } catch {} };
const welcomePicks = picks("#welcome-platforms", welcomeDraw);
for (const [kind, text, where] of [["sub", "Subs", "twitch"], ["giftsub", "Gifted subs", "twitch"], ["bits", "Bits", "twitch"], ["raid", "Raids", "twitch"], ["superchat", "Super Chats", "youtube"], ["jewels", "Gifts with Jewels", "youtube"], ["member", "Memberships", "youtube"], ["giftmember", "Gifted memberships", "youtube"]]) {
  const box = el("div"), on = Object.assign(el("input"), {type: "checkbox"}), line = el("label", "", "check"), words = el("input"), holder = el("label"); box.dataset.for = where;
  on.onchange = () => press("settings", {alerts: {[kind]: {on: on.checked}}}); words.onchange = () => press("settings", {alerts: {[kind]: {text: words.value}}});
  on.dataset.alertOn = words.dataset.alertText = kind; words.setAttribute("aria-label", text + " alert text"); line.append(on, text); holder.append(words); box.append(line, holder); $("#more-alerts").append(box);
}
$("#twitch-connect").onclick = () => press("twitch/connect"); confirmPress($("#twitch-disconnect"), "Press again to disconnect", () => press("twitch/disconnect"));
/* ---------- first steps, for someone who just installed it. Each one ticks itself off. ---------- */
const CONNECT = {tiktok: "Open TikFinity Desktop and connect it to your TikTok account.", twitch: "Press Connect Twitch in Setup.", youtube: "Follow the YouTube steps in Setup."};
const STEPS = [["live", () => "Connect your stream", () => chosen().map(p => CONNECT[p]).join(" "), "Show me", () => goTo("stream")],
  ["overlay", () => "Put the overlay on your stream", () => "Copy one link and paste it into " + (uses("tiktok") ? "TikTok LIVE Studio or OBS." : "OBS."), "Get the link", () => goTo("link")],
  ["tested", () => "Send yourself a test alert", () => "See what viewers see when someone follows.", "Send a test", () => { goTo("alerts"); press("test_alert", {kind: "follow"}); }],
  ["actions", () => "Choose what viewers can set off", () => "For example, a gift that shows a message on stream.", "Choose actions", () => goTo("events")]];
let stepsKey = "";
function drawSteps() {
  const done = state.settings.first_steps, key = JSON.stringify([done, chosen()]);
  if (!done.live && state.links.some(l => l.ok)) press("settings", {first_steps: {live: true}});
  if (key === stepsKey) return; stepsKey = key;
  $("#steps").hidden = done.hidden || STEPS.every(s => done[s[0]]);
  $("#steps-list").replaceChildren(...STEPS.map(([id, title, text, label, go]) => {
    const line = el("li", "", done[id] ? "done" : ""), words = el("div"); words.append(el("b", title() + (done[id] ? " ✓" : "")), el("span", text())); line.append(words);
    if (!done[id]) { const b = el("button", label); b.onclick = go; line.append(b); } return line;
  }));
}
$("#steps-hide").onclick = () => press("settings", {first_steps: {hidden: true}});
function drawPlatforms() {
  const s = state.settings, list = chosen(), key = list.join();
  if (key !== drawnFor) {
    if (!uses("tiktok")) { layout = "wide"; program = "obs"; if (openedIn.actions === "icons" || openedIn.actions === "likes" && !uses("youtube")) openPage("events"); } else if (drawnFor && !drawnFor.includes("tiktok")) program = localStorage.getItem("program") || "studio";
    drawnFor = key; $$("[data-for]").forEach(x => x.classList.toggle("off-platform", !wanted(x.dataset.for))); if (!rulesDirty) rows = null;
    $("[data-page=events] span").textContent = uses("tiktok") ? "Gifts and follows" : "Events"; $("#top-title").textContent = only("tiktok") ? "Top gifters" : "Top supporters";
    $("#events-title").textContent = only("tiktok") ? "Gifts, follows and shares" : (t => t[0].toUpperCase() + t.slice(1))([...(uses("tiktok") ? ["gifts", "shares"] : []), ...(uses("twitch") ? ["subs", "Bits", "raids"] : []), ...(uses("youtube") ? ["Super Chats", "memberships"] : []), only("youtube") ? "subscribers" : "follows"].join(", ").replace(/, ([^,]*)$/, " and $1"));
    $$("#filter button")[2].textContent = only("tiktok") ? "Gifts" : uses("tiktok") ? "Gifts and events" : "Events"; $("[data-alert=follow]").textContent = only("youtube") ? "Test subscriber" : "Test follow";
    $$("[data-set='goal.kind'] option").forEach(o => o.hidden = o.disabled = !state.available.goals.includes(o.value)); sizePreview();
  }
  $$("#platforms input").forEach(c => c.checked = uses(c.value));
  drawSteps();
  $("#links").replaceChildren(...state.links.map(l => el("span", l.text, "pill" + (l.ok ? " ok" : ""))));
  $$("[data-alert-on]").forEach(x => x.checked = s.alerts[x.dataset.alertOn].on); $$("[data-alert-text]").forEach(x => { if (x !== document.activeElement) x.value = s.alerts[x.dataset.alertText].text; });
  const t = state.sources.twitch, live = state.links.find(l => l.platform === "twitch")?.ok; $("#twitch-code").hidden = !t.code; if (t.code) { $("#twitch-letters").textContent = t.code.code; $("#twitch-link").href = t.code.link; }
  $("#twitch-about").textContent = t.signed_in ? `Connected to ${t.login || "your channel"}.${live && t.missing.length ? " Twitch didn't allow everything. Subs, Bits and channel points need Affiliate or Partner. After you become one, disconnect and connect again." : ""}`
    : "Nothing to install. The app only asks to read: your chat, followers, subs, Bits and channel points. It can't post or change anything.";
  $("#twitch-text").textContent = t.text || (t.ready ? "" : "This copy can't connect to Twitch yet."); $("#twitch-connect").hidden = t.signed_in || !!t.code; $("#twitch-connect").disabled = !t.ready; $("#twitch-disconnect").hidden = !t.signed_in; $("#youtube-text").textContent = state.sources.youtube.text;
}
const SITES = ["TikTok", "YouTube", "Twitch", "Facebook", "Instagram", "X", "Threads", "Snapchat", "Discord", "Kick", "Bluesky", "Reddit", "Website"], EMPTY_NAME = "@yourname";
let socialKey = "";
const saveSocials = list => press("settings", {socials: {list}});
// The name the app already knows for a site, so nobody types it twice.
const knownName = site => ({TikTok: state.settings.handle, YouTube: state.settings.youtube.channel, Twitch: state.sources.twitch.login})[site] || "";
function drawSocials() {
  const list = state.settings.socials.list, key = JSON.stringify(list); if (key === socialKey) return; socialKey = key;
  $("#socials").replaceChildren(...list.map((x, i) => {
    const line = el("div", "", "row social"), name = Object.assign(el("input"), {value: x.name, maxLength: 40}), site = el("select"), b = el("button", "Remove");
    const save = (where, who) => saveSocials(list.map((y, n) => n === i ? {site: where, name: who} : y));
    site.append(...[...new Set([...SITES, x.site].filter(Boolean)), "Other"].map(o => Object.assign(el("option", o === "Other" ? "Other…" : o), {value: o}))); site.value = x.site;
    site.setAttribute("aria-label", `Where, social ${i + 1}`); name.setAttribute("aria-label", `Name, social ${i + 1}`);
    site.onchange = () => {
      if (site.value !== "Other") return save(site.value, [EMPTY_NAME, knownName(x.site)].includes(name.value) && knownName(site.value) || name.value);
      const own = Object.assign(el("input"), {maxLength: 20, placeholder: "Name of the site"}); own.setAttribute("aria-label", `Where, social ${i + 1}`);
      own.onchange = () => own.value.trim() && save(own.value.trim(), name.value); site.replaceWith(own); own.focus();
    };
    name.onchange = () => save(x.site, name.value); b.onclick = () => saveSocials(list.filter((_, n) => n !== i));
    line.append(site, name, b); return line;
  }));
}
$("#social-add").onclick = () => {
  const used = state.settings.socials.list, site = [...chosen().map(p => NAMES[p]), ...SITES].find(x => !used.some(u => u.site === x)) ?? "Website";
  saveSocials([...used, {site, name: knownName(site) || EMPTY_NAME}]);
};
const newIcon = () => { $$(".own-icon, header img").forEach(i => i.src = "icon.png?" + Date.now()); $$(".own-logo").forEach(i => i.src = "logo.png?" + Date.now()); };
$$(".icon-pick").forEach(b => b.onclick = () => $("#icon-file").click());
$("#icon-file").onchange = async e => {
  const file = e.target.files[0]; e.target.value = ""; if (!file) return;
  try {
    // The whole picture, made smaller if needed. Nothing is cut off or redrawn.
    const bitmap = await createImageBitmap(file), k = Math.min(1, 512 / Math.max(bitmap.width, bitmap.height)), side = Math.round(Math.max(bitmap.width, bitmap.height) * k), canvas = Object.assign(el("canvas"), {width: side, height: side});
    canvas.getContext("2d").drawImage(bitmap, (side - bitmap.width * k) / 2, (side - bitmap.height * k) / 2, bitmap.width * k, bitmap.height * k);
    const send = async (path, from) => { const r = await fetch(path, {method: "POST", headers: {"X-Stream-HQ": "1"}, body: await new Promise(done => from.toBlob(done, "image/png"))}); if (!r.ok) throw 0; };
    await send("/api/icon", canvas);
    // The app needs a square icon. The overlay also gets the picture in its own shape, so a wide logo isn't tiny.
    const shape = Object.assign(el("canvas"), {width: Math.max(1, Math.round(bitmap.width * k)), height: Math.max(1, Math.round(bitmap.height * k))}); shape.getContext("2d").drawImage(bitmap, 0, 0, shape.width, shape.height);
    await send("/api/logo", shape); newIcon(); refresh();
  } catch { toast("That picture could not be used. Try a PNG or JPG."); }
};
$("#icon-reset").onclick = async () => { await fetch("/api/icon", {method: "POST", headers: {"X-Stream-HQ": "1"}}); newIcon(); refresh(); };
/* ---------- shortcuts and the app's own icon ---------- */
async function toIco(file) {  // one file with every size Windows asks for, each a PNG
  const bitmap = await createImageBitmap(file), pictures = [];
  for (const side of [256, 64, 48, 32, 16]) {
    const k = side / Math.max(bitmap.width, bitmap.height), canvas = Object.assign(el("canvas"), {width: side, height: side}), pen = canvas.getContext("2d");
    pen.imageSmoothingQuality = "high"; pen.drawImage(bitmap, (side - bitmap.width * k) / 2, (side - bitmap.height * k) / 2, bitmap.width * k, bitmap.height * k);
    pictures.push([side, await (await new Promise(done => canvas.toBlob(done, "image/png"))).arrayBuffer()]);
  }
  const head = new DataView(new ArrayBuffer(6 + 16 * pictures.length)); head.setUint16(2, 1, true); head.setUint16(4, pictures.length, true);
  let at = head.byteLength;
  pictures.forEach(([side, data], i) => { const o = 6 + 16 * i; head.setUint8(o, side % 256); head.setUint8(o + 1, side % 256); head.setUint16(o + 4, 1, true); head.setUint16(o + 6, 32, true); head.setUint32(o + 8, data.byteLength, true); head.setUint32(o + 12, at, true); at += data.byteLength; });
  return new Blob([head, ...pictures.map(p => p[1])]);
}
async function appIcon(body) {
  const r = await fetch("/api/shortcut/icon", {method: "POST", headers: {"X-Stream-HQ": "1"}, body}), d = await r.json();
  toast(r.ok ? "Icon changed. Shortcuts you already have change too." : d.error); refresh();
}
$("#app-icon-pick").onclick = () => $("#app-icon-file").click();
$("#app-icon-file").onchange = async e => { const file = e.target.files[0]; e.target.value = ""; if (file) try { await appIcon(await toIco(file)); } catch { toast("That picture could not be used. Try a PNG or JPG."); } };
$("#app-icon-reset").onclick = () => appIcon("").catch(() => toast("Stream HQ Lite isn't answering."));
const shortcut = (places, text) => call("/api/shortcut", {places}).then(() => toast(text), () => {});
$("#shortcut-desktop").onclick = () => shortcut(["desktop"], "Stream HQ Lite is on your desktop.");
$("#shortcut-start").onclick = () => shortcut(["start"], "Stream HQ Lite is in your Start menu.");
$("#welcome-done").onclick = async () => {
  try {
    const platforms = welcomePicks(), handle = platforms.tiktok ? $("#welcome-handle").value.trim() : "", channel = platforms.youtube ? $("#welcome-channel").value.trim() : "", t = state.sources.twitch, twitch = platforms.twitch && t.login || "";
    await call("/api/settings", {welcomed: true, platforms, handle, youtube: {channel}, stream_name: $("#welcome-name").value.trim() || handle || twitch || channel || "My Stream"});
    if (state.shortcuts && !state.installed && $("#welcome-shortcut").checked) shortcut(["desktop", "start"], "Stream HQ Lite is on your desktop and in your Start menu.");
    $("#welcome").close(); if (platforms.youtube || platforms.twitch && !t.signed_in) { goTo("stream"); } refresh();
  } catch {}
};
$("#welcome").addEventListener("cancel", () => press("settings", {welcomed: true}));
$("#look-try").onclick = () => call("/api/look", {do: "try", code: $("#look-code").value}).then(() => { $("#look-code").value = ""; toast("Check the preview. It isn't on stream yet."); refresh(); }, () => {});
$("#look-use").onclick = () => press("look", {do: "use", name: $("#look-name").value}).then(() => $("#look-name").value = "");
$("#look-drop").onclick = () => press("look", {do: "drop"});
$("#design").onchange = () => press("look", {do: "choose", id: $("#design").value});
$("#design-all").onclick = () => press("look", {do: "choose", id: state.look.current, everywhere: true}).then(() => toast("Every profile uses this design now."));
$("#design-name").onchange = () => press("look", {do: "rename", id: state.look.current, name: $("#design-name").value});
// Buttons that throw something away ask for a second press.
function confirmPress(button, question, act) { let armed; const text = button.textContent; button.onclick = () => { if (armed) { clearTimeout(armed); armed = 0; button.textContent = text; act(); } else { button.textContent = question; armed = setTimeout(() => { armed = 0; button.textContent = text; }, 4000); } }; }
confirmPress($("#design-remove"), "Press again to remove", () => press("look", {do: "remove", id: state.look.current}));
confirmPress($("#points-reset"), "Press again. This can't be undone", () => press("points_reset"));
$("#save-queue").onclick = () => press("saved_keep"); $("#saved-send").onclick = () => press("saved_send"); confirmPress($("#saved-delete"), "Press again to delete", () => press("saved_delete"));
confirmPress($("#clear-queue"), "Press again to clear", () => press("clear_queue"));
confirmPress($("#new-stream"), "Press again to reset", () => press("new_stream"));
confirmPress($("#quit"), "Press again to close", () => press("quit"));

function sizePreview() {
  const [w, h] = layout === "wide" ? [1920, 1080] : [1080, 1920], frame = $("#preview"), stage = $("#stage");
  const scale = Math.min(stage.parentElement.clientWidth - 36, 900) / w, fit = Math.min(scale, Math.max(360, Math.min(620, innerHeight - 330)) / h);
  Object.assign(stage.style, {width: w * fit + "px", height: h * fit + "px"});
  Object.assign(frame.style, {width: w + "px", height: h + "px", transform: `scale(${fit})`});
  const src = `/overlay?draft=1&v=${encodeURIComponent(previewKey)}${layout === "wide" ? "" : "&layout=portrait"}`; if (!frame.src.endsWith(src)) frame.src = src;
}
addEventListener("resize", () => tab === "overlay" && sizePreview());

let templateKey = "", queueKey = "";
function drawTemplates() {
  const key = state.template + state.templates.length; if (key === templateKey) return; templateKey = key;
  for (const place of ["#templates", "#welcome-templates"]) $(place).replaceChildren(...state.templates.map(t => {
    const b = el("button", t.name, "template"), bar = el("i"), on = t.id === state.template; Object.assign(b.style, {background: t.face, color: t.text}); bar.style.background = `linear-gradient(90deg, ${t.accent}, ${t.second})`;
    b.append(bar, el("small", on ? "In use" : "Use this")); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); b.onclick = () => press("template", {id: t.id}); return b;
  }));
}
// Only redrawn when it changes, so a Remove button stays put while you press it.
function drawQueue() {
  const shown = state.queue.slice(0, 100), key = JSON.stringify(shown) + state.queue.length; if (key === queueKey) return; queueKey = key;
  $("#queue").replaceChildren(...shown.map(q => { const line = el("li"), row = el("span"), b = el("button", "Remove"); b.setAttribute("aria-label", `Remove ${q.text} from ${q.sender}`); b.onclick = () => press("queue_remove", {id: q.id}); row.append(el("span", `${q.text} from ${q.sender}`), b); line.append(row); return line; }));
  if (state.queue.length > shown.length) $("#queue").append(el("li", `and ${(state.queue.length - shown.length).toLocaleString()} more`));
}

function draw() {
  const s = state.settings, seven = state.kind === "seven", game = state.game_rewards, profile = s.profiles.find(p => p.id === s.profile);
  document.body.classList.toggle("is-seven", seven); document.body.classList.toggle("has-seven", state.has_seven); document.body.classList.toggle("has-game", game); drawPlatforms(); drawProfiles(); drawPhone(); drawOwn();
  const root = document.documentElement.style; for (const [name, value] of Object.entries(state.colors)) root.setProperty("--" + name, value); root.colorScheme = state.colors.scheme;
  drawTemplates(); $("#hard-to-read").hidden = state.readable; $("#logo-none").hidden = state.has_logo; $$("[data-shown]").forEach(b => b.checked = s.overlay[s.profile][b.dataset.shown]);
  $("#alive").textContent = state.alive ?? "–";
  if (state.gift_icons.stamp !== giftStamp) { giftStamp = state.gift_icons.stamp; loadGifts(); }
  const g = state.gift_icons; $("#icons-get").hidden = g.getting || !g.missing;
  $("#icons-note").textContent = g.getting ? `Getting pictures from TikTok. ${g.missing.toLocaleString()} to go.` : g.trouble || (!g.missing ? "You have every picture in the list." : `${g.missing.toLocaleString()} pictures aren't here yet.`);
  $("#icon-count").textContent = state.gift_icons.count ? `${state.gift_icons.count.toLocaleString()} icons` : "None yet"; $("#strip-on").checked = s.overlay[s.profile].gift_strip; $("#strip-link").textContent = state.address + "gifts" + (program === "studio" ? "?x=a.html" : "");
  $("#handle-missing").hidden = !!s.handle;
  $("#title").textContent = s.stream_name || "Stream HQ Lite";
  $$("#filter button").forEach(b => b.classList.toggle("on", b.dataset.filter === filter));
  $$("#layout button").forEach(b => b.classList.toggle("on", b.dataset.layout === layout));
  $("#stats").replaceChildren(...[["viewers", "Viewers"], ["likes", "Likes"], ["followers", only("youtube") ? "New subscribers" : "New followers"], ["shares", "Shares"], ["gifts", "Gifts"], ["coins", "Coins"], ["subs", "New subs"], ["bits", "Bits"], ["superchats", "Super Chats"]].filter(([k]) => k in state.stats).map(([k, t]) => { const d = el("div"); d.append(el("b", state.stats[k].toLocaleString()), el("span", t)); return d; }));
  const shown = state.events.filter(e => filter === "all" || (filter === "chat" ? e.kind === "chat" : ["gift", "reward"].includes(e.kind)));
  const key = filter + (shown.at(-1)?.id ?? "") + shown.length;
  if (key !== feedKey) {
    feedKey = key; const feed = $("#feed"), top = feed.scrollTop;
    feed.replaceChildren(...shown.reverse().map(e => { const p = el("p", "", e.kind); p.append(el("time", new Date(e.at * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"}))); if (e.tag) p.append(el("i", e.tag, "tag")); if (e.who) p.append(el("b", e.who)); p.append(e.text); return p; }));
    if (!shown.length) feed.append(el("p", only("tiktok") ? "Chat, gifts and follows show up here once TikFinity is connected and you're live." : "Chat, follows and everything else viewers do show up here once you're connected.", "system")); feed.scrollTop = top;
  }
  $("#game-status").textContent = state.game.text; $("#game-status").className = "status " + state.game.state;
  $("#rewards-toggle").textContent = state.rewards_on ? "Turn rewards off" : "Turn rewards on"; $("#rewards-toggle").classList.toggle("main", !state.rewards_on);
  $("#hazards").textContent = (state.hazards_paused ? "Resume " : "Pause ") + (seven ? "zombies" : "chaos");
  $("#queue-count").textContent = state.queue.length ? `(${state.queue.length.toLocaleString()}${state.zombies ? `, ${state.zombies.toLocaleString()} zombies` : ""})` : ""; $("#clear-queue").disabled = !state.queue.length;
  drawQueue(); drawSaved(); drawFriends(); drawExtras();
  $("#elsewhere").hidden = !state.elsewhere; $("#elsewhere").textContent = `${state.elsewhere} more waiting in your other profiles.`;
  drawPanel(); const giftCounts = JSON.stringify(state.gifts); if (giftCounts !== giftCountKey) { giftCountKey = giftCounts; $("#gift-counts").replaceChildren(...state.gifts.map(([name, count, icon]) => { const line = el("li", "", "gift-line"); if (icon) line.append(giftImage(icon)); line.append(`${count.toLocaleString()} x ${name}`); return line; })); }
  $("#top").replaceChildren(...state.top.map(t => el("li", `${t.name}: ${t.text}`)));
  $("#timer").textContent = clock(state.elapsed); $("#timer-toggle").textContent = state.timer ? "Pause" : "Start";
  $("#notice-toggle").textContent = s.notice.on ? "Hide notice" : "Show notice"; $("#notice-toggle").classList.toggle("main", s.notice.on);
  const studio = program === "studio"; $$("#program button").forEach(b => b.classList.toggle("on", b.dataset.program === program)); $("#studio-hint").hidden = !studio;
  // LIVE Studio only takes links with something like a file name in them.
  $("#overlay-link").textContent = state.address + "overlay?" + (layout === "wide" ? "" : "layout=portrait") + (studio ? (layout === "wide" ? "" : "&") + "x=a.html" : "");
  $("#overlay-size").textContent = `Set the source to ${layout === "wide" ? "1920 wide and 1080 high" : "1080 wide and 1920 high"}. The background is see-through.`;
  $("#show-profile").textContent = profile.name;
  $$("[data-show]").forEach(b => { b.checked = s.overlay[s.profile][b.dataset.show]; if (b.dataset.show === "gift_strip") b.nextSibling.textContent = uses("tiktok") ? SHOWS.gift_strip : "What viewers can do, and what it does"; b.parentElement.hidden = b.dataset.show === "reward_list" && !game || state.available.hidden_shows.includes(b.dataset.show); });
  $("#draft-bar").hidden = !state.look.draft; $("#design-profile").textContent = profile.name; drawSocials();
  const designs = JSON.stringify(state.look.designs); if (designs !== designKey) { designKey = designs; options($("#design"), state.look.designs.map(d => [d.id, d.name]), state.look.current); }
  if ($("#design") !== document.activeElement) $("#design").value = state.look.current;
  $("#design-old").hidden = !state.look.old; $("#design-remove").hidden = $("#design-name-row").hidden = !state.look.own; if ($("#design-name") !== document.activeElement) $("#design-name").value = state.look.designs.find(d => d.id === state.look.current)?.name ?? "";
  if (state.look.preview !== previewKey) { previewKey = state.look.preview; sizePreview(); }
  if (appIconKey !== state.app_icon) { appIconKey = state.app_icon; $("#app-icon").href = $("#app-icon-now").src = "app.ico?" + appIconKey; }
  $("#app-icon-reset").hidden = !state.app_icon; $$(".shortcut-only").forEach(x => x.hidden = !state.shortcuts); $("#welcome-shortcut-row").hidden = !state.shortcuts || state.installed;
  $("#icon-reset").hidden = !state.own_icon; $("#wallets").textContent = state.wallets ? `${state.wallets.toLocaleString()} viewers have points` : ""; $$(".points").forEach(x => x.hidden = !s.points.on);
  if (startersKey !== (startersKey = state.starters.map(x => x.name).join("|"))) $("#starters").replaceChildren(...state.starters.map((x, number) => { const line = el("li", "", "starter"), text = el("div"), b = el("button", "Add"); b.setAttribute("aria-label", "Add " + x.name); text.append(el("b", x.name), el("span", x.about)); b.onclick = () => unsaved() || call("/api/starter", {number}).then(() => { toast(`Added. It's the profile you're in now.`); refresh(); }, () => {}); line.append(text, b); return line; }));
  if ($("#welcome").open) welcomeDraw();
  if (!s.welcomed && !$("#welcome").open && !welcomed) { welcomed = true; $("#welcome-name").value = s.stream_name === "My Stream" ? "" : s.stream_name; welcomeDraw(); $("#welcome").showModal(); }
  $("#launch").textContent = state.launch; drawUpdates(); drawCare();
  $("#setup-local").hidden = s.game.mode !== "local"; $("#setup-server").hidden = s.game.mode !== "server";
  for (const f of $$("[data-set]")) if (f !== document.activeElement) { const v = dig(s, f.dataset.set) || (f.type === "color" ? s.accent : dig(s, f.dataset.set)); if (f.type === "checkbox") f.checked = v; else if (f.value !== String(v)) f.value = v; }
  const can = s.profile + JSON.stringify(state.actions);
  if (can !== actionKey) { actionKey = can; options($("#try-action"), Object.entries(state.actions), Object.keys(state.actions)[0] ?? ""); $("#try-action").onchange(); if (!rulesDirty) rows = null; if (!commandsDirty) commandRows = null; }
  if (!rulesDirty && JSON.stringify(rows) !== JSON.stringify(state.rules)) { rows = structuredClone(state.rules); drawRules(); }
  if (!commandsDirty && JSON.stringify(commandRows) !== JSON.stringify(state.commands)) { commandRows = structuredClone(state.commands); drawCommands(); }
  if (state.creatures.length !== creatureList.children.length) creatureList.replaceChildren(...state.creatures.map(c => Object.assign(el("option"), {value: c})));
  const missing = seven && state.creatures.length ? [...new Set(state.rules.map(r => r.action).filter(a => a.startsWith("spawn:") && a !== "spawn:random" && !state.creatures.includes(a.slice(6))))] : [];
  $("#unknown").hidden = !missing.length; $("#unknown").textContent = "Your game doesn't have: " + missing.map(m => m.slice(6)).join(", ") + ". Pick something else for those rows.";
}
let savedKey = "";
function drawSaved() {
  const {count, rows} = state.saved, key = count + JSON.stringify(rows); $("#save-queue").disabled = !state.queue.length; if (key === savedKey) return; savedKey = key;
  $("#saved-count").textContent = count ? `(${count.toLocaleString()})` : ""; $("#saved-all").hidden = !count;
  $("#saved").replaceChildren(...rows.map(q => {
    const line = el("li"), row = el("span"), text = el("span", `${q.text} from ${q.sender}`), send = el("button", "Send"), gone = el("button", "Delete");
    if (q.why) text.append(el("small", q.maybe ? `May have arrived already. ${q.why}` : q.why));
    send.setAttribute("aria-label", `Send ${q.text} from ${q.sender}`); gone.setAttribute("aria-label", `Delete ${q.text} from ${q.sender}`);
    send.onclick = () => press("saved_send", {id: q.id}); confirmPress(gone, "Sure?", () => press("saved_delete", {id: q.id})); row.append(text, send, gone); line.append(row); return line;
  }));
  if (count > rows.length) $("#saved").append(el("li", `and ${(count - rows.length).toLocaleString()} more`));
}
/* ---------- a game add-on's own controls, see panels.py ---------- */
let panelKey = "", panelOptions = "";
const panelButtons = () => $$("#panel-buttons button").forEach(b => b.disabled = b.dataset.off === "1" || (b.dataset.checked === "1" && !$("#panel-check").checked));
function drawPanel() {
  const p = state.panel, key = JSON.stringify(p); $("#game-panel").hidden = !p; if (!p || key === panelKey) return; panelKey = key;
  $("#panel-title").textContent = p.title; $("#panel-text").textContent = p.text; $("#panel-text").className = "status " + p.status;
  $("#panel-copy-row").hidden = !p.copy; $("#panel-copy").textContent = p.copy;
  $("#panel-notes").hidden = !p.notes.length; $("#panel-notes").replaceChildren(...p.notes.map(n => el("li", n)));
  $("#panel-link-row").hidden = !p.link; if (p.link) { $("#panel-link").textContent = p.link[0]; $("#panel-link").href = p.link[1]; }
  $("#panel-check-row").hidden = !p.check; $("#panel-check-text").textContent = p.check; if (!p.check) $("#panel-check").checked = false;
  $("#panel-buttons").replaceChildren(...p.buttons.map(b => { const button = el("button", b.label, b.main ? "main" : ""); button.dataset.off = b.off ? "1" : ""; button.dataset.checked = b.checked ? "1" : "";
    button.onclick = () => { button.disabled = true; call("/api/panel", {button: b.id, checked: $("#panel-check").checked}).catch(() => {}).then(() => { panelKey = ""; refresh(); }); }; return button; }));
  panelButtons(); const options = JSON.stringify(p.options); if (options === panelOptions) return; panelOptions = options;
  $("#panel-options").replaceChildren(...p.options.map(o => {
    const tick = typeof o.value === "boolean", box = Object.assign(el("input"), tick ? {type: "checkbox", checked: o.value} : {value: o.value, maxLength: 2000, autocomplete: "off"}), line = el("label", "", tick ? "check" : "");
    box.onchange = () => call("/api/panel", {option: o.id, value: tick ? box.checked : box.value}).catch(() => {}).then(() => { panelKey = panelOptions = ""; refresh(); });
    line.append(...(tick ? [box, o.label] : [o.label, box])); return line;
  }));
}
$("#panel-check").onchange = panelButtons;
$("#panel-copy-button").onclick = () => navigator.clipboard.writeText($("#panel-copy").textContent).then(() => toast("Copied."), () => toast("Select the text and press Ctrl+C."));
let friendsKey = "";
function drawFriends() {
  const f = state.friends, s = state.settings.friends; $("#friends").hidden = !f; if (!f) return;
  $("#friends-status").textContent = !s.on ? "" : f.mod ? "Your world is ready for friends." : "Waiting for your game. Load your world with this add-on's game mod, version 1.2.0 or newer.";
  const key = JSON.stringify([f.people, s.allow]); if (key === friendsKey) return; friendsKey = key;
  $("#friends-list").replaceChildren(...f.people.map(p => {
    const line = el("li", "", "starter"), text = el("div"), b = el("button", p.allowed ? "Remove" : "Allow", p.allowed ? "" : "main"); b.setAttribute("aria-label", `${b.textContent} ${p.name}`);
    text.append(el("b", p.name), el("span", !p.allowed ? "wants to send rewards" : p.here ? `in your world, ${p.alive} alive, ${p.delivered} delivered` : "allowed, not here now"));
    b.onclick = () => press(p.allowed ? "friend_remove" : "friend_allow", {id: p.id}); line.append(text, b); return line;
  }), ...(f.people.length ? [] : [el("li", "No friends yet. When one joins your world with this add-on and turns rewards on, they show up here.")]));
  $("#friends-kinds").replaceChildren(...Object.entries(f.kinds).map(([kind, text]) => {
    const line = el("label", "", "check"), box = Object.assign(el("input"), {type: "checkbox", checked: s.allow.includes(kind)});
    box.onchange = () => press("settings", {friends: {allow: box.checked ? [...s.allow, kind] : s.allow.filter(k => k !== kind)}}); line.append(box, text); return line;
  }));
}
let appIconKey = "", giftCountKey = "", designKey = "", previewKey = "", welcomed = false, actionKey = "", later = "", version = "";
function drawUpdates() {
  const news = {updates: !!state.updates.offer, addons: state.addons.some(a => a.problem) || state.addon_care?.rows.some(a => a.offer || a.mod === "old") || state.addon_care?.missing.some(a => !a.removed)}; $$("#setup-items button").forEach(b => b.classList.toggle("news", !!news[b.dataset.page]));
  if (openedIn.setup === "game" && state.kind !== "seven") openPage("stream");
  const place = state.updates.support, sends = state.updates.reports; $("#report").textContent = place ? `Copy report and open ${inDiscord(place) ? "Discord" : "the support page"}` : "Copy problem report";
  $("#report").classList.toggle("main", !sends); $("#report-first").hidden = !sends || !!checked; $("#report-view").hidden = !checked; $("#report-self").hidden = $("#report-where").hidden = sends && !checked;
  $("#report-where").textContent = (sends ? "You can also post it yourself. " : "") + (place ? `${inDiscord(place) ? "Discord opens by itself." : "The support page opens in your browser."} Paste the report there with Ctrl+V, or add the saved file.` : "Send it to the person who gave you the app.");
  $("#report-promise").textContent = sends ? "Nothing is sent until you press Send report. It goes to a private channel for the people who make this app." : "Nothing is sent by itself: you can read it all before you post it.";
  const u = state.updates; if (version && version !== u.version) return location.reload(); version = u.version;
  $("#version").textContent = "Version " + u.version;
  $("#update-bar").hidden = !u.offer || later === u.offer.version;
  $("#update-now").hidden = !u.offer;
  if (u.offer) $("#update-text").textContent = `Version ${u.offer.version} is ready. ${u.offer.notes.join(". ")}`;
  $("#update-check").hidden = !u.automatic; $("#update-back").hidden = !u.back;
  $("#update-note").textContent = u.failed ? `Version ${u.failed} didn't start, so the app went back to ${u.version}. Send a problem report.` : u.offer ? `Version ${u.offer.version} is ready.` : u.automatic ? u.message : "If you're sent an update file, install it here. There's no need to unzip it.";
}
function ask(title, text, yes, no, go) {
  $("#ask-title").textContent = title; $("#ask-text").textContent = text; $("#ask-yes").textContent = yes; $("#ask-no").textContent = no;
  $("#ask-yes").onclick = () => { $("#ask").close(); go(); }; $("#ask-no").onclick = () => $("#ask").close(); $("#ask").showModal();
}
async function updating(what, yes = "Update now", body = "{}", now = "") {  // while live or with rewards on, the app asks first
  toast("Getting it ready. The app restarts by itself.");
  try {
    const r = await fetch(`/api/update/${what}${now}`, {method: "POST", headers: {"X-Stream-HQ": "1"}, body}), d = await r.json();
    if (!r.ok) return toast(d.error);
    if (d.ask) { toast("Nothing has changed yet."); return ask(`${yes}, or wait?`, d.ask, yes, "Wait", () => updating(what, yes, body, "?now=1")); }
    toast("Restarting.");
  } catch { toast("The app didn't answer. Try again."); }
}
$("#update-now").onclick = $("#update-install").onclick = () => updating("install");
$("#update-later").onclick = () => { later = state.updates.offer.version; drawUpdates(); };
$("#update-check").onclick = () => { later = careLater = ""; press("update/check"); };
$("#update-file").onclick = () => $("#update-pick").click();
$("#update-pick").onchange = async e => {
  const file = e.target.files[0]; e.target.value = ""; if (!file) return;
  updating("file", "Update now", file);
};
confirmPress($("#update-back"), "Press again to go back", () => updating("back", "Go back now"));
// Outside links go through the app, so they open in Discord or the default browser. This window belongs to Edge or Chrome.
const inDiscord = url => /^https:\/\/discord\.(gg|com)\//.test(url);
const openLink = url => call("/api/link", {url}).catch(() => {});
document.addEventListener("click", e => { const a = e.target.closest("a[target=_blank]"); if (a) { e.preventDefault(); openLink(a.href); } });
let checked = null;  // the report the user is reading. Exactly this is sent, copied or saved.
const asText = r => `What happened:\n${r.what}\n\nReach me: ${r.who || "not given"}\n\n----------\n${r.details}`;
async function makeReport() {  // the user's own words first, then the details
  const what = $("#report-what").value.trim(), who = $("#report-who").value.trim();
  if (!what) { $("#report-what").focus(); toast("Write in a few words what happened first."); return null; }
  const r = await fetch("/api/report", {headers: {"X-Stream-HQ": "1"}}); if (!r.ok) throw 0;
  return {what, who, details: await r.text()};
}
async function reportText() { const r = checked || await makeReport(); return r ? asText(r) : ""; }
function showReport(report) {
  checked = report; $("#report-text").value = report ? asText(report) : ""; $("#report-note").textContent = "";
  $("#report-send").disabled = false; $("#report-send").textContent = "Send report"; drawUpdates();
}
$("#report-what").oninput = $("#report-who").oninput = () => { if (checked) showReport(null); };  // new words have to be read again
$("#report-check").onclick = async () => {
  try { const report = await makeReport(); if (report) { showReport(report); $("#report-send").scrollIntoView({block: "nearest"}); } } catch { toast("The report could not be made. Try again."); }
};
$("#report-send").onclick = async () => {
  const button = $("#report-send"), report = checked; button.disabled = true; button.textContent = "Sending…"; $("#report-note").textContent = "";
  try {
    await call("/api/report/send", report); if (checked === report) { $("#report-what").value = $("#report-who").value = ""; showReport(null); } toast("Your report was sent. Thank you!");
  } catch (error) {
    if (checked === report) { button.disabled = false; button.textContent = "Try again"; $("#toast").hidden = true; $("#report-note").textContent = error instanceof TypeError ? "Stream HQ Lite isn't answering." : error.message; }
  }
};
$("#report").onclick = async () => {
  try {
    const text = await reportText(), place = state.updates.support; if (!text) return;
    await navigator.clipboard.writeText(text); toast(place ? "Copied. Paste it there with Ctrl+V." : "Copied. Paste it into a message with Ctrl+V."); if (place) openLink(place);
  } catch { toast("The report could not be copied. Try Save it as a file."); }
};
$("#report-save").onclick = async () => {
  try { const text = await reportText(); if (!text) return; const a = el("a"); a.href = URL.createObjectURL(new Blob([text], {type: "text/plain"})); a.download = "Stream HQ Lite problem report.txt"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); toast("Saved in your Downloads folder."); } catch { toast("The report could not be saved. Try again."); }
};
async function refresh() { try { state = await call("/api/state"); $("#offline").hidden = true; draw(); } catch (error) { if (error instanceof TypeError) $("#offline").hidden = false; else console.error(error); } }
showTab("live"); refresh(); setInterval(refresh, 1000);
