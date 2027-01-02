/* Two things the browser does not give you in the home screen version, on every page:
   1. Share. A button with data-share="#agenda/2026-12-31/some-event-at-some-venue" (or "film.html#...") opens the phone's own
      share menu, which has Copy in it. With a mouse the same button copies the link.
   2. Pull down to refresh, only on an iPhone or iPad opened from the home screen: Safari and Android already do it themselves.
      The page does not load again for it: with new listings the front page draws them in place (window.renew in template.html).
      Only when the page itself is new, or it is another day, softLoad() loads it again, without the flash of an empty page. */
(function () {
  var css = document.createElement('style');
  css.textContent = '.shr .s2{display:none}@media(hover:hover) and (pointer:fine){.shr .s1{display:none}.shr .s2{display:inline}}' +
    '#ptr{position:absolute;left:0;right:0;top:-130px;height:130px;z-index:600;background:#111;color:#fff;overflow:hidden;pointer-events:none;will-change:translate}' +
    '#ptr div{position:absolute;left:0;right:0;bottom:0;height:60px;display:flex;gap:9px;justify-content:center;align-items:center}' +
    '#ptr svg{width:18px;height:18px;opacity:0;transition:scale .18s}#ptr.rdy svg{scale:1.2}#ptr.go svg{animation:ptr 1.15s cubic-bezier(.5,0,.2,1) infinite}#ptr.go svg:nth-child(2){animation-delay:.13s}#ptr.go svg:nth-child(3){animation-delay:.26s}' +
    '#ptr p{position:absolute;inset:auto 0 0;height:60px;line-height:60px;margin:0;text-align:center;font:700 14px/60px var(--body,sans-serif);opacity:0;transition:opacity .2s}#ptr.off p{opacity:1}#ptr.off svg{opacity:0!important;animation:none}' +
    '@keyframes ptr{0%{rotate:0deg}45%,100%{rotate:90deg}}@media(prefers-reduced-motion:reduce){#ptr.go svg{animation-name:ptrc}@keyframes ptrc{50%{opacity:.3}}}' +
    'html:is(.soft,.softend) :is(main>:not(nav),.wrap>:not(header,nav,main)){transition:opacity .22s}html.soft :is(main>:not(nav),.wrap>:not(header,nav,main)){opacity:0}html.held body::before{content:"";display:block;height:60px;background:#111}';
  document.head.appendChild(css);

  /* ---------- Share ---------- */
  var ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="square" aria-hidden="true"><path d="M12 15V3M7.5 7L12 2.8 16.5 7M7 11H4.5v10h15V11H17"/></svg>';
  var esc = function (s) { return String(s || '').replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  /* The address to share has a page of its own, with the name in it for the preview in a chat (shares.py makes them; the same rules as slug() there).
     kind: e/2027-01-03 for an event, x for an exhibition, f for a film, v for a venue. A name without plain letters keeps the # address. */
  window.shareSlug = function (t, n) {
    var s = String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/&/g, ' and ').replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '');
    return s.length <= n ? s : s.slice(0, n + 1).replace(/-[^-]*$/, '').slice(0, n);
  };
  window.sharePath = function (kind, name, hash) { return /^[a-z0-9-]{1,110}$/.test(name) ? kind + '/' + name : hash; };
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

  /* ---------- Load the page again without a flash ----------
     The listings fade out, the header stays, and the new page keeps them out of sight until they are drawn. */
  var root = document.documentElement, calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
  var today = function () { return new Date().toLocaleDateString('sv', { timeZone: 'Europe/Amsterdam' }); }, DAY = today();
  window.softLoad = function (held) {
    try { sessionStorage.setItem('soft', Date.now() + (held ? 'h' : '')); } catch (e) {}
    root.classList.add('soft'); setTimeout(function () { location.reload(); }, 230);
  };
  var soft = ''; try { soft = sessionStorage.getItem('soft') || ''; sessionStorage.removeItem('soft'); } catch (e) {}
  if (soft && Date.now() - parseInt(soft, 10) < 2e4) {
    var kept = /h$/.test(soft), t0 = Date.now(); root.classList.add('soft'); if (kept) root.classList.add('held');
    document.addEventListener('DOMContentLoaded', function () {
      if (kept) { band(); pull(OPEN); p.className = 'go'; }
      var look = setInterval(function () {
        var f = document.querySelector('.foot'), wait = [].some.call(document.querySelectorAll('.boot'), function (x) { return x.offsetParent; });
        if (Date.now() - t0 < 8e3 && (wait || !f || f.getBoundingClientRect().top < innerHeight * .7)) return;
        clearInterval(look); if (kept) { hold(); at(60); root.classList.remove('held'); f && f.offsetTop; shut(); }
        root.classList.add('softend'); root.classList.remove('soft'); setTimeout(function () { root.classList.remove('softend'); }, 400);
      }, 60);
    });
  }

  /* ---------- Pull down to refresh ---------- */
  var OPEN = 60, y0 = null, x0 = 0, on = false, off = 0, p = null, moved = [], X = '<svg viewBox="0 0 40 40" aria-hidden="true"><path d="M5 5L35 35M35 5L5 35" stroke="currentColor" stroke-width="8" fill="none"/></svg>';
  function band() {   // the header's black, a bit longer, with the three crosses of the city in it
    if (p) return; p = document.createElement('div'); p.id = 'ptr'; p.innerHTML = '<div>' + X + X + X + '</div><p role="status"></p>'; document.body.appendChild(p);
  }
  function hold() {   // everything that moves along: not the bar at the bottom, which would lose its place inside something that moves
    var bars = [].filter.call(document.querySelectorAll('.wrap .viewsw'), function (b) { return getComputedStyle(b).position === 'fixed'; });
    moved = []; (function walk(el) {
      if (bars.indexOf(el) >= 0 || /^(SCRIPT|STYLE)$/.test(el.tagName)) return;
      if (bars.some(function (b) { return el.contains(b); }) || getComputedStyle(el).display === 'contents') [].forEach.call(el.children, walk); else moved.push(el);
    })(document.querySelector('.wrap'));
  }
  function at(y, ease) {
    off = y; [p].concat(moved).forEach(function (el) { el.style.transition = ease && !calm ? 'translate .38s cubic-bezier(.2,.85,.25,1)' : 'none'; el.style.translate = y ? '0 ' + y + 'px' : '0 0'; });
  }
  function pull(y) {   // the crosses turn into place one after the other; all three there: let go
    at(y); p.classList.toggle('rdy', y >= OPEN);
    [].forEach.call(p.querySelectorAll('svg'), function (s, i) { var k = Math.max(0, Math.min(1, (y - 14 - i * 11) / 22)); s.style.opacity = k; s.style.rotate = (k - 1) * 90 + 'deg'; });
  }
  function shut() {
    var was = moved; at(0, true); p.classList.remove('rdy'); y0 = null; on = false;
    clearTimeout(p.shT); p.shT = setTimeout(function () { was.concat(p).forEach(function (el) { el.style.transition = el.style.translate = ''; }); p.className = ''; p.busy = false; }, 420);
  }
  /* What to do: nothing new, new listings (drawn in place), or a new page. The time of the page's last change says which. */
  var SEEN = Date.parse(document.lastModified) || 0;
  function fresh() {
    var url = location.href.split('#')[0];
    if (today() !== DAY) return Promise.resolve(false);
    return fetch(url, { method: 'HEAD', cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw 0;
      var now = Date.parse(r.headers.get('last-modified')) || 0;
      if (now && Math.abs(now - SEEN) < 2e3) return window.renew ? window.renew('') : true;
      if (!window.renew) return false;
      return fetch(url, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw 0; return r.text(); }).then(window.renew).then(function (ok) { if (ok) SEEN = now; return ok; });
    });
  }
  function go() {
    var wait = new Promise(function (ok) { setTimeout(ok, 1150); });   // one full turn of the crosses, also when it is quicker
    p.busy = true; p.className = 'go'; at(OPEN, true);
    Promise.all([fresh(), wait]).then(function (r) { if (r[0]) shut(); else window.softLoad(off > 0); }, function () {
      p.lastChild.textContent = 'No connection'; p.className = 'off'; setTimeout(shut, 1500);
    });
  }
  if (navigator.standalone !== true) return;
  var busy = function (t) {   // not on a map, in an open sheet, in the welcome, or in a list that scrolls by itself
    if (document.querySelector('#wall,#dock,html.fsopen') || t.closest('.mapwrap,.leaflet-container,input,textarea,select,iframe,video')) return true;
    for (; t && t !== document.body; t = t.parentElement) if (t.scrollTop > 0) return true;
    return false;
  };
  document.addEventListener('touchstart', function (ev) {
    if (p && p.busy) return;
    if (on) shut();
    y0 = null; var t = ev.target;
    if (ev.touches.length !== 1 || scrollY > 0 || !t.closest || busy(t)) return;
    y0 = ev.touches[0].clientY; x0 = ev.touches[0].clientX;
  }, { passive: true });
  document.addEventListener('touchmove', function (ev) {
    if (y0 === null) return;
    var dy = ev.touches[0].clientY - y0, dx = Math.abs(ev.touches[0].clientX - x0);
    if (!on) {
      if (ev.touches.length !== 1 || dy <= 0 || dx > dy) { if (dy || dx) y0 = null; return; }   // scrolling down, or a swipe to another day
      on = true; band(); clearTimeout(p.shT); p.className = ''; hold(); y0 += Math.min(dy, 12); dy = ev.touches[0].clientY - y0;   // starts from where the finger is, without a jump
    }
    if (ev.cancelable) ev.preventDefault();   // the page moves with our own crosses, not with the bounce of the phone
    dy = Math.max(0, dy); var y = dy * .6; if (y > OPEN) y = OPEN + 50 * (1 - Math.exp((OPEN - y) / 90));
    pull(y);
  }, { passive: false });
  document.addEventListener('touchend', function () { if (!on) { y0 = null; return; } y0 = null; on = false; off >= OPEN ? go() : shut(); });
  document.addEventListener('touchcancel', function () { if (on) shut(); y0 = null; });
  addEventListener('scroll', function () { if (p && p.busy && off && scrollY > 8 && !root.classList.contains('soft')) shut(); }, { passive: true });   // reading on while it looks: the space closes
})();
