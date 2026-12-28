// The Gift effects strip: each gift with its picture and what it does. The app adds this to every overlay page, so it also
// works with designs made by an AI assistant, and to /gifts, where the strip fills a source of its own.
// It keeps to older browser features, because TikTok LIVE Studio may use an older browser than OBS.
(function () {
  "use strict";
  var alone = location.pathname === "/gifts", ask = new URLSearchParams(location.search), draft = ask.get("draft") === "1", tall = ask.get("layout") === "portrait";
  var host = document.createElement("div"), root = host.attachShadow({mode: "open"}), rows = [], shownKey = "", turn = 0, wait = 0, misses = 0, state = null;
  host.style.cssText = alone ? "position:fixed;top:0;right:0;bottom:0;left:0" : "position:fixed;left:50%;transform:translate(-50%,-50%);height:112px;z-index:5;width:" + (tall ? "960px" : "1080px");
  root.innerHTML = "<style>*{box-sizing:border-box}[hidden]{display:none!important}" +
    "#strip{height:100%;display:flex;overflow:hidden;border:2px solid var(--second);border-radius:14px;background:var(--face);color:var(--text);font:700 26px/1.15 'Segoe UI',system-ui,sans-serif}" +
    "#head{flex:none;display:flex;align-items:center;padding:0 20px 0 12px;background:var(--head);border-right:4px solid var(--accent);max-width:36%}" +
    "#head img{width:auto;height:72px;max-width:150px;margin-right:12px;object-fit:contain}#head b{font-size:25px;line-height:1.1;color:var(--label);overflow-wrap:anywhere}" +
    "#view{flex:1;min-width:0;overflow:hidden;display:flex;align-items:center}" +
    ".card{display:flex;align-items:center;padding:0 26px;white-space:nowrap}.one .card{width:100%;white-space:normal;animation:in .4s}" +
    ".card img{width:80px;height:80px;object-fit:contain;margin-right:16px;flex:none}.card i{font:normal 56px/1 'Segoe UI Emoji','Apple Color Emoji','Noto Color Emoji',sans-serif;margin-right:16px;flex:none}" +
    ".card small{display:block;font-size:21px;font-weight:700;color:var(--label)}.card span{display:block;font-size:30px;max-height:70px;overflow:hidden}" +
    "#track{display:flex;flex:none;animation:run linear infinite}@keyframes run{to{transform:translateX(-50%)}}@keyframes in{from{opacity:0;transform:translateY(14px)}}" +
    "@media(prefers-reduced-motion:reduce){.one .card{animation:none}}</style>" +
    "<div id='strip' hidden><div id='head'><img src='logo.png' alt='' hidden><b></b></div><div id='view'></div></div>";
  document.body.appendChild(host);
  var strip = root.getElementById("strip"), view = root.getElementById("view"), title = root.querySelector("#head b");
  function card(row) {
    var box = document.createElement("div"), words = document.createElement("div"), when = document.createElement("small"), what = document.createElement("span"), symbol = document.createElement("i");
    box.className = "card"; symbol.textContent = row.symbol; when.textContent = row.when; what.textContent = row.what;
    if (row.icon) {
      var picture = new Image(); picture.alt = "";
      picture.onerror = function () { box.replaceChild(symbol, picture); };
      picture.src = "gift-icon?id=" + encodeURIComponent(row.icon); box.appendChild(picture);
    } else box.appendChild(symbol);
    words.appendChild(when); words.appendChild(what); box.appendChild(words); return box;
  }
  function paint() {
    view.textContent = ""; view.className = "";
    if (state.gift_strip.style === "scroll" && rows.length > 1) {
      var track = document.createElement("div"); track.id = "track"; view.appendChild(track);
      // Enough copies to fill the strip, twice over, so the loop has no gap.
      rows.forEach(function (r) { track.appendChild(card(r)); });
      var times = Math.max(1, Math.ceil(view.clientWidth / Math.max(1, track.offsetWidth)));
      for (var i = 1; i < times * 2; i++) rows.forEach(function (r) { track.appendChild(card(r)); });
      track.style.animationDuration = Math.max(6, track.offsetWidth / 2 / 70) + "s";
    } else if (rows.length) { view.className = "one"; view.appendChild(card(rows[turn % rows.length])); }
  }
  function tick() {
    fetch("/overlay/state").then(function (r) { return r.json(); }).then(function (s) {
      misses = 0; state = s;
      // Game rewards are listed only while they work. The preview in the app always shows them.
      rows = s.gift_menu.filter(function (r) { return r.on || draft; });
      var on = rows.length > 0 && (alone || s.show.gift_strip); strip.hidden = !on;
      if (!alone) host.style.top = (tall ? s.gift_strip.tall : s.gift_strip.wide) + "%";
      strip.style.setProperty("--accent", s.accent); title.textContent = s.gift_strip.title;
      ["second", "label", "text"].forEach(function (k) { strip.style.setProperty("--" + k, s.colors[k]); });
      strip.style.setProperty("--face", s.colors.face + "f0"); strip.style.setProperty("--head", s.colors.light ? "#00000012" : "#000a");
      root.querySelector("#head img").hidden = !s.has_logo;
      var key = on ? JSON.stringify([rows, s.gift_strip.style]) : "";
      if (key !== shownKey) { shownKey = key; wait = 0; if (on) paint(); }
      else if (on && s.gift_strip.style !== "scroll" && ++wait >= s.gift_strip.seconds) { wait = 0; turn++; if (rows.length > 1) paint(); }
    }).catch(function () { if (++misses > 3) { strip.hidden = true; shownKey = ""; } });
    setTimeout(tick, 1000);
  }
  tick();
})();
