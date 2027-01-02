"use strict";
/* Stream Events' three pages in the Actions tab. It uses the app's own helpers from app.js. */
(() => {
  const ID = "stream-events", SAFE = "safetime", button = (text, act, cls = "") => Object.assign(el("button", text, cls), {onclick: act}), send = (what, body = {}) => call("/api/extra", {id: ID, do: what, ...body});
  const gamePage = extraPage("actions", "mixes", "Combos and bosses", "M8 4l8 8M16 4l-8 8M4 20l6-6M20 20l-6-6M4 4l3 3M20 4l-3 3");
  const callPage = extraPage("actions", "calls", "Group calls", "M8.5 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM15.5 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 19c0-3.5 2.5-5 5.5-5s5.5 1.5 5.5 5M15.5 14c3 0 5.5 1.500 5.500 5");
  const giftPage = extraPage("actions", "history", "Gift history", "M5 3.5h14v17H5zM8.500 8h7M8.500 12h7M8.500 16h4");
  let mine = null, drawn = "";
  /* A list that is edited here and saved as a whole, like the gift list. */
  function editor(kind, draw) {
    const note = el("span"), undo = button("Undo changes", () => { self.dirty = false; self.rows = structuredClone(mine[kind]); draw(); }), save = button("Save", async () => {
      try { await send(kind, {rows: self.rows}); self.dirty = false; self.rows = null; self.seen = ""; toast("Saved."); refresh(); } catch {} }, "main");
    note.setAttribute("role", "status");
    const self = {rows: null, dirty: false, seen: "", bar: el("div", "", "row"), show() { note.textContent = self.dirty ? "Not saved yet" : ""; undo.hidden = !self.dirty; },
      touch(again) { self.dirty = true; if (again === true) draw(); else self.show(); },
      fresh(key) { if (!self.dirty && key !== self.seen) { self.seen = key; self.rows = structuredClone(mine[kind]); draw(); } }};
    self.bar.append(save, undo, note); return self;
  }
  const field = (name, input) => { const l = el("label", name); l.append(input); return l; };
  const input = (row, key, touch, more = {}) => { const i = Object.assign(el("input"), {value: row[key] ?? "", ...more}); i.addEventListener("input", () => { row[key] = i.value; touch(); }); return i; };

  // ---------- combos and random picks ----------
  const mixHint = el("p", "Combos use a game's rewards. Switch to your game's profile at the top first.", "warn"), safeLine = el("div", "", "row"), safeText = el("b"), mixList = el("div"), mixPanel = el("div", "", "panel"), mixes = editor("mixes", drawMixes);
  const first = (...wanted) => wanted.find(a => a in state.actions) ?? Object.keys(state.actions).find(a => !a.startsWith("mix:") && a !== MESSAGE && a !== SAFE);
  const addMix = (how, name, parts) => { mixes.rows.push({name: mixes.rows.some(m => m.name === name) ? "" : name, how, text: "", parts}); mixes.touch(true); mixList.lastChild.querySelector("input").focus(); };
  const mixAdd = el("div", "", "row");
  mixAdd.append(button("Add random bosses", () => addMix("one", "Random boss", [...new Set([first("spawn:zombieDemolition"), first("spawn:animalDireWolf")])].map(action => ({action, amount: 1})))),
    button("Add a combo", () => addMix("all", "Boss and horde", [{action: first("spawn:zombieDemolition"), amount: 1}, {action: first("spawn:random"), amount: 5}])));
  safeLine.append(safeText, button("End it now", () => send("end_safe").then(refresh, () => {})));
  mixPanel.append(el("h2", "Combos and random bosses"), el("p", "A combo sends several rewards at once. A random one sends one from your list, and nothing comes twice until everything has had its turn. After you save, pick it under What happens for a gift, a like goal or a command."),
    mixHint, safeLine, mixList, mixAdd, mixes.bar, el("p", "These belong to this profile, so they never show up in another game. Safe time is in the reward lists too: for that many seconds, zombies and anything else dangerous wait, and then they arrive.", "hint"));
  gamePage.append(mixPanel);
  function drawMixes() {
    if (!mixes.rows) return;
    const offered = Object.fromEntries(Object.entries(state.actions).filter(([a]) => !a.startsWith("mix:") && a !== MESSAGE));
    mixList.replaceChildren(...mixes.rows.map(row => {
      const box = el("div", "", "event"), top = el("div", "", "fields"), how = el("select"), table = el("table"), body = el("tbody"), wrap = el("div", "", "table"), tools = el("div", "", "row");
      options(how, [["all", "All of these at once"], ["one", "One of these, at random"]], row.how); how.onchange = () => { row.how = how.value; mixes.touch(); };
      top.append(field("Name", input(row, "name", mixes.touch, {maxLength: 40})), field("What it sends", how), field("Message on stream, if you want one", input(row, "text", mixes.touch, {maxLength: 120, placeholder: "{name} sent in {what}!"})));
      body.append(...row.parts.map((part, i) => {
        const tr = el("tr"), {cell, edit} = rowTools(tr, part, i, () => mixes.touch()); whatCells(part, i, cell, edit, mixes.touch, offered);
        const gone = button("Remove", () => { row.parts.splice(i, 1); mixes.touch(true); }); gone.setAttribute("aria-label", `Remove reward ${i + 1}`); gone.disabled = row.parts.length < 2; cell(gone); return tr;
      }));
      table.append(body); wrap.append(table);
      const test = button("Try it", () => mixes.dirty ? toast("Save first.") : press("send", {action: row.id, amount: 1})), remove = el("button", "Remove this one"); confirmPress(remove, "Press again to remove", () => { mixes.rows.splice(mixes.rows.indexOf(row), 1); mixes.touch(true); });
      const more = button("Add a reward", () => { row.parts.push({action: first(), amount: 1}); mixes.touch(true); }); more.disabled = row.parts.length >= 12; tools.append(more, test, remove); box.append(top, wrap, tools); return box;
    }));
    mixes.show();
  }

  // ---------- group calls ----------
  const callList = el("div"), callPanel = el("div", "", "panel"), calls = editor("calls", drawCalls), callAdd = el("div", "", "row");
  callAdd.append(button("Add a group call", () => { calls.rows.push({enabled: true, command: calls.rows.some(c => c.command === "!rescue") ? "" : "!rescue", need: 5, window: 60, rest: 300, where: "", amount: 1,
    ...(mine.game ? {action: first("heal:cure", "clear")} : {action: MESSAGE, text: "The chat came to the rescue!"})}); calls.touch(true); }));
  callPanel.append(el("h2", "Group calls"), el("p", "When enough different viewers type the same command in time, something happens. For example, 5 people type !rescue within a minute and help arrives."), callList, callAdd, calls.bar);
  const callHint = el("p", "", "hint"); callPanel.append(callHint); callPage.append(callPanel);
  function drawCalls() {
    if (!calls.rows) return;
    callList.replaceChildren(...calls.rows.map((row, i) => {
      const box = el("div", "", "event"), on = Object.assign(el("input"), {type: "checkbox", checked: row.enabled}), line = el("label", "", "check"), top = el("div", "", "fields"), table = el("table"), body = el("tbody"), tr = el("tr"), wrap = el("div", "", "table"), num = {type: "number", min: 0};
      on.onchange = () => { row.enabled = on.checked; calls.touch(); }; line.append(on, "On");
      top.append(field("Command", input(row, "command", calls.touch, {maxLength: 30, placeholder: "!rescue"})), field("Viewers needed", input(row, "need", calls.touch, num)), field("Seconds they have", input(row, "window", calls.touch, num)), field("Seconds until the next one", input(row, "rest", calls.touch, num)));
      if (chosen().length > 1) { const where = el("select"); options(where, [["", "Each by itself"], ...chosen().map(p => [p, "Only " + NAMES[p]])], row.where); where.onchange = () => { row.where = where.value; calls.touch(); }; top.append(field("Where", where)); }
      const {cell, edit} = rowTools(tr, row, i, () => calls.touch()); whatCells(row, i, cell, edit, calls.touch);
      const remove = el("button", "Remove"); remove.setAttribute("aria-label", `Remove group call ${i + 1}`); confirmPress(remove, "Press again to remove", () => { calls.rows.splice(i, 1); calls.touch(true); }); cell(remove);
      body.append(tr); table.append(body); wrap.append(table); box.append(line, top, wrap); return box;
    }));
    calls.show();
  }

  // ---------- gift history ----------
  const giftPanel = el("div", "", "panel"), which = el("select"), totals = el("div"), lastList = el("div", "", "feed small-feed"), history = Object.assign(el("input"), {type: "checkbox"}), shout = Object.assign(el("input"), {type: "checkbox"});
  const setOptions = () => send("options", {history: history.checked, shoutout: shout.checked}).then(refresh, () => {}), check = (box, text) => { const l = el("label", "", "check"); box.onchange = setOptions; l.append(box, text); return l; };
  const when = id => { const m = /^(\d+)-(\d+)-(\d+) (\d\d)(\d\d)/.exec(id); return m ? new Date(m[1], m[2] - 1, m[3], m[4], m[5]).toLocaleString([], {dateStyle: "medium", timeStyle: "short"}) : id; };
  let got = "", asking = false;
  async function load() {
    if (asking) return; asking = true;
    const want = [mine.gifts, which.value, chosen().join()].join("|");
    try {
      const h = await send("history", {stream: which.value}), now = which.value, past = h.streams.filter(s => !s.now);
      options(which, [["", "This stream"], ...past.map(s => [s.id, when(s.id)]), ["all", "All streams together"]], now); if (which.selectedIndex < 0) which.value = "";
      totals.replaceChildren(...h.totals.map(t => {
        const box = el("div", "", "event"), two = el("div", "", "fields"), gifts = el("div"), people = el("div"), list = (rows, line) => { const o = el("ol", "", "queue"); o.append(...rows.map(line)); return o; };
        box.append(el("h3", NAMES[t.platform]), el("p", t.count ? `From ${t.people.toLocaleString()} ${t.people === 1 ? "viewer" : "viewers"}${t.coins === null ? "" : `: ${t.count.toLocaleString()} ${t.count === 1 ? "gift" : "gifts"}, ${t.coins.toLocaleString()} coins`}` : "Nothing yet"));
        if (t.count) { gifts.append(el("h3", "What was sent"), list(t.gifts, g => el("li", `${g.count.toLocaleString()} x ${g.gift}${t.coins === null ? "" : ` (${g.coins.toLocaleString()} coins)`}`))); people.append(el("h3", "Who sent the most"), list(t.top, p => el("li", `${p.name}: ${p.text}`))); two.append(gifts, people); box.append(two); }
        return box;
      }));
      lastList.replaceChildren(...h.last.map(r => { const p = el("p"); p.append(el("time", new Date(r.at * 1000).toLocaleString([], {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}))); if (chosen().length > 1) p.append(el("i", NAMES[r.platform], "tag")); p.append(el("b", r.name), `${r.count.toLocaleString()} x ${r.gift}${r.amount ? ` (${r.amount})` : ""}`); return p; }));
      if (!h.last.length) lastList.append(el("p", "Nothing yet")); got = want;
    } catch {} asking = false;
  }
  which.onchange = load;
  // A viewer's name could start like a spreadsheet formula, so those get a ' in front.
  const csv = v => { const t = String(v); return '"' + (/^[=+\-@\t\r]/.test(t) ? "'" : "") + t.replaceAll('"', '""') + '"'; };
  async function saveFile() {
    try {
      const {rows} = await send("rows", {stream: which.value}); if (!rows.length) return toast("There is nothing to save yet.");
      const text = [["Date", "Time", "Platform", "Viewer", "Gift", "Count", "Coins", "Amount"], ...rows.map(r => { const d = new Date(r.at * 1000), two = n => String(n).padStart(2, "0"); return [`${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`, `${two(d.getHours())}:${two(d.getMinutes())}`, NAMES[r.platform], r.name, r.gift, r.count, r.platform === "tiktok" ? r.worth : "", r.amount]; })].map(r => r.map(csv).join(",")).join("\r\n");
      const a = el("a"); a.href = URL.createObjectURL(new Blob(["\ufeff" + text], {type: "text/csv"})); a.download = `Gift history ${which.value || "this stream"}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); toast("Saved in your Downloads folder.");
    } catch {}
  }
  const giftTools = el("div", "", "row"), forget = el("button", "Delete this list"); confirmPress(forget, "Press again. This can't be undone", () => send("forget", {stream: which.value || mine.now}).then(() => { which.value = ""; load(); }, () => {}));
  giftTools.append(button("Save for a spreadsheet", saveFile), forget);
  giftPanel.append(el("h2", "Gift history"), field("Show", which), totals, el("h3", "Latest"), lastList, giftTools, check(history, "Keep a history of gifts"), check(shout, "Say on stream when someone becomes the top supporter, at most every 5 minutes"),
    el("p", "Each platform is counted by itself. The lists stay on this computer until you delete them.", "hint")); giftPage.append(giftPanel);

  const look = el("style", ".event{border-top:1px solid var(--line);padding:12px 0}.event .table{margin:4px 0}.small-feed{height:auto;max-height:260px}.event td:first-child{width:60%}"); document.head.append(look);
  EXTRAS[ID] = {
    unsaved: () => mixes.dirty ? "mixes" : calls.dirty ? "calls" : "",
    draw(now) {
      mine = now; const key = JSON.stringify([state.settings.profile, state.actions, chosen()]);
      mixes.fresh(key + JSON.stringify(now.mixes)); calls.fresh(key + JSON.stringify(now.calls));
      mixHint.hidden = now.game; mixAdd.hidden = !now.game; mixes.bar.hidden = !now.game && !mixes.dirty;
      safeLine.hidden = !now.safe; safeText.textContent = `Safe time: ${now.safe} seconds left`;
      callHint.textContent = (chosen().length > 1 ? "Each platform counts by itself: viewers on TikTok, Twitch and YouTube are never added together. " : "") + (now.game ? "Game rewards only count viewers while rewards are on." : "This profile has no game, so a group call can show a message.");
      history.checked = now.history; shout.checked = now.shoutout; forget.hidden = which.value === "all";
      if (tab === "actions" && openedIn.actions === "history" && got !== [now.gifts, which.value, chosen().join()].join("|")) load();
    }};
})();
