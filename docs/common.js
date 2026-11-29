// Code partagé par les pages de JoyForecast : données, formats, couleurs, contrôles, graphes.
const JF = (() => {
  const TZ = 'Australia/Sydney';
  const H = 3600e3;
  const REFRESH_MS = 5 * 60e3;
  const STALE_S = 6 * 3600;
  const MODES = [
    { id: 'wind', label: 'Vent · kite, wing', kind: 'wind' },
    { id: 'surf', label: 'Surf · houle + vent', kind: 'wave' },
  ];
  const COMPASS = ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO'];
  const fmt = {
    hour: new Intl.DateTimeFormat('fr-FR', { timeZone: TZ, hour: '2-digit', hourCycle: 'h23' }),
    day: new Intl.DateTimeFormat('fr-FR', { timeZone: TZ, weekday: 'short', day: 'numeric' }),
    time: new Intl.DateTimeFormat('fr-FR', { timeZone: TZ, weekday: 'short', hour: '2-digit', minute: '2-digit' }),
    clock: new Intl.DateTimeFormat('fr-FR', { timeZone: TZ, hour: '2-digit', minute: '2-digit' }),
  };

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
    el.innerHTML = `<b>Données indisponibles</b> (${esc(err.message)}) : <span class="muted">${esc(url)}</span>` +
      (missing ? `<br>Le fichier n'existe pas encore. Dans l'onglet <i>Actions</i> du dépôt, lance
        <i>Mise à jour vent et houle</i> et vérifie que l'exécution passe au vert : elle crée la branche
        <code>data</code>. Le dépôt doit être public.` : '');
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
  function drawArrow(ctx, x, y, dir, size, color) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate((dir + 180) * Math.PI / 180);
    ctx.scale(size / 20, size / 20);
    ctx.fillStyle = color;
    ctx.beginPath(); ctx.moveTo(0, -10); ctx.lineTo(6, 6); ctx.lineTo(0, 3); ctx.lineTo(-6, 6); ctx.closePath(); ctx.fill();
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
      const rowH = (a.bottom - a.top) / lanes.length, size = Math.min(15, rowH - 2, step * pxPerH - 1);
      lanes.forEach((lane, i) => {
        const y = a.top + rowH * (i + 0.5);
        for (let t = Math.ceil(x.min / H) * H; t <= x.max; t += H) {
          if (localHour(t) % step) continue;
          const r = nearest(lane.rows, t, lane.tolMs);
          if (r && r[lane.idx] != null) drawArrow(ctx, x.getPixelForValue(t), y, r[lane.idx], size, lane.color);
        }
      });
    },
  });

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
      o.fillStyle = css('--surface');
      o.fillRect(0, 0, overlay.width, overlay.height);
      const ph = Math.round(chart.chartArea.bottom * dpr) + 2;   // sans les dates de l'axe du temps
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
      <tr><th>Modèle</th><th>Note</th><th>2 j</th><th>Calée</th><th>Écart méd.${wind ? '<br>moy. / raf. kt' : '<br>Hs · Tp'}</th><th>Gros<br>ratés</th><th>Heures</th></tr>
      ${rows.map(({ m, all, d2 }) => `<tr>
        <td><span class="cell-name"><span class="sw" style="background:${slot(m.color)}"></span>${esc(m.label)}</span></td>
        <td class="grade">${all ? fix(all.note, 1) : '—'}</td><td>${d2 ? fix(d2.note, 1) : '—'}</td><td>${cal(all)}</td>
        <td>${gap(all)}</td><td>${all ? int(all.big_miss) + ' %' : '—'}</td><td>${int(all?.n ?? 0)}</td></tr>`).join('')}
    </table></div>`;
  }

  function rulesText(data, kind) {
    const r = data.scores.rules, k = r[kind], lead = int(data.scores.lead_h);
    const half = kind === 'wind' ? `${fix(k.half, 0)} kt` : `${int(k.half_rel * 100)} % de la bouée (au moins ${fix(k.half_min, 1)} m)`;
    return `Chaque heure vaut 1 si la prévision est exacte, 0,5 à ${half} d'écart et presque 0 au-delà du triple. ` +
      `Note sur 10 = moyenne de ces scores, après retrait des ${int(r.trim * 100)} % pires heures ` +
      `(un raté isolé ne la fait pas chuter). « Calée » : après correction de l'écart systématique ` +
      `(relevé ≈ coefficient × prévision). Gros raté : écart de plus de ${int(r.big_miss)} × ${half}. ` +
      `Heures notées : relevé ou prévision d'au moins ${kind === 'wind' ? `${int(k.min)} kt` : `${fix(k.min, 1)} m`}. ` +
      `Prévision disponible ${lead} h avant${kind === 'wave' ? ', au point de la bouée' : ''}.`;
  }

  function footer(data) {
    const st = data.status, gen = data.generated * 1000;
    const metar = Object.entries(st.wind_obs_source).filter(([, s]) => s === 'metar').map(([id]) => data.wind_stations[id].name);
    const errs = st.errors.length ? `<br><span class="warn">Erreurs : ${st.errors.map(esc).join(' ; ')}</span>` : '';
    const stale = [...data.wind_models.map(m => ['wind', m]), ...data.wave_models.map(m => ['wave', m])]
      .filter(([kind, m]) => (data.generated - (data.last_fetch?.[kind]?.[m.id] ?? 0)) > STALE_S)
      .map(([, m]) => m.label);
    const staleText = stale.length ? `<br><span class="warn">Prévisions périmées (pas de lecture réussie depuis plus de 6 h) : ${esc(stale.join(', '))}</span>` : '';
    document.getElementById('updated').textContent = `màj ${fmt.clock.format(gen)}`;
    document.getElementById('status').innerHTML =
      `Prévisions Open-Meteo · vent BOM${metar.length ? ` (METAR en repli pour ${esc(metar.join(', '))})` : ''} · ` +
      `houle Manly Hydraulics Laboratory / AODN · données générées ${fmt.time.format(gen)}${staleText}${errs}`;
  }

  return { H, MODES, fmt, localHour, css, esc, compass, fix, int, slot, store, start, modelsOf, spotsOf, homeSpot,
           chips, select, windowRange, timeAxis, markers, stickyYAxis, legendHtml, withAlpha, points, line, Y_AXIS_PX, ARROW_ROW_PX, arrowsPlugin, arrowAxis, baseOptions, nearest, meanSeries,
           notesTable, rulesText, footer };
})();
