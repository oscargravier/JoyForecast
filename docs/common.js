// Code partagé par les pages de JoyForecast : données, formats, couleurs, contrôles, graphes.
const JF = (() => {
  const TZ = 'Australia/Sydney';
  const H = 3600e3;
  const REFRESH_MS = 5 * 60e3;
  const STALE_S = 6 * 3600;

  // --- Langue : français (par défaut) ou anglais, mémorisée sur l'appareil -------------------
  // L(fr, en) choisit le texte de la langue courante. Changer de langue recharge la page.
  const LANG = (() => { try { return JSON.parse(localStorage.getItem('lang')) === 'en' ? 'en' : 'fr'; } catch { return 'fr'; } })();
  const L = (fr, en) => LANG === 'en' ? en : fr;
  const LOCALE = L('fr-FR', 'en-AU');

  const MODES = [
    { id: 'wind', label: L('Vent · kite, wing', 'Wind · kite, wing'), kind: 'wind' },
    { id: 'surf', label: L('Surf · houle + vent', 'Surf · swell + wind'), kind: 'wave' },
  ];
  const COMPASS = L(['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO'],
                    ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW']);
  const fmt = {
    hour: new Intl.DateTimeFormat('fr-FR', { timeZone: TZ, hour: '2-digit', hourCycle: 'h23' }),
    day: new Intl.DateTimeFormat(LOCALE, { timeZone: TZ, weekday: 'short', day: 'numeric' }),
    time: new Intl.DateTimeFormat(LOCALE, { timeZone: TZ, weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
    clock: new Intl.DateTimeFormat(LOCALE, { timeZone: TZ, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
  };

  // Noms venus de config.py (en français) : « Bouée de Sydney » → « Sydney buoy ».
  const buoyName = name => LANG === 'en' ? String(name).replace(/^Bouée de (.+)$/, '$1 buoy') : name;

  // Textes fixes du HTML : data-en="…" (texte) et data-en-label="…" (aria-label), plus le
  // sélecteur FR | EN à côté du titre.
  function setupLanguage() {
    document.documentElement.lang = LANG;
    if (LANG === 'en') {
      document.querySelectorAll('[data-en]').forEach(el => { el.textContent = el.dataset.en; });
      document.querySelectorAll('[data-en-label]').forEach(el => el.setAttribute('aria-label', el.dataset.enLabel));
      if (document.body.dataset.enTitle) document.title = document.body.dataset.enTitle;
    }
    const box = document.getElementById('lang');
    if (!box) return;
    box.replaceChildren(...[['fr', 'FR'], ['en', 'EN']].map(([id, label]) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = label; b.lang = id;
      b.setAttribute('aria-pressed', String(id === LANG));
      b.onclick = () => { if (id !== LANG) { store.set('lang', id); location.reload(); } };
      return b;
    }));
  }

  const localHour = ms => Number(fmt.hour.formatToParts(ms).find(p => p.type === 'hour').value) % 24;
  const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const esc = s => String(s).replace(/[<>&"]/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' })[c]);
  const compass = deg => deg == null ? '—' : COMPASS[Math.round(deg / 22.5) % 16];
  // Les nombres venus de data.json passent par Number() avant d'entrer dans le HTML.
  const fix = (v, d) => v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toFixed(d);
  const int = v => fix(v, 0);
  const slot = i => css(`--s${((i - 1) % 6) + 1}`);
  const store = {
    get(k, fallback) { try { const v = localStorage.getItem(k); return v == null ? fallback : JSON.parse(v); } catch { return fallback; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
  };

  // --- Données -------------------------------------------------------------------------------

  // Sur GitHub Pages : la branche data du même dépôt. Sinon (tests en local) : data.json à côté
  // de la page, ou un chemin relatif passé en ?data=… (jamais une autre adresse).
  function dataUrl() {
    const override = new URLSearchParams(location.search).get('data');
    if (override && /^[\w.\/-]+$/.test(override) && !override.startsWith('/')) return override;
    if (location.hostname.endsWith('.github.io')) {
      const owner = location.hostname.split('.')[0];
      const repo = location.pathname.split('/').filter(Boolean)[0];
      return `https://raw.githubusercontent.com/${owner}/${repo}/data/data.json`;
    }
    return 'data.json';
  }

  function showLoadError(url, err) {
    let el = document.getElementById('load-error');
    if (!el) {
      el = document.createElement('section');
      el.id = 'load-error';
      el.className = 'card warn';
      document.querySelector('main').prepend(el);
    }
    const missing = /HTTP 404/.test(err.message);
    el.innerHTML = `<b>${L('Données indisponibles', 'Data unavailable')}</b> (${esc(err.message)}) : <span class="muted">${esc(url)}</span>` +
      (missing ? L(`<br>Le fichier n'existe pas encore. Dans l'onglet <i>Actions</i> du dépôt, lance
        <i>Mise à jour vent et houle</i> et vérifie que l'exécution passe au vert : elle crée la branche
        <code>data</code>. Le dépôt doit être public.`, `<br>The file doesn't exist yet. In the repository's <i>Actions</i> tab, run
        <i>Mise à jour vent et houle</i> and check that it turns green: it creates the <code>data</code>
        branch. The repository must be public.`) : '');
  }

  // Charge data.json, le recharge toutes les 5 min et au retour sur la page.
  function start(onData) {
    let loaded = false;
    const load = async () => {
      const url = dataUrl();
      try {
        const res = await fetch(`${url}${url.includes('?') ? '&' : '?'}t=${Date.now()}`, { cache: 'no-store' });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        onData(await res.json());
        loaded = true;
        document.getElementById('load-error')?.remove();
      } catch (err) {
        if (!loaded) showLoadError(url, err);   // sinon, on garde l'affichage précédent
      }
    };
    document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
    setInterval(load, REFRESH_MS);
    load();
  }

  const modelsOf = (data, kind) => kind === 'wind' ? data.wind_models : data.wave_models;
  const spotsOf = (data, mode) => data.spots.filter(s => s.mode === mode);
  const homeSpot = (data, mode) => spotsOf(data, mode).find(s => s.home) || spotsOf(data, mode)[0];

  // --- Contrôles -----------------------------------------------------------------------------

  function chip(label, pressed, onclick, color) {
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('aria-pressed', String(pressed));
    if (color) b.innerHTML = `<span class="sw" style="background:${color}"></span>`;
    b.append(label);
    b.onclick = onclick;
    return b;
  }

  // options : [{ id, label, color? }]
  const chips = (el, options, current, onPick) =>
    el.replaceChildren(...options.map(o => chip(o.label, o.id === current, () => onPick(o.id), o.color)));

  // groups : [{ label?, options: [{ id, label }] }]
  function select(el, groups, current, onPick) {
    el.innerHTML = groups.map(g => {
      const opts = g.options.map(o => `<option value="${esc(o.id)}" ${o.id === current ? 'selected' : ''}>${esc(o.label)}</option>`).join('');
      return g.label ? `<optgroup label="${esc(g.label)}">${opts}</optgroup>` : opts;
    }).join('');
    el.onchange = () => onPick(el.value);
  }

  // --- Graphes temporels ---------------------------------------------------------------------

  // 48 h de passé, puis jusqu'à minuit (heure de Sydney), ou minuit du lendemain après 16 h.
  function windowRange(now) {
    const nextMidnight = t => { for (let i = 0; i < 30 && localHour(t) !== 0; i++) t += H; return t; };
    let end = nextMidnight(Math.floor(now / H) * H + H);
    if (localHour(now) >= 16) end = nextMidnight(end + H);
    return [now - 48 * H, end];
  }

  // `end` : fin de l'axe quand le graphe défile au-delà de la fenêtre visible (jusqu'à 7 jours).
  function timeAxis(now, end) {
    const [min, winEnd] = windowRange(now), max = end ?? winEnd;
    return {
      type: 'linear', min, max,
      afterBuildTicks(axis) {
        const ticks = [];
        for (let t = Math.ceil(axis.min / H) * H; t <= axis.max; t += H) if (localHour(t) % 6 === 0) ticks.push({ value: t });
        axis.ticks = ticks;
      },
      ticks: { color: css('--text-secondary'), maxRotation: 0, autoSkip: true,
               callback: v => localHour(v) === 0 ? fmt.day.format(v) : `${localHour(v)}h` },
      grid: { color: ctx => ctx.tick && localHour(ctx.tick.value) === 0 ? css('--text-secondary') : css('--line') },
    };
  }

  // Trait vertical à l'heure actuelle (pointillé) et à l'heure touchée (plein).
  const markers = getState => ({
    id: 'markers',
    afterDatasetsDraw(chart) {
      const { ctx, chartArea: a, scales: { x } } = chart;
      const draw = (ms, color, dash) => {
        const px = x.getPixelForValue(ms);
        if (px < a.left || px > a.right) return;
        ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.setLineDash(dash);
        ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke(); ctx.restore();
      };
      const { now, hover } = getState();
      draw(now, css('--text-secondary'), [4, 4]);
      if (hover != null) draw(hover, css('--text-primary'), []);
    },
  });

  function withAlpha(color, a) {
    const n = parseInt(color.slice(1), 16);
    return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`;
  }

  const points = (rows, idx) => rows.map(r => ({ x: r[0] * 1000, y: r[idx] }));

  function line(label, color, data, o = {}) {
    return { label, data, borderColor: color, backgroundColor: o.bg || color, borderWidth: o.width || 2,
             borderDash: o.dash || [], pointRadius: o.pointRadius || 0, tension: o.tension ?? 0.25,
             spanGaps: o.spanGaps || false, fill: o.fill || false };
  }

  // Largeur fixe de l'axe vertical : les graphes d'un même panneau gardent ainsi le même axe du temps.
  const Y_AXIS_PX = 40;

  // Flèche qui part d'où vient le vent (ou la houle) et pointe là où il va.
  // Contour de la flèche (ajouté au chemin courant), centré sur (x, y), pointe dans le sens du vent.
  function arrowPath(ctx, x, y, dir, size) {
    const k = size / 20, r = (dir + 180) * Math.PI / 180, cos = Math.cos(r), sin = Math.sin(r);
    const pt = (px, py) => [x + k * (px * cos - py * sin), y + k * (px * sin + py * cos)];
    [[0, -10], [6, 6], [0, 3], [-6, 6]].forEach(([px, py], i) => ctx[i ? 'lineTo' : 'moveTo'](...pt(px, py)));
    ctx.closePath();
  }

  function drawArrow(ctx, x, y, dir, size, color) {
    ctx.save();
    ctx.fillStyle = color;
    ctx.beginPath(); arrowPath(ctx, x, y, dir, size); ctx.fill();
    ctx.restore();
  }

  // Bande de flèches de direction : une ligne par série, une flèche toutes les 1, 3 ou 6 h selon la
  // place. lanes : [{ color, rows, idx, tolMs }] ; la valeur prise est la plus proche de l'heure.
  const ARROW_ROW_PX = 18;
  const arrowsPlugin = getLanes => ({
    id: 'arrows',
    afterDatasetsDraw(chart) {
      const { ctx, chartArea: a, scales: { x } } = chart, lanes = getLanes();
      if (!lanes.length) return;
      const pxPerH = x.getPixelForValue(x.min + H) - x.getPixelForValue(x.min);
      const step = [1, 2, 3, 6, 12].find(s => s * pxPerH >= 13) || 12;
      const unit = (a.bottom - a.top) / lanes.reduce((n, l) => n + (l.weight || 1), 0);
      const size = Math.min(15, unit - 2, step * pxPerH - 1);
      let top = a.top;
      lanes.forEach(lane => {
        const h = unit * (lane.weight || 1), y = top + h / 2;
        top += h;
        if (lane.groups) { drawGroups(ctx, x, a, lane.groups(), y, true, 19); return; }
        for (let t = Math.ceil(x.min / H) * H; t <= x.max; t += H) {
          if (localHour(t) % step) continue;
          const r = nearest(lane.rows, t, lane.tolMs);
          if (r && r[lane.idx] != null) drawArrow(ctx, x.getPixelForValue(t), y, r[lane.idx], size, lane.color);
        }
      });
    },
  });

  // Lever et coucher du soleil (équation du lever de soleil, précision de l'ordre de la minute).
  // Renvoie [lever, coucher] en ms UTC pour le jour solaire qui contient `ms`.
  function sunTimes(ms, lat, lon) {
    const rad = Math.PI / 180, jd = ms / 86400e3 + 2440587.5;
    const n = Math.round(jd - 2451545 + 0.0008 + lon / 360), jStar = n - lon / 360;
    const m = (357.5291 + 0.98560028 * jStar) % 360;
    const c = 1.9148 * Math.sin(m * rad) + 0.02 * Math.sin(2 * m * rad) + 0.0003 * Math.sin(3 * m * rad);
    const l = (m + c + 180 + 102.9372) % 360;
    const transit = 2451545 + jStar + 0.0053 * Math.sin(m * rad) - 0.0069 * Math.sin(2 * l * rad);
    const decl = Math.asin(Math.sin(l * rad) * Math.sin(23.44 * rad));
    const cosW = (Math.sin(-0.833 * rad) - Math.sin(lat * rad) * Math.sin(decl)) / (Math.cos(lat * rad) * Math.cos(decl));
    const w = Math.acos(Math.max(-1, Math.min(1, cosW))) / rad;
    const toMs = j => (j - 2440587.5) * 86400e3;
    return [toMs(transit - w / 360), toMs(transit + w / 360)];
  }

  // Nuits grisées (du coucher au lever du soleil au point donné), sous les courbes.
  const nightPlugin = (lat, lon) => ({
    id: 'night',
    beforeDatasetsDraw(chart) {
      const { ctx, chartArea: a, scales: { x } } = chart;
      ctx.save();
      ctx.fillStyle = css('--night');
      for (let d = x.min - 86400e3; d <= x.max + 86400e3; d += 86400e3) {
        const set = sunTimes(d, lat, lon)[1], rise = sunTimes(d + 86400e3, lat, lon)[0];
        const x0 = Math.max(a.left, x.getPixelForValue(set)), x1 = Math.min(a.right, x.getPixelForValue(rise));
        if (x1 > x0) ctx.fillRect(x0, a.top, x1 - x0, a.bottom - a.top);
      }
      ctx.restore();
    },
  });

  // Bandeau au-dessus d'un graphe : flèches de direction (facultatives) puis nom du jour, centré
  // sur midi (heure de Sydney). Le graphe réserve cette hauteur en haut (layout.padding.top).
  const ARROW_BAND_PX = 26, DAY_BAND_PX = 15;
  const topBandHeight = withArrows => (withArrows ? ARROW_BAND_PX : 0) + DAY_BAND_PX;

  // Flèche fine (un trait et une pointe) : la direction d'un modèle, posée sur la flèche noire.
  // Trait fin partant du centre (x, y) vers où va le vent selon un modèle, terminé par une pointe.
  // L'appelant découpe la partie cachée sous la grande flèche : seul ce qui dépasse du contour se voit.
  function drawThinArrow(ctx, x, y, dir, len, color) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate((dir + 180) * Math.PI / 180);
    ctx.strokeStyle = color; ctx.lineWidth = 1.8; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(0, 0); ctx.lineTo(0, -len);
    ctx.moveTo(-3.5, -len + 4.5); ctx.lineTo(0, -len); ctx.lineTo(3.5, -len + 4.5);
    ctx.stroke();
    ctx.restore();
  }

  // groups() → [{ t0, t1, dir, color, models: [{ dir, color }] }] : une flèche par période de
  // direction à peu près constante, au milieu de la période, avec un trait fin sous toute la période.
  // Une flèche noire au milieu de chaque groupe, un trait gris sous toute sa durée ; avec `thin`,
  // la direction de chaque modèle en traits fins de couleur posés sur la flèche noire.
  function drawGroups(ctx, x, a, groups, y, thin, size = 22) {
    let lastMid = -Infinity;
    for (const g of groups) {
      const x0 = Math.max(a.left, x.getPixelForValue(g.t0)), x1 = Math.min(a.right, x.getPixelForValue(g.t1));
      const mid = x.getPixelForValue((g.t0 + g.t1) / 2);
      if (x1 < a.left || x0 > a.right) continue;
      if (!thin) {                           // trait gris sous toute la durée de la période
        ctx.save();
        ctx.strokeStyle = css('--line'); ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(x0 + 1, y + size / 2 + 1); ctx.lineTo(x1 - 1, y + size / 2 + 1); ctx.stroke();
        ctx.restore();
      }
      if (mid < a.left || mid > a.right || mid - lastMid < size + (thin ? 0 : 2)) continue;   // pas de chevauchement
      lastMid = mid;
      if (thin && g.models.length) {
        ctx.save();
        ctx.beginPath();
        ctx.rect(mid - size * 2, y - size * 2, size * 4, size * 4);
        arrowPath(ctx, mid, y, g.dir, size);
        ctx.clip('evenodd');                 // tout sauf l'intérieur de la grande flèche
        for (const m of g.models) drawThinArrow(ctx, mid, y, m.dir, size / 2 + 6, m.color);
        ctx.restore();
      }
      drawArrow(ctx, mid, y, g.dir, size, g.color);
    }
  }

  // Direction « majoritaire » d'un ensemble de directions (°) : on garde le plus grand groupe de
  // directions à moins de `tol` degrés les unes des autres, on écarte les modèles en désaccord,
  // puis on fait la moyenne circulaire de ce groupe.
  function consensusDir(dirs, tol = 45) {
    dirs = dirs.filter(d => d != null);
    if (!dirs.length) return null;
    const diff = (a, b) => Math.abs(((a - b + 540) % 360) - 180);
    let best = [];
    for (const d of dirs) {
      const near = dirs.filter(e => diff(d, e) <= tol);
      if (near.length > best.length) best = near;
    }
    const s = best.reduce((n, d) => n + Math.sin(d * Math.PI / 180), 0), c = best.reduce((n, d) => n + Math.cos(d * Math.PI / 180), 0);
    return (Math.atan2(s, c) * 180 / Math.PI + 360) % 360;
  }

  const topBandPlugin = (groups = null) => ({
    id: 'topBand',
    afterDatasetsDraw(chart) {
      const { ctx, chartArea: a, scales: { x } } = chart;
      const dayY = a.top - DAY_BAND_PX / 2 - 1;
      ctx.save();
      if (groups) drawGroups(ctx, x, a, groups(), a.top - DAY_BAND_PX - ARROW_BAND_PX / 2, false);
      ctx.fillStyle = css('--text-secondary');
      ctx.font = `600 11px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      for (let t = Math.floor(x.min / H) * H - 24 * H; t <= x.max; t += H) {
        if (localHour(t) !== 12) continue;
        const px = x.getPixelForValue(t);
        if (px >= a.left + 12 && px <= a.right - 12) ctx.fillText(fmt.day.format(t), px, dayY);
      }
      ctx.restore();
    },
  });

  // Regroupe des heures [ms, direction] consécutives tant que la direction reste à moins de `tol`
  // degrés de la moyenne du groupe. Un groupe de moins de `minH` heures (une saute de vent) est
  // fondu dans son voisin. Renvoie [{ t0, t1, dir }] (moyenne circulaire du groupe).
  function directionGroups(points, tol = 22.5, minH = 3, stepMs = H) {
    const diff = (a, b) => Math.abs(((a - b + 540) % 360) - 180);
    const groups = [];
    let g = null;
    for (const [t, d] of points) {
      const breaks = !g || d == null || t - g.last > stepMs * 1.5 || diff(d, g.dir) > tol;
      if (breaks) {
        if (g) groups.push(g);
        g = d == null ? null : { t0: t, last: t, s: 0, c: 0, dir: d };
        if (!g) continue;
      }
      g.last = t; g.s += Math.sin(d * Math.PI / 180); g.c += Math.cos(d * Math.PI / 180);
      g.dir = (Math.atan2(g.s, g.c) * 180 / Math.PI + 360) % 360;
    }
    if (g) groups.push(g);
    const hours = g => (g.last - g.t0) / stepMs + 1;
    for (let i; (i = groups.findIndex(g => hours(g) < minH)) >= 0 && groups.length > 1;) {
      const g = groups[i], prev = groups[i - 1], next = groups[i + 1];
      const near = n => n && g.t0 - n.last <= stepMs * 1.5 || n && n.t0 - g.last <= stepMs * 1.5;
      const into = [prev, next].filter(near).sort((a, b) => diff(a.dir, g.dir) - diff(b.dir, g.dir))[0];
      if (!into) { g.short = true; groups.splice(i, 1); continue; }   // isolé : on l'ignore
      into.t0 = Math.min(into.t0, g.t0); into.last = Math.max(into.last, g.last);
      into.s += g.s; into.c += g.c;
      into.dir = (Math.atan2(into.s, into.c) * 180 / Math.PI + 360) % 360;
      groups.splice(i, 1);
    }
    return groups.map(({ t0, last, dir }) => ({ t0: t0 - stepMs / 2, t1: last + stepMs / 2, dir }));
  }

  const arrowAxis = n => ({ min: 0, max: n, afterFit: s => { s.width = Y_AXIS_PX; },
    grid: { display: false }, ticks: { display: false } });

  // Le graphe défile à l'horizontale : on recopie son axe vertical dans un petit canvas collé à
  // gauche (position: sticky), pour garder l'échelle sous les yeux.
  const stickyYAxis = overlay => ({
    id: 'stickyYAxis',
    afterDraw(chart) {
      const w = Math.ceil(chart.chartArea.left), h = chart.height, dpr = chart.currentDevicePixelRatio || 1;
      if (overlay.width !== Math.round(w * dpr) || overlay.height !== Math.round(h * dpr)) {
        overlay.width = Math.round(w * dpr); overlay.height = Math.round(h * dpr);
        overlay.style.width = `${w}px`; overlay.style.height = `${h}px`;
      }
      const o = overlay.getContext('2d');
      const ph = Math.round(chart.chartArea.bottom * dpr) + 2;   // sans les dates de l'axe du temps
      o.clearRect(0, 0, overlay.width, overlay.height);
      o.fillStyle = css('--surface');
      o.fillRect(0, 0, overlay.width, ph);
      o.drawImage(chart.canvas, 0, 0, overlay.width, ph, 0, 0, overlay.width, ph);
    },
  });

  // Légende en HTML, au-dessus du graphe : elle ne défile pas avec lui.
  const legendHtml = datasets => datasets.map(d => `<span><i class="lg" style="border-top:${d.borderWidth > 1.5 ? 2 : 1.5}px ` +
    `${d.borderDash?.length ? 'dashed' : 'solid'} ${d.borderColor}"></i>${esc(d.label)}</span>`).join('');

  function baseOptions(x, y, legend = true) {
    return {
      responsive: true, maintainAspectRatio: false, animation: false, parsing: false, events: [],
      plugins: { tooltip: { enabled: false },
                 legend: { display: legend, labels: { color: css('--text-primary'), boxWidth: 14, boxHeight: 2, font: { size: 12 } } } },
      scales: { x, y },
    };
  }

  function nearest(rows, ms, tolMs) {
    let best = null;
    for (const r of rows || []) {
      const dt = Math.abs(r[0] * 1000 - ms);
      if (dt <= tolMs && (!best || dt < best.dt)) best = { dt, r };
    }
    return best?.r;
  }

  // Moyenne horaire de plusieurs séries [ts, v1, v2, …] ; `circular` : indices en degrés.
  // Un modèle qui ne sort que toutes les 3 h est interpolé entre ses sorties, pour que la
  // moyenne ne change pas de composition d'une heure à l'autre (ce qui la ferait osciller).
  function meanSeries(seriesList, circular = [], maxGapS = 3 * 3600) {
    const times = [...new Set(seriesList.flatMap(rows => rows.map(r => r[0])))].sort((a, b) => a - b);
    const width = Math.max(0, ...seriesList.map(rows => rows[0]?.length ?? 0));
    const valueAt = (rows, ts, i) => {
      let lo = null, hi = null;
      for (const r of rows) {
        if (r[i] == null) continue;
        if (r[0] === ts) return r[i];
        if (r[0] < ts) lo = r; else if (!hi) hi = r;
      }
      if (!lo || !hi || hi[0] - lo[0] > maxGapS) return null;
      if (circular.includes(i)) return ts - lo[0] <= hi[0] - ts ? lo[i] : hi[i];
      return lo[i] + (hi[i] - lo[i]) * (ts - lo[0]) / (hi[0] - lo[0]);
    };
    return times.map(ts => {
      const out = [ts];
      for (let i = 1; i < width; i++) {
        const v = seriesList.map(rows => valueAt(rows, ts, i)).filter(x => x != null);
        if (!v.length) { out.push(null); continue; }
        if (circular.includes(i)) {
          const s = v.reduce((a, d) => a + Math.sin(d * Math.PI / 180), 0), c = v.reduce((a, d) => a + Math.cos(d * Math.PI / 180), 0);
          out.push((Math.atan2(s, c) * 180 / Math.PI + 360) % 360);
        } else out.push(v.reduce((a, b) => a + b, 0) / v.length);
      }
      return out;
    });
  }

  // --- Notes des modèles ---------------------------------------------------------------------

  // Tableau des notes (échéance de référence), commun à l'accueil et à la revue.
  function notesTable(data, kind, target) {
    const block = data.scores.notes[kind]?.[target] || { all: {}, last_2_days: {} };
    const wind = kind === 'wind';
    const rows = modelsOf(data, kind).map(m => ({ m, all: block.all[m.id], d2: block.last_2_days[m.id] }))
      .sort((a, b) => (b.all?.note ?? -1) - (a.all?.note ?? -1));
    const gap = s => !s ? '—' : wind ? `${fix(s.median_err[0], 1)} / ${fix(s.median_err[1], 1)}`
                                     : `${fix(s.median_err[0], 2)} m · ${fix(s.median_err[1], 1)} s`;
    const cal = s => !s ? '—' : s.coef == null ? fix(s.note_cal, 1) : `${fix(s.note_cal, 1)} <span class="muted">×${fix(s.coef, 2)}</span>`;
    return `<div class="scroll"><table>
      <tr>${L(`<th>Modèle</th><th>Note</th><th>2 j</th><th>Calée</th><th>Écart méd.${wind ? '<br>moy. / raf. kt' : '<br>Hs · Tp'}</th><th>Gros<br>ratés</th><th>Heures</th>`,
             `<th>Model</th><th>Score</th><th>2 d</th><th>Calibr.</th><th>Median err.${wind ? '<br>mean / gust kt' : '<br>Hs · Tp'}</th><th>Big<br>misses</th><th>Hours</th>`)}</tr>
      ${rows.map(({ m, all, d2 }) => `<tr>
        <td><span class="cell-name"><span class="sw" style="background:${slot(m.color)}"></span>${esc(m.label)}</span></td>
        <td class="grade">${all ? fix(all.note, 1) : '—'}</td><td>${d2 ? fix(d2.note, 1) : '—'}</td><td>${cal(all)}</td>
        <td>${gap(all)}</td><td>${all ? int(all.big_miss) + ' %' : '—'}</td><td>${int(all?.n ?? 0)}</td></tr>`).join('')}
    </table></div>`;
  }

  function rulesText(data, kind) {
    const r = data.scores.rules, k = r[kind], lead = int(data.scores.lead_h);
    const min = kind === 'wind' ? `${int(k.min)} kt` : `${fix(k.min, 1)} m`;
    if (LANG === 'en') {
      const half = kind === 'wind' ? `${fix(k.half, 0)} kt` : `${int(k.half_rel * 100)}% of the buoy reading (at least ${fix(k.half_min, 1)} m)`;
      return `Each hour scores 1 if the forecast is exact, 0.5 when it is off by ${half}, and almost 0 beyond three times that. ` +
        `Score out of 10 = mean of these hourly scores, after dropping the worst ${int(r.trim * 100)}% of hours ` +
        `(one isolated miss doesn't sink it). "Calibr.": after correcting the systematic bias ` +
        `(reading ≈ coefficient × forecast). Big miss: off by more than ${int(r.big_miss)} × ${half}. ` +
        `Hours scored: reading or forecast of at least ${min}. ` +
        `Forecast available ${lead} h ahead${kind === 'wave' ? ', at the buoy location' : ''}.`;
    }
    const half = kind === 'wind' ? `${fix(k.half, 0)} kt` : `${int(k.half_rel * 100)} % de la bouée (au moins ${fix(k.half_min, 1)} m)`;
    return `Chaque heure vaut 1 si la prévision est exacte, 0,5 à ${half} d'écart et presque 0 au-delà du triple. ` +
      `Note sur 10 = moyenne de ces scores, après retrait des ${int(r.trim * 100)} % pires heures ` +
      `(un raté isolé ne la fait pas chuter). « Calée » : après correction de l'écart systématique ` +
      `(relevé ≈ coefficient × prévision). Gros raté : écart de plus de ${int(r.big_miss)} × ${half}. ` +
      `Heures notées : relevé ou prévision d'au moins ${min}. ` +
      `Prévision disponible ${lead} h avant${kind === 'wave' ? ', au point de la bouée' : ''}.`;
  }

  function footer(data) {
    const st = data.status, gen = data.generated * 1000;
    const metar = Object.entries(st.wind_obs_source).filter(([, s]) => s === 'metar').map(([id]) => data.wind_stations[id].name);
    const errs = st.errors.length ? `<br><span class="warn">${L('Erreurs : ', 'Errors: ')}${st.errors.map(esc).join(' ; ')}</span>` : '';
    const stale = [...data.wind_models.map(m => ['wind', m]), ...data.wave_models.map(m => ['wave', m])]
      .filter(([kind, m]) => (data.generated - (data.last_fetch?.[kind]?.[m.id] ?? 0)) > STALE_S)
      .map(([, m]) => m.label);
    const staleText = stale.length ? `<br><span class="warn">${L('Prévisions périmées (pas de lecture réussie depuis plus de 6 h) : ',
      'Stale forecasts (no successful read for more than 6 h): ')}${esc(stale.join(', '))}</span>` : '';
    document.getElementById('updated').textContent = `${L('màj', 'updated')} ${fmt.clock.format(gen)}`;
    const metarText = metar.length ? L(` (METAR en repli pour ${esc(metar.join(', '))})`, ` (METAR fallback for ${esc(metar.join(', '))})`) : '';
    document.getElementById('status').innerHTML = L(
      `Prévisions Open-Meteo · vent BOM${metarText} · houle Manly Hydraulics Laboratory / AODN · données générées ${fmt.time.format(gen)}`,
      `Forecasts Open-Meteo · wind BOM${metarText} · swell Manly Hydraulics Laboratory / AODN · data generated ${fmt.time.format(gen)}`) +
      `${staleText}${errs}`;
  }

  setupLanguage();

  return { H, LANG, L, buoyName, MODES, fmt, localHour, css, esc, compass, fix, int, slot, store, start, modelsOf, spotsOf, homeSpot,
           chips, select, windowRange, timeAxis, markers, stickyYAxis, legendHtml, withAlpha, points, line, Y_AXIS_PX, ARROW_ROW_PX, arrowsPlugin, topBandHeight, topBandPlugin, directionGroups, consensusDir, sunTimes, nightPlugin, arrowAxis, baseOptions, nearest, meanSeries,
           notesTable, rulesText, footer };
})();
