(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const put = (id, value) => { $(id).textContent = value; };
  const format = (v, d = 0) => v.toLocaleString('en-US', {
    minimumFractionDigits: d, maximumFractionDigits: d,
  });
  const signed = v => (v < 0 ? '−' : v > 0 ? '+' : '') + format(Math.abs(v), 1);
  const clock = seconds => [Math.floor(seconds / 60), seconds % 60]
    .map(i => String(i).padStart(2, '0')).join(':');
  const data = JSON.parse($('study').textContent);
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  function svg(parent, tag, attrs) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    parent.append(node);
    return node;
  }

  // One publication schematic. A place can contain several ordered actions.
  const {route} = data;
  const steps = route.steps;
  const kinds = {pickup: 'Pickup', objective: 'Objective', turnin: 'Turn-in',
                 service: 'Training', grind: 'Grind'};
  const project = ([x, y]) => [x * 600 / route.width, y * 440 / route.height];
  const names = {
    '68,36': ['Starting post', 'top'],
    '60,44': ['Wolves', 'bottom'],
    '16,36': ['West post', 'top'],
    '8,36': ['Boars', 'bottom'],
    '32,58': ['Camp', 'top'],
    '60,14': ['Inn', 'right'],
    '40,72': ['Cave · grind', 'right'],
    '72,76': ['Journal', 'right'],
    '92,40': ['Pass', 'top'],
  };
  const places = new Map();
  const log = new Set(), logs = [];
  put('region', route.title);
  put('source', route.source);
  put('inputs', route.inputs);
  steps.forEach((step, i) => {
    const target = step.path.at(-1);
    const key = target.join(',');
    if (!places.has(key)) places.set(key, {point: target, visits: []});
    places.get(key).visits.push(i);
    $('jump').add(new Option((i + 1) + ' · ' + step.label, i));
    if (step.kind === 'pickup') log.add(step.task);
    if (step.kind === 'turnin') log.delete(step.task);
    logs.push(Array.from(log));
  });

  let selected = 0, timer = null;
  for (const [key, place] of places) {
    const [name, side] = names[key];
    const [x, y] = project(place.point);
    const button = el('button', 'place ' + side);
    button.style.left = x / 6 + '%';
    button.style.top = y / 4.04 + '%';
    button.title = name + ' · Decisions ' + place.visits.map(i => i + 1).join(', ');
    button.append(el('span', 'pin'), el('span', 'location', name));
    $('places').append(button);
    place.button = button;
    place.name = name;
    button.onclick = () => choose(place.next);
  }

  function drawLeg(step, state) {
    const ahead = state === 'ahead', active = state === 'current';
    const color = ahead ? '#75958d' : active ? '#bd5a30' : '#176956';
    const points = step.path.map(project);
    if (points.length < 3 && points[0].join() === points[1].join()) return;
    const group = svg($('paths'), 'g', {fill: color});
    // Sort each future edge before drawing it so a return trip never
    // paints over the dashed line in the opposite direction.
    if (ahead) {
      points.slice(1).forEach((end, i) => {
        const [start, finish] = [points[i], end].sort((a, b) => a[0]-b[0] || a[1]-b[1]);
        svg(group, 'line', {
          x1:start[0], y1:start[1], x2:finish[0], y2:finish[1],
          stroke:color, 'stroke-linecap':'round', 'stroke-width':2.6, 'stroke-dasharray':'6 6',
        });
      });
    } else svg(group, 'polyline', {
      points: points.join(' '), stroke: color, fill: 'none',
      'stroke-width': active ? 5.5 : 3.7,
      'stroke-linecap': 'round', 'stroke-linejoin': 'round',
    });
    for (const [x, y] of points.slice(1, -1)) {
      svg(group, 'circle', {cx: x, cy: y, r: active ? 4.9 : 4, stroke: '#f5f7ef', 'stroke-width': 1.4});
    }
    if (!active) return;
    if (timer !== null && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const dot = svg(group, 'circle', {r:6.2, fill:'#193a38', stroke:'white', 'stroke-width':2});
      const motion = svg(dot, 'animateMotion', {
        begin:'indefinite', dur:(1 / Number($('speed').value)) + 's',
        path:'M' + points.join(' L'), fill:'freeze',
      });
      if (motion.beginElement) motion.beginElement();
      else dot.remove();
    }
    // The arrow follows the longest visible segment, including return trips.
    let length = 0, arrow = '';
    points.slice(1).forEach(([x, y], i) => {
      const [a, b] = points[i];
      const span = Math.hypot(x-a, y-b);
      if (span > length) {
        length = span;
        arrow = 'translate(' + (x+a)/2 + ' ' + (y+b)/2 + ') rotate(' +
          (Math.atan2(y-b, x-a) * 180 / Math.PI) + ')';
      }
    });
    if (length > 30) svg(group, 'path', {
      d: 'M-6 -8 8 0 -6 8Z', transform: arrow,
    });
  }

  function show(index) {
    selected = index;
    const step = steps[index], position = index + 1;
    $('paths').replaceChildren();
    for (let i = steps.length - 1; i > index; i--) drawLeg(steps[i], 'ahead');
    for (let i = 0; i < index; i++) drawLeg(steps[i], 'past');
    drawLeg(step, 'current');
    for (const place of places.values()) {
      const {button, visits, name} = place;
      const current = visits.includes(index), next = visits.find(i => i > index);
      const shown = visits.filter(i => i <= index).at(-1) ?? visits[0];
      place.next = current ? next ?? visits[0] : shown;
      button.firstChild.textContent = String(shown + 1);
      button.dataset.visited = String(index >= visits[0]);
      button.setAttribute('aria-current', current);
      button.setAttribute('aria-label', name + '. Show decision ' + (place.next + 1) + '. ' + steps[place.next].label);
    }
    put('stepNumber', 'Decision ' + position + ' / ' + steps.length);
    put('kind', kinds[step.kind]);
    put('label', step.label);
    put('detail', step.detail);
    const before = steps[index-1] ?? {xp:0, seconds:0};
    const changes = [clock(step.seconds - before.seconds) + ' this step'];
    if (step.fights) changes.push(step.fights + (step.fights === 1 ? ' fight' : ' fights'));
    if (step.xp > before.xp) changes.push('+' + format(step.xp-before.xp) + ' XP');
    put('increment', changes.join(' · '));
    put('elapsed', clock(step.seconds));
    put('level', step.level);
    put('xp', format(step.xp));
    put('tasks', logs[index].join(' · ') || 'No open tasks');
    put('scrubText', position + ' / ' + steps.length);
    $('scrub').value = position;
    $('scrub').setAttribute('aria-valuetext', 'Decision ' + position + ', ' + step.label);
    $('jump').value = index;
    $('restart').disabled = $('back').disabled = index === 0;
    $('next').disabled = position === steps.length;
    if (position === steps.length) pause();
  }

  function pause() {
    clearInterval(timer);
    timer = null;
    $('paths').querySelector('animateMotion')?.parentNode.remove();
    put('play', selected === steps.length - 1 ? 'Replay' : 'Play');
  }
  function play() {
    if (selected === steps.length - 1) show(0);
    put('play', 'Pause');
    timer = setInterval(() => show(selected + 1), 3200 / Number($('speed').value));
    show(selected);
  }
  function choose(i) {
    show(i);
    pause();
  }
  $('jump').onchange = e => choose(Number(e.target.value));
  $('scrub').oninput = e => choose(Number(e.target.value) - 1);
  $('restart').onclick = () => choose(0);
  $('back').onclick = () => choose(selected - 1);
  $('next').onclick = () => choose(selected + 1);
  $('play').onclick = () => timer === null ? play() : pause();
  $('speed').onchange = () => {
    if (timer !== null) { pause(); play(); }
  };
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
  // Open on the first hunt with both an active leg and a visible return.
  show(1);

  // Conditional expectation after k kills. Dynamic programming also handles p = 1.
  function sharedKills(k, m, p) {
    const mass = Array(k + 1).fill(0);
    mass[0] = 1;
    for (let trial = 1; trial <= k; trial++) {
      for (let j = trial; j >= 0; j--) {
        mass[j] = mass[j] * (1 - p) + (j ? mass[j-1] * p : 0);
      }
    }
    return k + mass.reduce((sum, prob, j) => sum + prob * Math.max(0, m-j), 0) / p;
  }
  function calculate() {
    const k = +$('kills').value, m = +$('pelts').value, p = +$('drop').value / 100;
    const extra = $('errand').checked;
    put('killsOut', k);
    put('peltsOut', m);
    put('dropOut', format(100 * p) + '%');
    const solo = k + m / p, joint = sharedKills(k, m, p);
    const tours = extra ? 3 : 2, errand = extra ? 45 : 0;
    const seconds = (count, trips) => count * 15 + trips * 120 + errand;
    const before = seconds(solo, tours), after = seconds(joint, 1);
    put('savings', format((before - after) / 60, 2) + ' min');
    put('shared', 'Expected fights fall from ' + format(solo, 2) + ' to ' + format(joint, 2) +
        '. The combined visit also saves ' + (extra ? 'two round trips.' : 'one round trip.'));
    $('bars').replaceChildren();
    function bar(name, count, trips) {
      const title = el('div', 'row');
      title.append(el('span', '', name), el('strong', '', format(seconds(count, trips)/60, 2) + ' min'));
      const track = el('div', 'stack');
      for (const [cls, value] of [['green', count*15], ['blue', trips*120], ['orange', errand]]) {
        const portion = el('span', cls);
        portion.style.width = (100 * value / before) + '%';
        track.append(portion);
      }
      $('bars').append(title, track);
    }
    bar('Separate visits', solo, tours);
    bar('Combined visit', joint, 1);
  }
  for (const id of ['kills', 'pelts', 'drop', 'errand']) $(id).oninput = calculate;
  $('reset').onclick = () => {
    for (const id of ['kills', 'pelts', 'drop']) $(id).value = $(id).defaultValue;
    $('errand').checked = true;
    calculate();
  };
  calculate();

  // Each column comes from a matched benchmark. Keep policy order stable.
  const policies = data.strategies;
  let picked = 'original';
  const policyButtons = policies.map(policy => {
    const button = el('button', 'policyrow');
    const track = el('span', 'track');
    track.append(el('i'));
    button.append(el('span', '', policy.name), track, el('strong'));
    button.onclick = () => { picked = policy.id; comparison(); };
    $('policyRows').append(button);
    return button;
  });
  function comparison() {
    const world = $('assumptions').value, metric = $('metric').value;
    const unit = {grind:'kills', turns:'quests', xph:'XP/h'}[metric] || 'min';
    const high = Math.max(...policies.map(p => p[world][metric]));
    put('units', {grind:'Mean kills', turns:'Mean turn-ins', xph:'Mean XP / hour'}[metric] || 'Minutes');
    policies.forEach((p, i) => {
      const button = policyButtons[i];
      const v = p[world][metric];
      const label = format(v, metric === 'xph' ? 0 : 1);
      button.setAttribute('aria-pressed', p.id === picked);
      button.setAttribute('aria-label', p.name + ', ' + label + ' ' + unit);
      button.querySelector('i').style.width = 100 * v / high + '%';
      button.lastChild.textContent = label;
    });
    const active = policies.find(p => p.id === picked);
    const results = active[world];
    const ref = policies.find(p => p.id === (picked === 'manual' ? 'original' : 'manual'));
    const difference = results[metric] - ref[world][metric];
    const descriptions = {
      manual:'Original authored sequence.',
      nearest:'Prefers nearby objectives.',
      greedy:'Prioritizes estimated XP per minute.',
      original:'An earlier optimized route retained for comparison.',
      new:'A new search without the earlier action order.',
      mean:'Selected for low average time across sampled worlds.',
      p90:'Selected for a low 90th percentile across sampled worlds.',
      cvar90:'Selected for a low average time in the slowest tenth.',
    };
    put('policyName', active.name);
    put('policyComparison', descriptions[picked] + ' ' + $('metric').selectedOptions[0].textContent + ' differs by ' +
        signed(difference) + ' ' + unit + ' from “' + ref.name + '” under the same assumptions.');
    $('policyStats').replaceChildren();
    for (const [key, val] of [
      ['Mean time', format(results.mean, 1) + ' min'],
      ['Mean SE', format(results.se, 2) + ' min'],
      ['XP per hour', format(results.xph)],
      ['Mean turn-ins', format(results.turns, 1)],
      ['Mean grind kills', format(results.grind, 1)],
      ['Mean travel', format(results.travel, 1) + ' min'],
      ['Any failed action', format(100*results.failureRate, 1) + '%'],
    ]) {
      const line = el('div');
      line.append(el('dt', '', key), el('dd', '', val));
      $('policyStats').append(line);
    }
    const design = world === 'fixed'
      ? 'Fixed parameters, 1,024 simulated runs per policy. Gameplay events still vary.'
      : 'Varying parameters, 200 simulated worlds with five runs per world. Standard errors group runs within worlds.';
    put('settingNote', design + ' SE measures simulation uncertainty in the mean. Bars start at zero and rescale for each view.');
  }
  $('metric').onchange = $('assumptions').onchange = comparison;
  comparison();

  // Width is categorical. The horizontal spacing does not express a ratio.
  function sweep() {
    const rows = data.sweeps[$('horizon').value], metric = $('measure').value;
    const means = metric === 'mean';
    const spread = r => means ? r.se : 0;
    const min = means ? Math.min(...rows.map(r => r.mean - r.se)) : 0;
    const max = Math.max(...rows.map(r => r[metric] + spread(r)));
    const interval = (max-min)/4;
    const power = Math.pow(10, Math.floor(Math.log10(interval)));
    const step = Math.ceil(interval/power) * power;
    const low = Math.floor(min/step) * step, high = Math.ceil(max/step) * step;
    const x = i => 100*(i+0.5)/rows.length;
    const y = v => 100*(high-v)/(high-low);
    const box = $('sweep');
    box.replaceChildren();
    const plot = svg(box, 'svg', {'aria-hidden':true});
    for (let j=0; j <= Math.round((high-low)/step); j++) {
      const val = low + j * step;
      const top = y(val) + '%';
      svg(plot, 'line', {x1:'0%', y1:top, x2:'100%', y2:top, stroke:'#d4dcd1'});
      const axis = val >= 1000000 ? format(val/1000000,1)+'M'
        : val >= 1000 ? format(val/1000,val%1000 ? 1 : 0)+'k' : format(val,step < 1 ? 1 : 0);
      const tick = el('span', 'tick', axis);
      tick.style.top = top;
      box.append(tick);
    }
    const readout = $('width');
    readout.max = rows.length - 1;
    const buttons = rows.map((r, i) => {
      const left = x(i) + '%';
      const top = y(r[metric]) + '%';
      if (i > 0) svg(plot, 'line', {
        x1:x(i-1)+'%', y1:y(rows[i-1][metric])+'%', x2:left, y2:top,
        stroke:'#78a796', 'stroke-width':2,
      });
      if (means) {
        const l = y(r.mean-r.se)+'%', h = y(r.mean+r.se)+'%';
        svg(plot,'line',{x1:left,y1:l,x2:left,y2:h,stroke:'#193a38','stroke-width':1.5});
        for (const edge of [l,h]) svg(plot, 'line', {
          x1:(x(i)-1)+'%',x2:(x(i)+1)+'%',y1:edge,y2:edge,stroke:'#193a38',
        });
      }
      const mark = el('button', 'point');
      const label = el('span', 'pointlabel', r.width >= 1000 ? r.width/1000 + 'k' : r.width);
      label.style.left = mark.style.left = left;
      mark.style.top = top;
      mark.title = 'Width ' + r.width + ' · ' + $('measure').selectedOptions[0].textContent +
                   ' · ' + format(r[metric],Number.isInteger(r[metric]) ? 0 : 2);
      mark.setAttribute('aria-label',mark.title);
      mark.onclick = () => { readout.value = i; inspect(); };
      box.append(label,mark);
      return {mark, label};
    });
    function inspect() {
      const index = +readout.value, row = rows[index];
      put('widthOut',format(row.width));
      readout.setAttribute('aria-valuetext','Width ' + row.width);
      buttons.forEach(({mark,label}, i) => {
        mark.setAttribute('aria-pressed', i === index);
        label.classList.toggle('highlight',i === index);
      });
      $('searchStats').replaceChildren();
      for (const [label,val] of [
        ['Mean route time',format(row.mean,2) + ' min'],
        ['Mean SE',format(row.se,2) + ' min'],
        ['Expanded states',format(row.states)],
        ['Proposals',format(row.proposals)],
        ['Wall time',format(row.wallSeconds,2) + ' s'],
        ['Peak memory',format(row.peakMiB,1) + ' MiB'],
      ]) {
        const line = el('div');
        line.append(el('dt','',label),el('dd','',val));
        $('searchStats').append(line);
      }
    }
    readout.oninput = inspect;
    put('sweepKey','Beam width, shown as equally spaced settings. ' +
        (means ? 'Vertical marks span one standard error on each side of the mean. Lower is faster.' :
         'Each point shows the resources used by one search.'));
    inspect();
  }
  $('measure').onchange = $('horizon').onchange = sweep;
  sweep();

  // The observed milestones come from a different, earlier study than the map.
  let levelIndex = data.progression.length - 1;
  const choices = data.progression.map((row, i) => {
    const button = el('button', '', 'Lv ' + row.level);
    button.onclick = () => { levelIndex = i; progression(); };
    $('levelChoices').append(button);
    return button;
  });
  function progression() {
    const rows = data.progression.map(row =>
      $('forecast').value === 'fixed' ? {...row, ...row.fixed} : row);
    const chart = $('levels');
    chart.replaceChildren();
    const limit = 10 * Math.ceil(Math.max(...data.progression.map(r => r.p95)) / 10);
    const x = i => 46 + i * 350 / (rows.length - 1), y = v => 208 - 190 * v / limit;
    const path = metric => rows.map((row, i) => x(i) + ',' + y(row[metric]));
    const label = (x, y, text, anchor = 'end') => {
      svg(chart, 'text', {x, y, 'text-anchor':anchor, fill:'#506361', 'font-size':13}).textContent = text;
    };
    for (let tick = 0; tick <= limit; tick += 10) {
      svg(chart, 'path', {d:'M40 ' + y(tick) + ' H404', stroke:'#d4dcd1'});
      label(30, y(tick)+4, tick);
    }
    svg(chart, 'polygon', {points:path('p05').concat(path('p95').reverse()).join(' '), fill:'#b9dfce'});
    svg(chart, 'polyline', {points:path('median').join(' '), stroke:'#176956', 'stroke-width':3, fill:'none'});
    svg(chart, 'path', {d:'M' + x(levelIndex) + ' 14 V208', stroke:'#5e7772', 'stroke-dasharray':'4 4'});
    rows.forEach((row, i) => {
      choices[i].setAttribute('aria-pressed', i === levelIndex);
      svg(chart, 'circle', {cx:x(i), cy:y(row.observed), r:i === levelIndex ? 7 : 5,
        stroke:'white', 'stroke-width':1.5, fill:'#bd5a30'});
      label(x(i), 232, 'Lv ' + row.level, 'middle');
    });
    const r = rows[levelIndex];
    put('residual', 'Level ' + r.level + ' took ' + format(r.observed, 1) +
        ' min. The predicted median was ' + format(r.median, 1) + ' min (' +
        format(r.p05, 1) + '–' + format(r.p95, 1) + '). The observed difference was ' +
        signed(r.observed - r.median) + ' min.');
  }
  $('forecast').onchange = progression;
  progression();

  const extent = Math.max(...data.sensitivity.flatMap(s => [Math.abs(s.low), Math.abs(s.high)]));
  const at = v => 50 * (1 + v / extent);
  for (const {name, delta, low, high} of data.sensitivity) {
    const line = el('div', 'row');
    line.append(el('span', '', name), el('strong', '', signed(delta) + ' min'));
    const effect = el('div', 'effect');
    const bar = el('i', delta >= 0 ? 'orange' : 'green');
    const whisker = el('span', 'whisker');
    const origin = el('span', 'origin');
    origin.style.left = '50%';
    bar.style.left = Math.min(50, at(delta)) + '%';
    bar.style.width = Math.abs(at(delta) - 50) + '%';
    whisker.style.left = at(low) + '%';
    whisker.style.width = (at(high) - at(low)) + '%';
    effect.title = '95% interval from ' + signed(low) + ' to ' + signed(high) + ' minutes';
    effect.setAttribute('role', 'img');
    effect.setAttribute('aria-label', effect.title);
    effect.append(bar, origin, whisker);
    $('stress').append(line, effect);
  }
})();
