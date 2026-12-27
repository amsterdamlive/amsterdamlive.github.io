/* Two things the browser does not give you in the home screen version, on every page:
   1. Share. A button with data-share="#agenda/2026-12-31/some-event-at-some-venue" (or "film.html#...") opens the phone's own
      share menu, which has Copy in it. With a mouse the same button copies the link.
   2. Pull down to refresh, only on an iPhone or iPad opened from the home screen: Safari and Android already do it themselves. */
(function () {
  var css = document.createElement('style');
  css.textContent = '.shr .s2{display:none}@media(hover:hover) and (pointer:fine){.shr .s1{display:none}.shr .s2{display:inline}}' +
    '#ptr{position:fixed;left:50%;top:0;z-index:600;width:40px;height:40px;margin-left:-20px;display:grid;place-items:center;background:#fff;color:#C2182B;border:1.5px solid #151213;border-radius:50%;opacity:0;pointer-events:none;transform:translateY(-44px)}' +
    '#ptr svg{width:20px;height:20px}#ptr.set{transition:transform .2s,opacity .2s}#ptr.rdy{background:#C2182B;color:#fff}#ptr.go svg{animation:ptr .7s linear infinite}@keyframes ptr{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){#ptr.go svg{animation-duration:2s}}';
  document.head.appendChild(css);

  /* ---------- Share ---------- */
  var ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="square" aria-hidden="true"><path d="M12 15V3M7.5 7L12 2.8 16.5 7M7 11H4.5v10h15V11H17"/></svg>';
  var esc = function (s) { return String(s || '').replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  window.shareH = function (to, title) {
    return '<button type="button" class="shr" data-share="' + esc(to) + '" data-title="' + esc(title) + '">' + ICON + '<span class="s1">Share</span><span class="s2">Copy link</span></button>';
  };
  function copy(url) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(url).catch(function () { return old(url); });
    return old(url);
  }
  function old(url) {
    return new Promise(function (ok, no) {
      var t = document.createElement('textarea'); t.value = url; t.setAttribute('readonly', ''); t.style.cssText = 'position:fixed;opacity:0';
      document.body.appendChild(t); t.select(); var did = false; try { did = document.execCommand('copy'); } catch (e) {} t.remove(); did ? ok() : no();
    });
  }
  function say(b, text) {   // the words of the button change for a moment, and a screen reader hears them
    var w = b.querySelectorAll('span'), l = document.getElementById('shsay');
    if (!l) { l = document.createElement('div'); l.id = 'shsay'; l.setAttribute('role', 'status'); l.style.cssText = 'position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)'; document.body.appendChild(l); }
    clearTimeout(b.shT); w[0].textContent = w[1].textContent = text; l.textContent = text;
    b.shT = setTimeout(function () { w[0].textContent = 'Share'; w[1].textContent = 'Copy link'; l.textContent = ''; }, 2200);
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-share]'); if (!b) return;
    ev.preventDefault();
    var url = new URL(b.dataset.share, location.origin + location.pathname.replace(/index\.html$/, '')).href, phone = !matchMedia('(hover:hover) and (pointer:fine)').matches;
    var byCopy = function () { copy(url).then(function () { say(b, 'Link copied'); }, function () { prompt('', url); }); };
    try { window.goatcounter && window.goatcounter.count && window.goatcounter.count({ path: 'share', title: 'share', event: true }); } catch (e) {}
    if (phone && navigator.share) navigator.share({ title: b.dataset.title, url: url }).catch(function (e) { if (e.name !== 'AbortError') byCopy(); });
    else byCopy();
  });

  /* ---------- Pull down to refresh ---------- */
  if (navigator.standalone !== true) return;
  var FAR = 90, y0 = null, x0 = 0, on = false, ready = false, p = null;
  var busy = function (t) {   // not on a map, in an open sheet, in the welcome, or in a list that scrolls by itself
    if (document.querySelector('#wall,#dock,html.fsopen') || t.closest('.mapwrap,.leaflet-container,input,textarea,select,iframe,video')) return true;
    for (; t && t !== document.body; t = t.parentElement) if (t.scrollTop > 0) return true;
    return false;
  };
  var back = function () { if (p) { p.className = 'set'; p.style.transform = ''; p.style.opacity = ''; } y0 = null; on = ready = false; };
  document.addEventListener('touchstart', function (ev) {
    if (p && p.classList.contains('go')) return;
    y0 = null; on = ready = false; var t = ev.target;
    if (ev.touches.length !== 1 || scrollY > 0 || !t.closest || busy(t)) return;
    y0 = ev.touches[0].clientY; x0 = ev.touches[0].clientX;
  }, { passive: true });
  document.addEventListener('touchmove', function (ev) {
    if (y0 === null) return;
    var dy = ev.touches[0].clientY - y0, dx = Math.abs(ev.touches[0].clientX - x0);
    if (ev.touches.length !== 1 || !on && (dy < -6 || dx > 12 && dx > dy)) { back(); return; }   // scrolling down, or a swipe to another day
    if (!on) { if (dy < 14) return; on = true; }
    if (!p) {
      p = document.createElement('div'); p.id = 'ptr'; p.setAttribute('aria-hidden', 'true');
      p.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="square"><path d="M19.5 12a7.5 7.5 0 1 1-2.6-5.7"/><path d="M17.6 2.4v4.4h-4.4"/></svg>'; document.body.appendChild(p);
    }
    var k = Math.max(0, Math.min(1, dy / FAR)); ready = dy >= FAR;
    p.className = ready ? 'rdy' : ''; p.style.opacity = k;
    p.style.transform = 'translateY(calc(env(safe-area-inset-top,0px) + ' + Math.round(-44 + 62 * k) + 'px)) rotate(' + Math.round(270 * k) + 'deg)';
  }, { passive: true });
  document.addEventListener('touchend', function () {
    if (!on) { y0 = null; return; }
    if (!ready) { back(); return; }
    y0 = null; on = ready = false; p.className = 'rdy go'; setTimeout(function () { location.reload(); }, 250);
  });
  document.addEventListener('touchcancel', back);
})();
