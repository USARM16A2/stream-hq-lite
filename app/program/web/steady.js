// Keeps overlays steady. Many designs, also those made by an AI assistant, build their counters again every time they read
// the numbers. That starts their animations over, so the counters pulse or flash. This runs on every overlay page:
// a piece that is rebuilt over and over keeps its animation where it was, and its picture is drawn at once.
// It keeps to older browser features, because TikTok LIVE Studio may use an older browser than OBS.
(function () {
  "use strict";
  if (!window.MutationObserver || !window.WeakMap) return;
  var rebuilt = new WeakMap(), now = function () { return performance.now(); };
  function sign(node) { return node.nodeType === 1 ? node.tagName + "." + (node.getAttribute("class") || "") : ""; }
  function settle(node, began) {
    if (!node.getAnimations) return;
    node.getAnimations({subtree: true}).forEach(function (a) {
      if (!a.animationName) return; // only keyframes: transitions are changes the design asked for
      var t = a.effect.getComputedTiming();
      if (t.endTime === Infinity) a.currentTime = now() - began; else a.currentTime = Math.min(t.endTime, now() - began);
    });
  }
  new MutationObserver(function (records) {
    var places = new Map();
    records.forEach(function (r) {
      var p = places.get(r.target) || {gone: {}, came: []}; places.set(r.target, p);
      r.removedNodes.forEach(function (n) { if (n.nodeType === 1) p.gone[sign(n)] = true; });
      r.addedNodes.forEach(function (n) { if (n.nodeType === 1) p.came.push(n); });
    });
    places.forEach(function (p, place) {
      var again = p.came.filter(function (n) { return p.gone[sign(n)] && n.parentNode === place; }); if (!again.length) return;
      again.forEach(function (n) { (n.tagName === "IMG" ? [n] : [].slice.call(n.querySelectorAll("img"))).forEach(function (i) { i.decoding = "sync"; }); });
      var old = rebuilt.get(place), t = now();
      // Twice within a few seconds is a page that redraws itself. One new alert in place of the last one is not.
      if (old && t - old.last < 2500) { old.last = t; again.forEach(function (n) { try { settle(n, old.began); } catch (e) {} }); }
      else rebuilt.set(place, {last: t, began: t});
    });
  }).observe(document.documentElement, {childList: true, subtree: true});
})();
