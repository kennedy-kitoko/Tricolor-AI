/*! traffic-widgets.js — widgets de visualisation Traffic AI (aucune dépendance, SVG + DOM)
 *  Cartes : rose (volume total), pointe, barres empilées + tendance, courbes/aires, anneau.
 *  Sources : image entière, lignes IN/OUT, zones, mouvements (L1>L2).
 *  Usage : inclure ce fichier avec une balise script classique, puis TrafficWidgets.dashboard(el, dataset, cfg)
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.TrafficWidgets = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var COLORS = { car: '#62e866', truck: '#f6b184', bus: '#6f6ff2', motorcycle: '#37b4f0', bicycle: '#ef7070', person: '#f4f46a', van: '#22c9a4', heavy_truck: '#8b5a2b' };
  var ORDER = ['car', 'truck', 'bus', 'motorcycle', 'bicycle', 'person', 'heavy_truck'];
  var NAMES = {
    pt: {in:'IN',out:'OUT',car:'CARRO',truck:'CAMIÃO',bus:'AUTOCARRO',motorcycle:'MOTO',bicycle:'BICICLETA',person:'PEÃO',heavy_truck:'PESADO'},
    en: { car: 'CAR', truck: 'TRUCK', bus: 'BUS', motorcycle: 'MOTORCYCLE', bicycle: 'BICYCLE', person: 'PERSON', van: 'VAN', heavy_truck: 'HEAVY TRUCK' },
    fr: { car: 'VOITURE', truck: 'CAMION', bus: 'BUS', motorcycle: 'MOTO', bicycle: 'VÉLO', person: 'PIÉTON', van: 'UTILITAIRE', heavy_truck: 'POIDS LOURD' }
  };
  var TXT = {
    pt: {total:'VOLUME TOTAL',peak:'PERÍODO DE PICO',dist:'GRÁFICO DE DISTRIBUIÇÃO DE OBJETOS',distS:'DISTRIBUIÇÃO DE OBJETOS',vol:'VOLUME',totalL:'Volume total',peakL:'Volume de pico',count:'Contagem',time:'Tempo do vídeo',clock:'Hora',unit:'Unidade de tempo',sec:'segundo',secs:'segundos',trend:'tendência',image:'IMAGEM INTEIRA',zone:'ZONA',all:'IN & OUT'},
    en: { total: 'TOTAL VOLUME', peak: 'PEAK PERIOD', dist: 'OBJECT DISTRIBUTION GRAPH', distS: 'OBJECT DISTRIBUTION', vol: 'VOLUME', totalL: 'Total Volume', peakL: 'Peak Volume', count: 'Count', time: 'Video Time', clock: 'Time', unit: 'Time unit', sec: 'second', secs: 'seconds', trend: 'trend', image: 'ENTIRE IMAGE', zone: 'ZONE', all: 'IN & OUT' },
    fr: { total: 'VOLUME TOTAL', peak: 'PÉRIODE DE POINTE', dist: 'GRAPHIQUE DE RÉPARTITION DES OBJETS', distS: 'RÉPARTITION DES OBJETS', vol: 'VOLUME', totalL: 'Volume total', peakL: 'Volume de pointe', count: 'Nombre', time: 'Temps vidéo', clock: 'Heure', unit: 'Unité de temps', sec: 'seconde', secs: 'secondes', trend: 'tendance', image: 'IMAGE ENTIÈRE', zone: 'ZONE', all: 'IN & OUT' }
  };

  // ---------- utilitaires DOM ----------
  function svgEl(t, a, p, txt) { var e = document.createElementNS(NS, t); for (var k in a) e.setAttribute(k, a[k]); if (txt != null) e.textContent = txt; if (p) p.appendChild(e); return e; }
  function dom(t, c, p, txt) { var e = document.createElement(t); if (c) e.className = c; if (txt != null) e.textContent = txt; if (p) p.appendChild(e); return e; }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function niceStep(x) { var p = Math.pow(10, Math.floor(Math.log10(x || 1))), m = x / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p; }
  var STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400];
  function autoStep(span, target) { for (var i = 0; i < STEPS.length; i++) if (span / STEPS[i] <= (target || 26)) return STEPS[i]; return 86400; }
  function stepLabel(s, X) { return s === 1 ? '1 ' + X.sec : s < 60 ? s + ' ' + X.secs : s < 3600 ? (s / 60) + ' min' : (s / 3600) + ' h'; }

  function tf(o) { // formats de temps : « video » (hh:mm:ss depuis le début) ou « clock » (date + heure réelle)
    var clock = o.timeMode === 'clock', f = {};
    f.date = function (t) { if (!clock) return ''; var d = new Date(o.start + t * 1000); return pad(d.getMonth() + 1) + '/' + pad(d.getDate()) + '/' + d.getFullYear(); };
    f.time = function (t) {
      if (clock) { var d = new Date(o.start + t * 1000); return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds()); }
      t = Math.max(0, Math.round(t)); return pad(Math.floor(t / 3600)) + ':' + pad(Math.floor(t / 60) % 60) + ':' + pad(t % 60);
    };
    f.full = function (t) { return (clock ? f.date(t) + ' - ' : '') + f.time(t); };
    return f;
  }

  // ---------- données : sélection, binning, pointe ----------
  function match(p, from, to) { var s = String(p).split('>'); return (s[0] === '*' || s[0] === from) && (s[1] === '*' || s[1] === to); }
  var D = {
    /* dataset : { crossings:[{t,line,dir,cls,id}], movements:[{t,from,to,cls,id,dur}], zoneEvents:[{t,zone,cls,id,type}], detections:[{t,cls,id}] }
       scope   : {kind:'image'|'line'|'zone'|'movement', ids:[...], dir:'IN'|'OUT'|'ALL', event:'enter'|'exit'}
       filters : {classes:[...], t0, t1}                                                                    */
    select: function (ds, scope, f) {
      scope = scope || { kind: 'image' }; f = f || {};
      var k = scope.kind, ids = scope.ids && scope.ids.length ? scope.ids : null, r;
      if (k === 'line') r = (ds.crossings || []).filter(function (e) { return (!ids || ids.indexOf(e.line) >= 0) && (!scope.dir || scope.dir === 'ALL' || e.dir === scope.dir); });
      else if (k === 'zone') r = (ds.zoneEvents || []).filter(function (e) { return (!ids || ids.indexOf(e.zone) >= 0) && (e.type || 'enter') === (scope.event || 'enter'); });
      else if (k === 'movement') r = (ds.movements || []).filter(function (e) { return !ids || ids.some(function (p) { return match(p, e.from, e.to); }); });
      else r = ds.detections || [];
      return r.filter(function (e) { return (!f.classes || !f.classes.length || f.classes.indexOf(e.cls) >= 0) && (f.t0 == null || e.t >= f.t0) && (f.t1 == null || e.t < f.t1); });
    },
    totals: function (recs) { var o = {}; recs.forEach(function (r) { o[r.cls] = (o[r.cls] || 0) + 1; }); return o; },
    bin: function (recs, t0, t1, step, classes) {
      var n = Math.max(1, Math.ceil((t1 - t0) / step)), ser = {}, tot = []; classes.forEach(function (c) { ser[c] = []; for (var i = 0; i < n; i++) ser[c].push(0); });
      for (var i = 0; i < n; i++) tot.push(0);
      recs.forEach(function (r) { var i = Math.floor((r.t - t0) / step); if (i < 0 || i >= n || !ser[r.cls]) return; ser[r.cls][i]++; tot[i]++; });
      return { n: n, ser: ser, tot: tot };
    },
    peak: function (recs, t0, t1, win) {
      var span = Math.max(1, t1 - t0); win = Math.min(win || span, span);
      var step = Math.max(1, win / 6), B = D.bin(recs, t0, t1, step, Object.keys(D.totals(recs))), k = Math.max(1, Math.round(win / step)), best = -1, bi = 0, s = 0, i;
      for (i = 0; i < B.n; i++) { s += B.tot[i]; if (i >= k) s -= B.tot[i - k]; if (i >= k - 1 && s > best) { best = s; bi = i - k + 1; } }
      if (best < 0) { best = B.tot.reduce(function (a, b) { return a + b; }, 0); bi = 0; }
      var start = t0 + bi * step, end = Math.min(t1, start + win), sub = recs.filter(function (r) { return r.t >= start && r.t < end; });
      return { start: start, end: end, total: sub.length, totals: D.totals(sub) };
    },
    title: function (scope, lang) {
      var X = TXT[lang || 'en'], k = scope && scope.kind, ids = (scope && scope.ids) || [];
      if (k === 'line') return (ids.length ? ids.join(' + ') : ({fr:'LIGNES',pt:'LINHAS'}[lang] || 'LINES')) + ' · ' + (scope.dir && scope.dir !== 'ALL' ? scope.dir : X.all);
      if (k === 'zone') return X.zone + ' ' + (ids.length ? ids.join(' + ') : '*');
      if (k === 'movement') return ids.slice(0, 3).map(function (p) { return String(p).replace('>', ' -> '); }).join(', ') + (ids.length > 3 ? ', ...' : '');
      return X.image;
    }
  };

  // ---------- carte de base ----------
  function norm(o) { o = o || {}; var lang = o.lang || 'en'; var r = {}; for (var k in o) r[k] = o[k]; r.lang = lang; r.timeMode = o.timeMode || 'video'; r.start = o.start || 0; r.N = NAMES[lang] || NAMES.en; r.X = TXT[lang] || TXT.en; return r; }
  function classesOf(o, recs) {
    var totals = D.totals(recs);
    return (o.classes || ORDER).filter(function (c) { return (totals[c] || 0) > 0; });
  }
  var BRAND = '<svg viewBox="0 0 16 16" width="16" height="16"><g fill="#56626a"><rect x="1" y="1" width="6" height="6" rx="1"/><rect x="9" y="1" width="6" height="6" rx="1"/><rect x="1" y="9" width="6" height="6" rx="1"/><rect x="9" y="9" width="6" height="6" rx="1"/></g></svg>';
  function card(host, o, sub) {
    host.innerHTML = ''; var c = dom('div', 'tw-card', host), hd = dom('div', 'tw-head', c), tt = dom('div', 'tw-title', hd, o.title || '');
    dom('div', 'tw-menu', hd, '⋮'); dom('div', 'tw-sub', c, sub != null ? sub : '');
    var body = dom('div', 'tw-body', c), foot = dom('div', 'tw-foot', c); dom('span', '', foot, o.footer || ''); var b = dom('span', 'tw-brand', foot); b.innerHTML = o.brand === false ? '' : BRAND;
    return { c: c, body: body, tt: tt };
  }
  function rangeLabel(o) { var f = tf(o); return f.full(o.t0) + ' - ' + f.full(o.t1); }
  function legend(svg, items, y, W) {
    var w = items.map(function (it) { return it.label.length * 7.4 + 28; }), tot = w.reduce(function (a, b) { return a + b; }, 0), x = (W - tot) / 2;
    items.forEach(function (it, i) {
      if (it.trend) { svgEl('line', { x1: x, x2: x + 14, y1: y, y2: y, stroke: '#cfd6da', 'stroke-width': 1.5 }, svg); svgEl('circle', { cx: x + 7, cy: y, r: 3.2, fill: '#2c353b', stroke: '#cfd6da' }, svg); }
      else svgEl('rect', { x: x, y: y - 4.5, width: 14, height: 9, rx: 1.5, fill: it.color }, svg);
      svgEl('text', { x: x + 19, y: y + 3.6, class: 'tw-leg' }, svg, it.label); x += w[i];
    });
  }
  function sliceArc(cx, cy, r0, r1, a0, a1) {
    var p = function (r, a) { return [cx + r * Math.sin(a), cy - r * Math.cos(a)]; }, big = a1 - a0 > Math.PI ? 1 : 0;
    var A = p(r1, a0), B = p(r1, a1), C = p(r0, a1), E = p(r0, a0);
    return 'M' + A[0] + ' ' + A[1] + 'A' + r1 + ' ' + r1 + ' 0 ' + big + ' 1 ' + B[0] + ' ' + B[1] + 'L' + C[0] + ' ' + C[1] + 'A' + r0 + ' ' + r0 + ' 0 ' + big + ' 0 ' + E[0] + ' ' + E[1] + 'Z';
  }
  function smooth(pts) {
    if (!pts.length) return ''; var d = 'M' + pts[0][0] + ' ' + pts[0][1];
    for (var i = 1; i < pts.length - 1; i++) { var mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2; d += 'L' + (pts[i - 1][0] + pts[i][0]) / 2 + ' ' + (pts[i - 1][1] + pts[i][1]) / 2 + 'Q' + pts[i][0] + ' ' + pts[i][1] + ' ' + mx + ' ' + my; }
    return d + 'L' + pts[pts.length - 1][0] + ' ' + pts[pts.length - 1][1];
  }

  // ---------- rose / anneau (labels avec lignes de repère) ----------
  function drawRose(svg, cx, cy, R, rIn, tot, o, donut) {
    var cls = (o.classes || ORDER).filter(function (c) { return (tot[c] || 0) > 0; }), vals = cls.map(function (c) { return tot[c]; }), sum = vals.reduce(function (a, b) { return a + b; }, 0), max = Math.max.apply(null, vals.concat([1]));
    var angs = vals.map(function (v) { return v > 0 ? Math.max(v / sum * 2 * Math.PI, 0.075) : 0; }), as = angs.reduce(function (a, b) { return a + b; }, 0);
    angs = angs.map(function (a) { return as ? a / as * 2 * Math.PI : 0; });
    if (donut) svgEl('circle', { cx: cx, cy: cy, r: rIn + 5, fill: 'none', stroke: '#4a555d', 'stroke-width': 10 }, svg);
    var a0 = 0, labs = [];
    cls.forEach(function (c, i) {
      var v = vals[i], a1 = a0 + angs[i], am = (a0 + a1) / 2, r1 = rIn;
      if (v > 0) {
        r1 = donut ? rIn + 10 + 15 * Math.sqrt(v / max) : rIn + (R - rIn) * (0.32 + 0.68 * Math.sqrt(v / max));
        svgEl('path', { d: sliceArc(cx, cy, donut ? rIn : rIn, r1, a0, Math.min(a1, a0 + 6.28)), fill: COLORS[c], 'fill-opacity': .92, stroke: 'rgba(0,0,0,.25)', 'stroke-width': .6 }, svg);
      }
      if (v > 0 || !o.hideZero) labs.push({ c: c, v: v, a: v > 0 ? am : a0, r1: r1 });
      a0 = a1;
    });
    if (!donut) svgEl('circle', { cx: cx, cy: cy, r: rIn, fill: '#2c353b', stroke: '#aeb7bd', 'stroke-width': 1.3 }, svg);
    var side = { L: [], R: [] };
    labs.forEach(function (l) {
      var rr = Math.max(l.r1, rIn + 4), Pe = [cx + rr * Math.sin(l.a), cy - rr * Math.cos(l.a)], El = [cx + (R + 12) * Math.sin(l.a), cy - (R + 12) * Math.cos(l.a)];
      l.pe = Pe; l.el = El; l.y = El[1]; (El[0] >= cx ? side.R : side.L).push(l);
    });
    ['L', 'R'].forEach(function (s) {
      var arr = side[s].sort(function (p, q) { return p.y - q.y; });
      for (var i = 1; i < arr.length; i++) if (arr[i].y - arr[i - 1].y < 13) arr[i].y = arr[i - 1].y + 13;
      arr.forEach(function (l) {
        var dir = s === 'R' ? 1 : -1, ex = l.el[0] + dir * 12;
        svgEl('polyline', { points: l.pe.join(',') + ' ' + l.el.join(',') + ' ' + ex + ',' + l.y, fill: 'none', stroke: COLORS[l.c], 'stroke-width': 1, 'stroke-opacity': .85 }, svg);
        svgEl('text', { x: ex + dir * 3, y: l.y + 3.6, class: 'tw-lab', fill: COLORS[l.c], 'text-anchor': s === 'R' ? 'start' : 'end' }, svg, o.N[l.c] + ' (' + l.v + ')');
      });
    });
  }

  // ---------- widgets ----------
  var W = {};
  /** Volume total : rose (angle ∝ valeur, rayon ∝ √valeur). o.hideZero masque les classes à 0. */
  W.rose = function (host, recs, o) {
    o = norm(o); var tot = D.totals(recs), n = recs.length, C = card(host, o, rangeLabel(o)), k = dom('div', 'tw-kpi', C.body);
    dom('small', '', k, o.X.totalL); dom('b', '', k, String(n));
    var svg = svgEl('svg', { viewBox: '-40 0 380 190', class: 'tw-svg' }, C.body); o.classes = classesOf(o, recs); drawRose(svg, 150, 98, 50, 9, tot, o, false);
  };
  /** Période de pointe : volume maximal sur une fenêtre glissante (o.peakWindow, en secondes). */
  W.peak = function (host, recs, o) {
    o = norm(o); var f = tf(o), pk = D.peak(recs, o.t0, o.t1, o.peakWindow), C = card(host, o, rangeLabel(o)), k = dom('div', 'tw-kpi', C.body);
    dom('small', '', k, o.X.peakL); dom('b', '', k, String(pk.total));
    var r = dom('div', 'tw-range', C.body); r.innerHTML = f.full(pk.start) + ' -<br>' + f.full(pk.end);
    var svg = svgEl('svg', { viewBox: '-40 0 380 190', class: 'tw-svg' }, C.body); o.classes = classesOf(o, recs); drawRose(svg, 150, 98, 50, 9, pk.totals, o, false);
    return pk;
  };
  /** Anneau avec total au centre (volume par catégorie). */
  W.donut = function (host, recs, o) {
    o = norm(o); o.footer = o.footer || (o.X.unit + ': ' + stepLabel(o.unit || 1, o.X)); var tot = D.totals(recs), C = card(host, o, rangeLabel(o));
    var svg = svgEl('svg', { viewBox: '-40 0 380 190', class: 'tw-svg' }, C.body); o.classes = classesOf(o, recs); drawRose(svg, 150, 96, 54, 34, tot, o, true);
    svgEl('text', { x: 150, y: 106, class: 'tw-big', 'text-anchor': 'middle' }, svg, recs.length);
  };
  function tipFor(C, o, f, B, cl, step, i, ev) {
    var t = C.tip || (C.tip = dom('div', 'tw-tip', C.body)), t0 = o.t0 + i * step, h = '<b>' + f.full(t0) + ' → ' + f.time(t0 + step) + '</b>';
    cl.forEach(function (c) { if (B.ser[c][i]) h += '<br><span style="color:' + COLORS[c] + '">■</span> ' + o.N[c] + ' : ' + B.ser[c][i]; }); h += '<br>Total : ' + B.tot[i];
    t.innerHTML = h; var r = C.body.getBoundingClientRect(); t.style.left = Math.min(r.width - 150, Math.max(0, ev.clientX - r.left + 12)) + 'px'; t.style.top = Math.max(0, ev.clientY - r.top - 20) + 'px'; t.style.display = 'block';
  }
  function axes(svg, o, f, B, step, m, W, H, ym, ts, y, bw, xt) {
    var iw = W - m.l - m.r, i, v;
    for (v = 0; v <= ym; v += ts) { svgEl('line', { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), class: 'tw-grid' }, svg); svgEl('text', { x: m.l - 6, y: y(v) + 3.6, class: 'tw-ax', 'text-anchor': 'end' }, svg, v); }
    svgEl('text', { x: 6, y: m.t - 12, class: 'tw-axt' }, svg, o.X.count);
    var k = Math.ceil(B.n / Math.max(2, Math.floor(iw / 66)));
    for (i = 0; i < B.n; i += k) {
      var x = xt(i), t = o.t0 + i * step; svgEl('line', { x1: x, x2: x, y1: H - m.b, y2: H - m.b + 4, class: 'tw-grid' }, svg);
      if (o.timeMode === 'clock') { svgEl('text', { x: x, y: H - m.b + 15, class: 'tw-ax', 'text-anchor': 'middle' }, svg, f.date(t)); svgEl('text', { x: x, y: H - m.b + 26, class: 'tw-ax', 'text-anchor': 'middle' }, svg, f.time(t)); }
      else svgEl('text', { x: x, y: H - m.b + 16, class: 'tw-ax', 'text-anchor': 'middle' }, svg, f.time(t));
    }
    svgEl('text', { x: m.l + iw / 2, y: H - 4, class: 'tw-axt', 'text-anchor': 'middle' }, svg, o.timeMode === 'clock' ? o.X.clock : o.X.time);
  }
  /** Barres empilées par classe + courbe de tendance (moyenne mobile). */
  W.stacked = function (host, recs, o) {
    o = norm(o); var f = tf(o), cl = classesOf(o, recs), step = o.step && o.step !== 'auto' ? o.step : autoStep(o.t1 - o.t0, o.maxBars || 26), B = D.bin(recs, o.t0, o.t1, step, cl);
    var C = card(host, o, rangeLabel(o)), Wd = 820, H = 232, m = { l: 46, r: 14, t: 44, b: o.timeMode === 'clock' ? 48 : 38 }, iw = Wd - m.l - m.r, ih = H - m.t - m.b;
    var svg = svgEl('svg', { viewBox: '0 0 ' + Wd + ' ' + H, class: 'tw-svg' }, C.body), mx = Math.max.apply(null, B.tot.concat([1])), ts = niceStep(mx / 4), ym = Math.ceil(mx / ts) * ts;
    var y = function (v) { return m.t + ih - v / ym * ih; }, bw = iw / B.n, xt = function (i) { return m.l + bw * (i + .5); };
    legend(svg, [{ trend: 1, label: o.X.trend }].concat(cl.map(function (c) { return { label: o.N[c], color: COLORS[c] }; })), 16, Wd);
    axes(svg, o, f, B, step, m, Wd, H, ym, ts, y, bw, xt);
    var tr = B.tot.map(function (_, i) { var a = 0, n = 0; for (var k = i - 1; k <= i + 1; k++) if (k >= 0 && k < B.n) { a += B.tot[k]; n++; } return [xt(i), y(a / n)]; });
    if (tr.length > 1) { var d = smooth(tr); svgEl('path', { d: d + 'L' + tr[tr.length - 1][0] + ' ' + y(0) + 'L' + tr[0][0] + ' ' + y(0) + 'Z', fill: 'rgba(255,255,255,.10)' }, svg); svgEl('path', { d: d, fill: 'none', stroke: 'rgba(255,255,255,.4)', 'stroke-width': 1.4 }, svg); }
    for (var i = 0; i < B.n; i++) {
      var base = 0; cl.forEach(function (c) { var v = B.ser[c][i]; if (!v) return; var h = v / ym * ih; svgEl('rect', { x: m.l + bw * i + bw * .2, y: y(base + v), width: bw * .6, height: h, fill: COLORS[c] }, svg); base += v; });
      (function (i) { var r = svgEl('rect', { x: m.l + bw * i, y: m.t, width: bw, height: ih, fill: 'transparent' }, svg); r.addEventListener('mousemove', function (ev) { tipFor(C, o, f, B, cl, step, i, ev); }); r.addEventListener('mouseleave', function () { if (C.tip) C.tip.style.display = 'none'; }); })(i);
    }
    return { step: step, bins: B };
  };
  /** Courbes remplies par classe dans le temps (unité de temps configurable, 1 s par défaut). */
  W.area = function (host, recs, o) {
    o = norm(o); var f = tf(o), cl = classesOf(o, recs), step = o.step && o.step !== 'auto' ? o.step : (o.t1 - o.t0 <= 300 ? 1 : autoStep(o.t1 - o.t0, 120)), B = D.bin(recs, o.t0, o.t1, step, cl);
    o.footer = o.footer || (o.X.unit + ': ' + stepLabel(step, o.X)); var C = card(host, o, rangeLabel(o)), Wd = 820, H = 232, m = { l: 46, r: 14, t: 44, b: o.timeMode === 'clock' ? 48 : 38 }, iw = Wd - m.l - m.r, ih = H - m.t - m.b;
    var svg = svgEl('svg', { viewBox: '0 0 ' + Wd + ' ' + H, class: 'tw-svg' }, C.body), mx = Math.max.apply(null, cl.map(function (c) { return Math.max.apply(null, B.ser[c].concat([0])); }).concat([1])), ts = Math.max(1, niceStep(mx / 4)), ym = Math.ceil(mx / ts) * ts;
    var y = function (v) { return m.t + ih - v / ym * ih; }, bw = iw / B.n, xt = function (i) { return m.l + bw * (i + .5); };
    legend(svg, cl.map(function (c) { return { label: o.N[c], color: COLORS[c] }; }), 16, Wd);
    axes(svg, o, f, B, step, m, Wd, H, ym, ts, y, bw, xt);
    cl.forEach(function (c) {
      var s = B.ser[c]; if (!s.some(function (v) { return v; })) return; var pts = s.map(function (v, i) { return [xt(i), y(v)]; }), d = smooth(pts);
      svgEl('path', { d: d + 'L' + pts[pts.length - 1][0] + ' ' + y(0) + 'L' + pts[0][0] + ' ' + y(0) + 'Z', fill: COLORS[c], 'fill-opacity': .32 }, svg); svgEl('path', { d: d, fill: 'none', stroke: COLORS[c], 'stroke-width': 1.6 }, svg);
    });
    for (var i = 0; i < B.n; i++) (function (i) { var r = svgEl('rect', { x: m.l + bw * i, y: m.t, width: bw, height: ih, fill: 'transparent' }, svg); r.addEventListener('mousemove', function (ev) { tipFor(C, o, f, B, cl, step, i, ev); }); r.addEventListener('mouseleave', function () { if (C.tip) C.tip.style.display = 'none'; }); })(i);
    return { step: step, bins: B };
  };

  // ---------- tableau de bord complet (barre d'outils + 6 cartes) ----------
  function dashboard(host, ds, cfg) {
    cfg = cfg || {}; host.innerHTML = '';
    var range = ds.range || (function () { var all = [].concat(ds.crossings || [], ds.movements || [], ds.zoneEvents || [], ds.detections || []), mx = 0; all.forEach(function (e) { if (e.t > mx) mx = e.t; }); return [0, Math.ceil(mx + 1)]; })();
    var st = { kind: cfg.kind || 'line', ids: cfg.ids || null, dir: 'ALL', classes: [], t0: range[0], t1: range[1], lang: cfg.lang || 'fr', timeMode: cfg.timeMode || 'video', start: cfg.start || (ds.meta && ds.meta.start) || 0, step: 'auto', peakWindow: cfg.peakWindow || 0 };
    var bar = dom('div', 'tw-bar', host), grid = dom('div', 'tw-dash', host);
    function lists() {
      var mv = {}; (ds.movements || []).forEach(function (e) { mv[e.from + '>' + e.to] = 1; });
      return { line: (ds.lines || []).map(function (l) { return l.id || l; }), zone: (ds.zones || []).map(function (z) { return z.id || z; }), movement: Object.keys(mv).sort(), image: [] };
    }
    function defaults() { var L = lists()[st.kind] || []; st.ids = st.kind === 'movement' ? L.slice(0, 6) : L.slice(); }
    if (!st.ids) defaults();
    function ctl() {
      bar.innerHTML = ''; var X = TXT[st.lang], L = lists(), row;
      function grp(label) { var g = dom('div', 'tw-g', bar); var pt = {Source:'Origem', Lines:'Linhas', Direction:'Sentido', Classes:'Classes', Period:'Período', Interval:'Intervalo', Event:'Evento', 'Time / language':'Tempo / idioma', 'Movements (A>B)':'Movimentos (A>B)'}; dom('span', 'tw-l', g, st.lang === 'pt' ? (pt[label] || label) : label); return g; }
      function chips(g, items, sel, on, labelFn) { items.forEach(function (it) { var b = dom('button', 'tw-chip' + (sel(it) ? ' on' : ''), g, labelFn ? labelFn(it) : it); b.onclick = function () { on(it); }; }); }
      var g1 = grp(st.lang === 'fr' ? 'Source' : 'Source'), kinds = [['image', st.lang === 'fr' ? 'Image entière' : 'Entire image'], ['line', st.lang === 'fr' ? 'Lignes' : 'Lines'], ['zone', 'Zones'], ['movement', st.lang === 'fr' ? 'Mouvements' : 'Movements']];
      kinds.forEach(function (k) { var b = dom('button', 'tw-chip' + (st.kind === k[0] ? ' on' : ''), g1, k[1]); b.disabled = k[0] === 'image' ? !ds.detections : !L[k[0]].length; b.onclick = function () { st.kind = k[0]; defaults(); draw(); ctl(); }; });
      if (st.kind !== 'image') { var g2 = grp(st.kind === 'movement' ? (st.lang === 'fr' ? 'Mouvements (A>B)' : 'Movements (A>B)') : st.kind === 'zone' ? 'Zones' : (st.lang === 'fr' ? 'Lignes' : 'Lines'));
        chips(g2, L[st.kind], function (i) { return st.ids.indexOf(i) >= 0; }, function (i) { var p = st.ids.indexOf(i); if (p >= 0) st.ids.splice(p, 1); else st.ids.push(i); draw(); ctl(); }, function (i) { return i.replace('>', ' → '); }); }
      if (st.kind === 'line') { var g3 = grp(st.lang === 'fr' ? 'Sens' : 'Direction'); ['ALL', 'IN', 'OUT'].forEach(function (d) { var b = dom('button', 'tw-chip' + (st.dir === d ? ' on' : ''), g3, d === 'ALL' ? X.all : d); b.onclick = function () { st.dir = d; draw(); ctl(); }; }); }
      if (st.kind === 'zone') {
        var zoneMode = grp(st.lang === 'fr' ? 'Événement' : 'Event');
        chips(zoneMode, ['enter', 'exit'], function (mode) { return (st.event || 'enter') === mode; },
          function (mode) { st.event = mode; draw(); ctl(); },
          function (mode) { return st.lang === 'fr' ? (mode === 'enter' ? 'Entrées' : 'Sorties') : (mode === 'enter' ? 'Entries' : 'Exits'); });
      }
      var g4 = grp(st.lang === 'fr' ? 'Classes' : 'Classes'); chips(g4, ORDER.filter(function (c) { return c !== 'heavy_truck'; }), function (c) { return !st.classes.length || st.classes.indexOf(c) >= 0; }, function (c) {
        if (!st.classes.length) st.classes = ORDER.filter(function (x) { return x !== 'heavy_truck'; }); var p = st.classes.indexOf(c); if (p >= 0) st.classes.splice(p, 1); else st.classes.push(c); if (st.classes.length === ORDER.length - 1) st.classes = []; draw(); ctl(); }, function (c) { return NAMES[st.lang][c]; });
      var g5 = grp(st.lang === 'fr' ? 'Période' : 'Period'), a = dom('input', '', g5), b2 = dom('input', '', g5), sp = dom('span', 'tw-v', g5);
      [a, b2].forEach(function (r) { r.type = 'range'; r.min = range[0]; r.max = range[1]; r.step = 1; }); a.value = st.t0; b2.value = st.t1; sp.textContent = Math.round(st.t0) + ' – ' + Math.round(st.t1) + ' s';
      function chg() { var x = +a.value, y = +b2.value; if (x >= y) { if (this === a) x = y - 1; else y = x + 1; } st.t0 = x; st.t1 = y; sp.textContent = x + ' – ' + y + ' s'; draw(); }
      a.oninput = chg; b2.oninput = chg;
      var g6 = grp(st.lang === 'fr' ? 'Intervalle' : 'Interval'), sel = dom('select', '', g6); [['auto', 'auto']].concat([1, 2, 5, 10, 30, 60, 300, 600, 3600].map(function (s) { return [s, stepLabel(s, X)]; })).forEach(function (o) { var op = dom('option', '', sel, o[1]); op.value = o[0]; if (String(st.step) === String(o[0])) op.selected = true; });
      sel.onchange = function () { st.step = sel.value === 'auto' ? 'auto' : +sel.value; draw(); };
      var g7 = grp(st.lang === 'fr' ? 'Temps / langue' : 'Time / language'), tb = dom('button', 'tw-chip', g7, st.timeMode === 'clock' ? (st.lang === 'fr' ? 'Horloge' : 'Clock') : (st.lang === 'fr' ? 'Vidéo' : 'Video')); tb.onclick = function () { st.timeMode = st.timeMode === 'clock' ? 'video' : 'clock'; draw(); ctl(); };
      var lb = dom('button', 'tw-chip', g7, st.lang.toUpperCase()); lb.onclick = function () { st.lang = {fr:'en',en:'pt',pt:'fr'}[st.lang]; draw(); ctl(); };
      if (cfg.relativeOnly) tb.remove();
    }
    function draw() {
      var X = TXT[st.lang], scope = { kind: st.kind, ids: st.ids, dir: st.dir, event: st.event }, recs = D.select(ds, scope, { classes: st.classes, t0: st.t0, t1: st.t1 }), ttl = D.title(scope, st.lang);
      var base = { lang: st.lang, timeMode: st.timeMode, start: st.start, t0: st.t0, t1: st.t1, classes: st.classes.length ? ORDER.filter(function (c) { return st.classes.indexOf(c) >= 0; }) : null, step: st.step, peakWindow: st.peakWindow || Math.max(1, (st.t1 - st.t0) / 4) };
      function slot(span) { var d = dom('div', 'tw-s' + span, grid); return d; }
      grid.innerHTML = '';
      function mk(span, fn, title, extra) { var d = slot(span), o = {}; for (var k in base) o[k] = base[k]; o.title = title; for (var j in (extra || {})) o[j] = extra[j]; fn(d, recs, o); }
      mk(6, W.rose, ttl + ' - ' + X.total); mk(6, W.peak, ttl + ' - ' + X.peak);
      mk(12, W.stacked, ttl + ' - ' + X.dist);
      mk(8, W.area, ttl + ' - ' + X.distS); mk(4, W.donut, ttl + ' ' + X.vol);
    }
    ctl(); draw();
    return { state: st, redraw: draw, setData: function (n) { ds = n; defaults(); ctl(); draw(); } };
  }

  return { COLORS: COLORS, ORDER: ORDER, NAMES: NAMES, data: D, rose: W.rose, peak: W.peak, donut: W.donut, stacked: W.stacked, area: W.area, dashboard: dashboard };
});
