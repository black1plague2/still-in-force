/* Still in Force. Plain script, no libraries. All server text goes in with textContent. */
(() => {
  'use strict';

  const $ = (s) => document.querySelector(s);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const put = (parent, ...kids) => { parent.append(...kids.filter(Boolean)); return parent; };

  // ---- days ----
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const DAY = 86400000;
  const ms = (iso) => { const [y, m, d] = iso.split('-').map(Number); return Date.UTC(y, m - 1, d); };
  const iso = (t) => new Date(t).toISOString().slice(0, 10);
  const say = (s) => { const [y, m, d] = s.split('-').map(Number); return `${d} ${MONTHS[m - 1]} ${y}`; };
  const sayShort = (s) => { const [y, m] = s.split('-').map(Number); return `${MONTHS[m - 1].slice(0, 3)} ${y}`; };
  const made = (y, m, d) => {
    const t = Date.UTC(y, m - 1, d), back = new Date(t);
    return y >= 1900 && back.getUTCFullYear() === y && back.getUTCMonth() === m - 1 && back.getUTCDate() === d ? iso(t) : null;
  };
  const monthOf = (word) => {
    const w = word.toLowerCase().replace('.', '');
    const i = MONTHS.findIndex((m) => w.length >= 3 && m.toLowerCase().startsWith(w));
    return i < 0 ? 0 : i + 1;
  };
  function readDay(text) {
    const s = text.trim().replace(/,/g, ' ').replace(/\s+/g, ' ');
    let m;
    if ((m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/))) return made(+m[1], +m[2], +m[3]);
    if ((m = s.match(/^(\d{1,2})[/. -](\d{1,2})[/. -](\d{4})$/))) return made(+m[3], +m[2], +m[1]);
    if ((m = s.match(/^(\d{1,2})(?:st|nd|rd|th)? ([a-z.]+) (\d{4})$/i))) return made(+m[3], monthOf(m[2]), +m[1]);
    if ((m = s.match(/^([a-z.]+) (\d{1,2})(?:st|nd|rd|th)? (\d{4})$/i))) return made(+m[3], monthOf(m[1]), +m[2]);
    if ((m = s.match(/^([a-z.]+) (\d{4})$/i))) return made(+m[2], monthOf(m[1]), 1);
    if ((m = s.match(/^(\d{4})$/))) return made(+m[1], 1, 1);
    return null;
  }

  // ---- what the page knows ----
  const here = new URLSearchParams(location.search);
  const S = {
    info: null, today: iso(Date.now()), q: '', on: null, papers: '', rehearse: here.get('rehearse') || '',
    view: 'first', seq: 0, ctrl: null, cache: new Map(), segs: new Map(), res: null, kept: null,
    rail: { key: '', min: 0, max: 0, steps: [], missing: [], events: [] },
    lastSign: '', paperSign: '', confirmT: 0, askT: 0, sayT: 0, drag: false, peek: null, job: null, pollT: 0,
    secT: 0, patT: 0, pat: null, waitSeq: 0, marking: new WeakMap(), own: null, counts: '', booted: false, addrSeq: 0,
    wanted: false, wantSeq: 0, wantAll: false, inside: false, gone: false,
  };
  const $q = $('#q'), $on = $('#on'), $track = $('#track'), $in = $('#track-in'), $answer = $('#answer'), $papers = $('#papers');

  const grow = () => { $q.style.height = 'auto'; $q.style.height = Math.max(46, $q.scrollHeight) + 'px'; };
  const setQ = (text) => { $q.value = text; grow(); };
  const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const all = (sel, fn) => document.querySelectorAll(sel).forEach(fn);

  const api = (path, params = {}) => {
    const u = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v) u.set(k, v);
    if (S.rehearse) u.set('rehearse', S.rehearse);
    const tail = u.toString();
    return path + (tail ? '?' + tail : '');
  };
  const pageSrc = (doc, page, w = 1200) => `/page/${encodeURIComponent(doc)}/${page}.jpg?w=${w}` + (S.papers ? '&papers=' + encodeURIComponent(S.papers) : '');
  const cacheKey = (q, on) => `${S.papers}|${q.toLowerCase()}|${on}`;
  const railKey = (q) => `${S.papers}|${q.toLowerCase()}`;

  // ---- the address ----
  function writeURL(push) {
    if (!S.booted) return;
    const u = new URLSearchParams();
    if (S.wanted) u.set('view', 'wanted');
    else {
      if (S.view === 'answer' && S.q) u.set('q', S.q);
      if (S.on && S.on !== S.today) u.set('on', S.on);
    }
    if (S.papers) u.set('papers', S.papers);
    if (S.rehearse) u.set('rehearse', S.rehearse);
    const next = location.pathname + (u.toString() ? '?' + u : '');
    if (next === location.pathname + location.search) return;
    history[push ? 'pushState' : 'replaceState'](null, '', next);
  }

  // ---- stamps ----
  function stamp(main, sub, kind = '') {
    const s = el('div', 'stamp ' + kind);
    put(s, el('span', '', main), sub ? el('small', '', sub) : null);
    return s;
  }
  function stampFor(res) {
    const k = res.stamp && res.stamp.kind;
    if (res.status === 'chain_incomplete') return stamp('Chain incomplete', 'An order is missing', 'is-red is-broken');
    if (res.status === 'not_in_papers') return stamp('Not in these papers', '', 'is-broken');
    if (res.status === 'undated') return stamp('Date not known', '', 'is-red is-broken');
    if (res.status === 'unreadable') return stamp('Could not be read', '', 'is-red is-broken');
    if (k === 'in_force') return stamp('Still in force', 'As on ' + say(res.on));
    if (k === 'changed_in_part') return stamp('Changed in part', 'Still in force on ' + say(res.on), 'is-round');
    if (k === 'in_force_then') return stamp('In force on that day', 'Replaced on ' + say(res.stamp.until));
    if (k === 'replaced') return stamp('Replaced', res.stamp.on ? 'On ' + say(res.stamp.on) : '', 'is-red');
    if (k === 'not_sure') return stamp('Not certain', 'Check the later order', 'is-unsure');
    return null;
  }
  function partNote(day) {      // a later change to a part of the order, said under the stamp
    const p = el('p', 'partnote', `A part of this order was changed on ${say(day)}.`);
    if (day <= S.today) {
      const go = el('button', 'btn btn-plain', 'Go to that day');
      go.type = 'button';
      go.addEventListener('click', () => setDay(day));
      put(p, ' ', go);
    }
    return p;
  }
  const wantedLink = (text, hit) => {      // hit: the day of the missing order that stopped this question
    const a = el('a', 'btn btn-plain want-go', text);
    a.href = api('/', { view: 'wanted', papers: S.papers });
    a.addEventListener('click', (e) => { S.wantHit = hit || ''; toWanted(e); });
    return a;
  };
  const handLabel = () => el('p', 'hand', 'Written by hand. Patram has not read this yet.');
  const bare = (n) => String(n || '').replace(/^(?:F\.? ?)?No\.? ?(?=\S)/i, '');       // "No." is already printed in front of it
  const numberOf = (n) => (n && !/^even number$/i.test(n) ? bare(n) : '');
  const citeText = (c) => `Order No. ${bare(c.number)} dated ${say(c.dated)}, page ${c.page}.` + (c.starts ? ` In effect from ${say(c.starts)}.` : '');

  // ---- the left sheet ----
  function block(markText, ...kids) {
    const b = el('div', 'block');
    put(b, markText ? el('p', 'mark', markText) : null, ...kids);
    return b;
  }
  function questionList(title, list) {
    const box = el('div', 'tryme');
    const ol = el('ol', 'qlist');
    list.forEach((text, i) => {
      const li = el('li'), b = el('button', '', text);
      b.type = 'button';
      b.addEventListener('click', () => { setQ(text); submit(); });
      put(ol, put(li, el('span', 'n', (i + 1) + '.'), b));
    });
    return put(box, el('h3', '', title), ol);
  }

  function renderIntro() {
    const intro = el('div', 'intro');
    put(intro, el('h2', '', 'What did the rule say on that day?'),
      el('p', '', 'Government orders keep changing each other. Ask a question and pick a day. You get the rule it finds for that day, the page it comes from, and the orders that changed it. If an order in between is missing, it can tell you which one. It makes mistakes, so read the page before you rely on an answer.'));
    const kids = [block('Note', intro)];
    if (S.papers) put(intro, el('p', 'own-open', 'Your own papers are open. Write a question about them and pick a day.'));
    else if (S.info && S.info.questions.length) kids.push(block('Try', questionList('Questions to try', S.info.questions)));
    $answer.className = '';
    $answer.replaceChildren(...kids);
  }

  function renderAnswer(res, fresh, before) {
    const kids = [], on = say(res.on);
    const shown = $answer.querySelector('.answer');
    if (!fresh && res.status === 'answered' && shown && !$answer.querySelector('.refuse')) {
      const k = res.stamp && res.stamp.kind, small = $answer.querySelector('.stamp small');
      all('#answer .asking, #answer .asking-wake', (n) => n.remove());
      $answer.className = '';
      $answer.querySelector('.when').textContent = 'The rule on ' + on;
      if (small && k === 'in_force') small.textContent = 'As on ' + on;
      if (small && k === 'changed_in_part') small.textContent = 'Still in force on ' + on;
      return;
    }
    const st = stampFor(res);
    if (st && fresh) st.classList.add('thud');
    const row = st ? put(el('div', 'stamp-row'), st) : null;
    const label = res.stand_in ? handLabel() : null;

    if (res.status === 'answered') {
      const a = el('p', 'answer' + (res.stamp && res.stamp.kind === 'replaced' ? ' is-struck' : ''), res.answer);
      const extra = res.stamp && res.stamp.kind === 'replaced' ? el('p', 'why', 'This order was replaced before that day, so this may not be the rule that applied.') : null;
      const warn = res.warnings.length ? el('ul', 'warn') : null;
      res.warnings.forEach((w) => put(warn, el('li', '', w)));
      const was = fresh && before && before !== res.answer && !calm() ? el('p', 'was', before) : null;
      if (was) { was.setAttribute('aria-hidden', 'true'); setTimeout(() => was.remove(), 800); }
      const part = res.stamp && res.stamp.part_changed_on ? partNote(res.stamp.part_changed_on) : null;
      const unsure = res.stamp && res.stamp.kind === 'not_sure' ? el('p', 'why', 'A later order may have ended this one, and that could not be made certain. The later order is shown beside this answer. Read it before you rely on this.') : null;
      kids.push(block('Rule', el('p', 'when', 'The rule on ' + on), was, a, row, part, extra, unsure, el('p', 'cite', citeText(res.source)), label, warn));
    } else if (res.status === 'chain_incomplete') {
      const m = res.missing[0] || {}, num = numberOf(m.number);
      const namer = m.cited_in && res.chain.find((c) => c.doc === m.cited_in.doc);
      const why = el('p', 'why');
      put(why, 'An order dated ', el('b', '', m.dated ? say(m.dated) : 'an unknown day'), num ? ', No. ' : '', num ? el('b', '', num) : '',
        ' is missing from these papers. ',
        namer ? `The order of ${say(namer.dated)} names it on page ${m.cited_in.page}. ` : '',
        'It may have changed the rule, so no answer is given.');
      let last = null;
      if (res.last_known) {
        last = el('div', 'last');
        put(last, el('h3', '', 'Last rule we can prove'), el('p', 'proved', res.last_known.answer), el('p', 'cite', citeText(res.last_known)),
          el('p', 'nb', `This is not the answer. We cannot prove it still applied on ${on}.`));
      }
      kids.push(block('Refused', el('p', 'when', 'The rule on ' + on), el('h2', 'refuse', `We cannot say what applied on ${on}.`), row, why,
        put(el('p', 'want-ask'), wantedLink('See every missing order', m.dated)), last, label));
    } else if (res.status === 'not_in_papers') {
      kids.push(block('Refused', el('p', 'when', 'The rule on ' + on), el('h2', 'refuse', 'These papers do not answer this.'), row,
        el('p', 'why', `No answer to this was found in these papers for ${on}. Try another day or another question.`), label));
    } else if (res.status === 'not_connected') {
      const text = res.stand_in
        ? (S.pat && S.pat.state === 'ready' ? 'Patram has not read the main file yet' : 'Patram is not connected yet') + ', so only a few questions written by hand can be answered. Your question is not one of them.'
        : 'This app is showing answers that Patram gave earlier. A new question needs Patram running, and it is not running now.';
      kids.push(block('Note', el('h2', 'refuse', 'No answer for this question yet.'), el('p', 'why', text), label));
      if (res.suggestions.length) kids.push(block('Try', questionList(res.near ? 'Saved questions close to yours' : 'Saved questions', res.suggestions)));
    } else {
      const warn = el('ul', 'warn');
      (res.warnings.length ? res.warnings : ['Patram gave a reply that could not be checked against a page.']).forEach((w) => put(warn, el('li', '', w)));
      kids.push(block('Refused', el('p', 'when', 'The rule on ' + on), el('h2', 'refuse', res.status === 'undated' ? 'We found a page, but not its date.' : 'No answer that can be checked.'), row, warn, label));
    }
    const chain = renderChain(res);
    if (chain) kids.push(chain);
    $answer.className = '';
    $answer.replaceChildren(...kids);
  }

  function nowLine(rule, word, sub, red) {
    const box = $('#now');
    box.hidden = !rule;
    box.classList.toggle('is-red', !!red);
    $('#now-rule').textContent = rule || '';
    $('#now-stamp').textContent = word || '';
    $('#now-sub').textContent = sub || '';
  }
  function nowFor(res) {
    const k = res.stamp && res.stamp.kind, m = res.missing[0];
    if (res.status === 'answered') {
      if (k === 'in_force') return nowLine(res.answer, 'Still in force', 'as on ' + say(res.on));
      if (k === 'changed_in_part') return nowLine(res.answer, 'Changed in part', 'as on ' + say(res.on));
      if (k === 'in_force_then') return nowLine(res.answer, 'In force that day', 'replaced on ' + say(res.stamp.until));
      if (k === 'not_sure') return nowLine(res.answer, 'Not certain', 'check the later order', true);
      return nowLine(res.answer, 'Replaced', res.stamp.on ? 'on ' + say(res.stamp.on) : '', true);
    }
    if (res.status === 'chain_incomplete') return nowLine('No answer can be proved', 'Chain incomplete', m ? `order of ${say(m.dated)} is missing` : '', true);
    if (res.status === 'not_in_papers') return nowLine('No answer in these papers', 'Not in these papers', 'on ' + say(res.on), true);
    if (res.status === 'not_connected') return nowLine('No answer for this question yet', 'Not connected', '', true);
    if (res.status === 'undated') return nowLine('We found a page, but not its date', 'Date not known', '', true);
    return nowLine('No answer that can be checked', 'Could not be read', '', true);
  }

  function wakeLine() {      // said in the answer area too, not only on the cover
    const n = $answer.querySelector('.asking-wake'), p = S.pat;
    if (!n) return;
    const text = p && p.state === 'waking'
      ? 'Patram is waking up' + (typeof p.minutes === 'number' ? `, about ${p.minutes} ${p.minutes === 1 ? 'minute' : 'minutes'}.` : '.') + ' Your question is waiting.'
      : '';
    if (n.textContent !== text) n.textContent = text;
  }
  function stopAsking() { clearTimeout(S.askT); clearInterval(S.secT); }
  function showAsking() {
    stopAsking();
    const t0 = Date.now();
    S.askT = setTimeout(() => {
      if (!$answer.querySelector('.asking')) {
        $answer.classList.add('is-asking');
        const line = el('p', 'asking', `Looking through the orders for ${say(S.on)}`);
        put(line, el('span', 'secs'));
        $answer.prepend(line, el('p', 'asking-wake'));
      }
      wakeLine();
    }, 220);
    S.secT = setInterval(() => {
      const n = Math.floor((Date.now() - t0) / 1000), s = $answer.querySelector('.secs');
      if (s && n >= 3) s.textContent = `. ${n} seconds so far`;
    }, 1000);
    if (!S.patT) S.patT = setTimeout(() => { S.patT = 0; if (S.waitSeq) patram(); }, 1500);
  }

  function showFailed(detail) {
    stopAsking();
    S.res = null; S.lastSign = 'failed';
    nowLine('The answer did not arrive', 'No reply', 'try again', true);
    const again = el('button', 'btn btn-ink', 'Try again');
    again.type = 'button';
    again.addEventListener('click', () => want());
    $answer.className = '';
    $answer.replaceChildren(block('No reply', el('h2', 'refuse', 'The answer did not arrive.'),
      el('p', 'why', detail || 'The server did not reply. Your question is still here, so you can try again.'),
      put(el('div', 'own-actions'), again)));
    S.paperSign = 'failed';
    $papers.replaceChildren(el('p', 'nothing', 'No page to show until the answer arrives.'));
    speak('The answer did not arrive. Your question is still here. You can try again.');
    drawRail();
  }

  // ---- how the orders changed it ----
  const VERB = { replace: 'Replaced', withdraw: 'Withdrew', amend: 'Changed', clarify: 'Explained', extend: 'Extended' };
  function didLine(d) {
    const p = el('p', 'did' + (d.verified ? '' : ' is-broken'));
    const verb = VERB[d.action] || 'Refers to';
    const para = d.paragraph ? ` paragraph ${d.paragraph} of` : '';
    const num = numberOf(d.to_number);
    const target = d.to_dated
      ? (d.in_papers ? `the order of ${say(d.to_dated)}` : `an order of ${say(d.to_dated)}` + (num ? `, No. ${num}` : ''))
      : 'an earlier order';
    put(p, `${verb}${para} ${target}.`);
    if (!d.verified) put(p, el('span', 'reason', 'Link not checked. ' + (d.reason || 'It could not be confirmed.')));
    return p;
  }
  function renderChain(res) {
    const R = S.rail;
    if (!R.steps.length) return null;
    const rows = [...R.steps.map((s) => ({ at: s.at, step: s })), ...R.missing.map((m) => ({ at: m.at, miss: m }))].sort((a, b) => a.at - b.at);
    const ol = el('ol', 'steps');
    for (const r of rows) {
      if (r.miss) {
        const li = el('li', 'step is-missing is-broken is-unsure');
        const num = numberOf(r.miss.number);
        put(li, el('span', 'no', '?'), el('p', 'head', say(iso(r.miss.at)) + (num ? ' ' : '')), el('p', 'state', 'Named by another order, but not in these papers. What it changed cannot be checked.'));
        if (num) put(li.querySelector('.head'), el('span', '', 'No. ' + num));
        put(ol, li);
        continue;
      }
      const c = r.step.c, state = r.step.state;
      const hereNow = c.answer_here && res.status === 'answered';
      const li = el('li', `step is-${state}` + (hereNow ? ' is-here' : ''));
      const head = el('p', 'head', say(c.dated) + ' ');
      put(head, el('span', '', 'No. ' + bare(c.number)));
      let words = { stands: 'In force on this day.', replaced: 'Replaced before this day.', unsure: 'Not certain. Another order may have replaced it before this day.', not_yet: 'Not yet in effect on this day.', past: 'In effect before this day.' }[state] || '';
      if (hereNow) words += ' The answer comes from this order.';
      else if (c.answer_here && res.last_known) words += ' The last rule we can prove comes from this order.';
      else if (c.answer_here && res.status === 'chain_incomplete') words += ' This order names the missing one.';
      put(li, el('span', 'no', String(r.step.n)), head, el('p', 'state', words));
      if (c.starts) put(li, el('p', 'did', `In effect from ${say(c.starts)}.`));
      c.did.forEach((d) => put(li, didLine(d)));
      const go = el('button', 'btn btn-plain goto', 'Go to this day');
      go.type = 'button';
      go.setAttribute('aria-label', `Go to ${say(iso(r.step.jump))}`);
      go.addEventListener('click', () => setDay(iso(Math.min(r.step.jump, ms(S.today)))));
      put(li, go);
      put(ol, li);
    }
    const box = el('div', 'chain');
    put(box, el('h3', '', 'How the orders changed each other'), ol,
      res.hidden ? el('p', 'more', `${res.hidden} more ${res.hidden === 1 ? 'order is' : 'orders are'} joined to these and not shown.`) : null);
    return block('Orders', box);
  }

  // ---- the pages ----
  function torn(seed) {
    let s = seed;
    const r = () => ((s = (s * 9301 + 49297) % 233280) / 233280);
    const top = [], bottom = [];
    for (let x = 0; x <= 100; x += 2.5) {
      top.push(`${x}% ${(r() * 4.5).toFixed(1)}px`);
      bottom.push(`${100 - x}% calc(100% - ${(r() * 4.5).toFixed(1)}px)`);
    }
    return `polygon(${top.concat(bottom).join(',')})`;
  }
  function piece(card, kind, label, stampNode, over) {
    const fig = el('figure', 'piece is-' + kind);
    const cap = el('figcaption');
    put(cap, el('em', '', label), `Order of ${say(card.dated)}, page ${card.page}`);
    const wrap = el('div', 'tear-wrap'), tear = el('div', 'tear'), img = new Image();
    const pad = 0.014, zoom = 1.14;
    const t = Math.max(0, card.mark[0] - pad), b = Math.min(1, card.mark[1] + pad);
    const fit = (shape) => { tear.style.aspectRatio = `1 / ${((b - t) * zoom * shape).toFixed(4)}`; };
    fit(1.414);
    img.style.width = zoom * 100 + '%';
    img.style.left = -((zoom - 1) / 2) * 100 + '%';
    img.style.top = -(t / (b - t)) * 100 + '%';
    img.alt = `Scanned paragraph from page ${card.page} of the order of ${say(card.dated)}`;
    img.addEventListener('load', () => fit(img.naturalHeight / img.naturalWidth));
    img.src = pageSrc(card.doc, card.page);
    tear.style.clipPath = torn(card.doc.length * 31 + Math.round(card.mark[0] * 1000));
    wrap.tabIndex = 0; wrap.setAttribute('role', 'group'); wrap.setAttribute('aria-label', 'Piece of the scanned page. On a small screen, slide it sideways to read it all.');
    put(fig, put(el('div', 'piece-top'), cap, stampNode || null), put(wrap, put(tear, img, over || null)),
      el('p', 'slide', 'Slide the piece sideways to read the rest.'));
    // On a narrow screen the piece is wider than the screen: start past the empty margin, at the words.
    const toWords = () => { const spare = wrap.scrollWidth - wrap.clientWidth; if (spare > 0) wrap.scrollLeft = Math.min(spare, wrap.scrollWidth * (card.mark.length > 2 ? card.mark[2] : 0.07)); };
    img.addEventListener('load', toWords);
    requestAnimationFrame(toWords);
    return fig;
  }
  function strike() {
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'strike'); svg.setAttribute('viewBox', '0 0 100 100'); svg.setAttribute('preserveAspectRatio', 'none'); svg.setAttribute('aria-hidden', 'true');
    for (const d of ['M3 30 C 28 22, 61 40, 97 26', 'M4 56 C 30 48, 64 66, 96 52', 'M3 80 C 34 72, 58 88, 97 76']) {
      const p = document.createElementNS(NS, 'path');
      p.setAttribute('d', d); p.setAttribute('fill', 'none'); p.setAttribute('stroke', '#a51d16'); p.setAttribute('stroke-width', '2.5');
      p.setAttribute('stroke-linecap', 'round'); p.setAttribute('vector-effect', 'non-scaling-stroke');
      svg.append(p);
    }
    return svg;
  }
  function wholePage(card, label, marked, finding) {
    const fig = el('figure', 'page');
    const cap = el('figcaption');
    put(cap, el('em', '', label), card.dated ? `Page ${card.page} of the order of ${say(card.dated)}, No. ${bare(card.number)}` : `Page ${card.page} of a file whose date could not be read`, card.title ? el('span', 'subject', card.title) : null);
    const inner = el('div', 'page-in'), img = new Image();
    img.alt = `Scanned page ${card.page}` + (card.dated ? ` of the order of ${say(card.dated)}` : '');
    img.loading = 'eager';
    img.src = pageSrc(card.doc, card.page);
    put(inner, img);
    if (card.mark) {
      const hl = el('div', 'hl');
      hl.style.top = card.mark[0] * 100 + '%';
      hl.style.height = (card.mark[1] - card.mark[0]) * 100 + '%';
      put(inner, hl);
    }
    const open = el('a', '', 'Open this page at full size');
    open.href = pageSrc(card.doc, card.page, 1600);
    open.target = '_blank'; open.rel = 'noopener';
    const word = finding ? el('p', 'unmarked asking', 'Finding the paragraph on this page')
      : !card.mark && marked ? el('p', 'unmarked', 'We could not mark the exact paragraph, so the whole page is shown.') : null;
    put(fig, cap, word, inner, open);
    return fig;
  }

  function renderHero() {
    const h = S.info && S.info.hero;
    if (!h || !h.old.mark || !h.new.mark || S.papers) { S.paperSign = 'hero'; $papers.replaceChildren(); return; }   // the first pieces are from the main file only
    const p = S.peek, proven = !!(p && p.status === 'answered' && p.source.doc === h.new.doc && p.stamp && p.stamp.kind === 'in_force');
    if (S.paperSign === 'hero' + proven) return;
    S.paperSign = 'hero' + proven;
    const oldStamp = proven ? stamp('Replaced', 'On ' + say(h.new.dated), 'is-red') : null;
    const newStamp = proven ? stamp('Still in force', 'As on ' + say(S.today)) : null;
    if (proven) { oldStamp.classList.add('thud'); newStamp.classList.add('thud'); newStamp.style.animationDelay = '.45s'; }
    const lede = el('div', 'hero-note');      // on a narrow screen the words come before the scans
    put(lede, el('h2', '', 'What did the rule say on that day?'),
      el('p', '', 'Government orders keep changing each other. Ask a question and pick a day. You get the rule it finds for that day and the page it comes from. If an order in between is missing, it can tell you which one. It makes mistakes, so read the page before you rely on an answer.'));
    const kids = [
      lede,
      piece(h.old, 'old', 'The older order', oldStamp, proven ? strike() : null),
      piece(h.new, 'new', 'The order that applies today', newStamp),
    ];
    if (S.info.stand_in) kids.push(handLabel());
    $papers.replaceChildren(...kids);
  }

  function renderPapers(res) {
    let card = null, label = '', kind = 'proof', pageLabel = 'The whole page';
    if (res.status === 'undated') { card = res.source; pageLabel = 'The page we found'; }
    if (res.status === 'answered') { card = res.source; label = 'The paragraph that answers'; }
    else if (res.last_known) { card = res.last_known; label = 'Last rule we can prove. Not the answer.'; kind = 'last'; }
    else if (res.missing[0] && res.missing[0].cited_in) {
      const c = res.chain.find((x) => x.doc === res.missing[0].cited_in.doc);
      if (c) { card = { ...c, page: res.missing[0].cited_in.page, mark: null }; pageLabel = 'The order that names the missing one'; }
    }
    if (res.later) pageLabel = 'The page this answer came from';
    const finding = res.status === 'answered' && S.marking.get(res.source) === 'asked';
    const sign = card ? [res.status, card.doc, card.page, card.mark, S.papers, finding].join('|') : 'none|' + res.status;
    if (sign === S.paperSign) return;
    S.paperSign = sign;
    if (!card) { $papers.replaceChildren(el('p', 'nothing', 'No page to show for this.')); return; }
    $papers.replaceChildren(...[card.mark ? piece(card, kind, label) : null, res.later && res.later.mark ? piece(res.later, 'last', 'The later order that may have ended it') : null,
      res.later && !res.later.mark ? wholePage(res.later, 'The later order that may have ended it', false) : null,
      wholePage(card, pageLabel, !res.later && res.status === 'answered', finding),
      res.later && res.later.mark ? wholePage(res.later, 'The later order, the whole page', false) : null].filter(Boolean));
  }

  // ---- the day rail ----
  function buildRail(res, q) {
    const key = railKey(q), R = S.rail;
    let chain = res.chain || [], stale = false;
    if (chain.length) S.kept = { key, chain };
    else if (S.kept && S.kept.key === key && res.status !== 'not_connected') { chain = S.kept.chain; stale = true; }
    const on = ms(res.on || S.on);
    const steps = chain.map((c, i) => {
      const at = ms(c.starts || c.dated), jump = at;
      return { n: 0, c, at, jump, state: stale ? (at > on ? 'not_yet' : 'past') : c.state, here: !stale && c.answer_here && res.status === 'answered' };
    });
    steps.sort((a, b) => a.at - b.at).forEach((x, i) => { x.n = i + 1; });
    const blamed = new Set((res.missing || []).map((m) => m.dated));
    const seen = new Map();
    const inPapers = new Set(steps.map((s) => s.at));
    const addMissing = (dated, number) => {
      if (!dated || seen.has(dated) || inPapers.has(ms(dated))) return;
      seen.set(dated, { at: ms(dated), number: number || '', blamed: blamed.has(dated) });
    };
    chain.forEach((c) => c.did.forEach((d) => { if (!d.in_papers) addMissing(d.to_dated, d.to_number); }));
    (res.missing || []).forEach((m) => addMissing(m.dated, m.number));
    const missing = [...seen.values()];
    const events = [...new Set([...steps.flatMap((s) => [s.at, s.jump, s.c.starts ? ms(s.c.starts) : s.at]), ...missing.map((m) => m.at)])].sort((a, b) => a - b);
    const today = ms(S.today), sign = key + '#' + events.join(',');
    if (R.sign !== sign) {
      S.segs.clear();
      const lo = events.length ? events[0] : today - 3652 * DAY;
      R.min = lo - Math.max((today - lo) * 0.07, 240 * DAY);
      R.max = today;
      R.sign = sign;
    }
    if (ms(S.on) < R.min) R.min = ms(S.on) - 120 * DAY;
    Object.assign(R, { key, steps, missing, events });
  }
  const segOf = (t) => S.rail.events.filter((e) => e <= t).length;

  function drawRail() {
    const R = S.rail;
    if (!R.max) { R.max = ms(S.today); R.min = R.max - 3652 * DAY; }
    const span = R.max - R.min, pos = (t) => ((t - R.min) / span) * 100;
    const width = $in.clientWidth || 600, inset = $in.offsetLeft || 16;
    const slipw = parseFloat(getComputedStyle($track).getPropertyValue('--slipw')) || 24;
    const kids = [el('div', 'axis')];
    const y0 = new Date(R.min).getUTCFullYear() + 1, y1 = new Date(R.max).getUTCFullYear();
    const perYear = width / (span / (365.25 * DAY));
    const every = perYear >= 46 ? 1 : perYear >= 23 ? 2 : perYear >= 10 ? 5 : 10;
    for (let y = y0; y <= y1; y++) {
      const t = el('div', 'tick' + (y % every ? ' small' : ''));
      t.style.left = pos(Date.UTC(y, 0, 1)) + '%';
      if (y % every === 0) put(t, el('span', '', String(y)));
      kids.push(t);
    }
    const marks = [];
    const slip = (at, text, cls, when, title, go) => {
      const b = el('button', 'slipmark ' + cls, text);
      b.type = 'button'; b.tabIndex = -1; b.title = title;
      b.setAttribute('aria-hidden', 'true');
      b.addEventListener('click', (e) => { e.stopPropagation(); setDay(iso(Math.min(go, ms(S.today)))); $track.focus({ preventScroll: true }); });
      const first = /is-here|is-blamed/.test(cls);
      const label = el('span', 'sliplabel' + (/is-here/.test(cls) ? ' is-here' : /is-missing/.test(cls) ? ' is-missing' : ''), when);
      marks.push({ b, label, x: (pos(at) / 100) * width, first });
    };
    R.missing.forEach((m) => slip(m.at, '?', 'is-missing' + (m.blamed ? ' is-blamed' : ''), 'missing', `Missing order of ${say(iso(m.at))}`, m.at));
    R.steps.forEach((s) => slip(s.at, String(s.n), `is-${s.state}` + (s.here ? ' is-here' : ''), sayShort(iso(s.at)), `Order of ${say(s.c.dated)}` + (s.c.starts ? `, in effect from ${say(s.c.starts)}` : ''), s.jump));
    // Slips never sit on each other: push close neighbours apart by a slip width.
    marks.sort((a, b) => a.x - b.x);
    const gap = slipw + 2, lo = slipw / 2 - inset + 2, hi = width + inset - slipw / 2 - 2;
    marks.forEach((m, i) => { m.x = Math.max(m.x, i ? marks[i - 1].x + gap : lo); });
    for (let i = marks.length - 1; i >= 0; i--) m_fix(marks, i, hi, gap);
    marks.forEach((m) => { m.b.style.left = m.x - slipw / 2 + 'px'; kids.push(m.b, m.label); });
    const pin = el('div', 'pin');
    pin.id = 'pin';
    put(pin, el('b', '', ''));
    kids.push(pin);
    $in.replaceChildren(...kids);
    // Labels are placed by their real width, kept inside the rail, and hidden rather than overlapped.
    const taken = [];
    for (const m of [...marks.filter((x) => x.first), ...marks.filter((x) => !x.first)]) {
      const w = m.label.offsetWidth;
      const left = Math.min(Math.max(m.x - w / 2, 4 - inset), width + inset - w - 4);
      m.label.style.left = left + 'px';
      if (taken.some(([a, b]) => left < b + 8 && left + w > a - 8)) m.label.classList.add('quiet'); else taken.push([left, left + w]);
    }
    movePin();
    $('#earlier').disabled = !R.events.some((e) => e < ms(S.on));
    $('#later').disabled = S.on >= S.today;
  }
  function m_fix(marks, i, hi, gap) {
    const cap = i === marks.length - 1 ? hi : marks[i + 1].x - gap;
    if (marks[i].x > cap) marks[i].x = cap;
  }
  function movePin() {
    const R = S.rail, pin = $('#pin');
    if (!pin) return;
    const f = Math.min(1, Math.max(0, (ms(S.on) - R.min) / (R.max - R.min)));
    pin.style.left = f * 100 + '%';
    pin.style.setProperty('--shift', -f * 100 + '%');
    pin.firstChild.textContent = say(S.on);
    $track.setAttribute('aria-valuemax', String(Math.round((R.max - R.min) / DAY)));
    $track.setAttribute('aria-valuenow', String(Math.round((ms(S.on) - R.min) / DAY)));
    $track.setAttribute('aria-valuetext', say(S.on));
    $('#earlier').disabled = !R.events.some((e) => e < ms(S.on));
    $('#later').disabled = S.on >= S.today;
  }

  function setDay(day, { typed = false } = {}) {
    if (day > S.today) day = S.today;
    const moved = day !== S.on;
    S.on = day;
    if (!typed || document.activeElement !== $on) $on.value = say(day);
    $on.classList.remove('bad');
    if (!typed) $('#on-note').textContent = '';
    if (ms(day) < S.rail.min) { S.rail.min = ms(day) - 120 * DAY; drawRail(); } else movePin();
    if (!moved) return;
    if (S.view === 'first') S.q = $q.value.trim();
    if (S.q.length >= 3) want(); else writeURL(false);
  }
  function addMonths(day, n) {
    const [y, m, d] = day.split('-').map(Number);
    const first = new Date(Date.UTC(y, m - 1 + n, 1));
    const last = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate();
    return iso(Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), Math.min(d, last)));
  }
  function hop(dir) {
    const now = ms(S.on), ev = S.rail.events;
    if (dir < 0) { const e = ev.filter((x) => x < now).pop(); if (e != null) setDay(iso(e)); }
    else { const e = ev.find((x) => x > now); setDay(e != null && e <= ms(S.today) ? iso(e) : S.today); }
  }
  function dayAt(clientX) {
    const R = S.rail, box = $in.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (clientX - box.left) / box.width));
    let t = Math.round((R.min + f * (R.max - R.min)) / DAY) * DAY;
    for (const e of R.events) if (Math.abs(((e - t) / (R.max - R.min)) * box.width) < 4) t = e;
    return iso(Math.min(t, ms(S.today)));
  }

  // ---- asking ----
  // With Patram at work the answer comes first and the place on the page second.
  function wantMark(res, q) {
    const src = res.source;
    if (res.stand_in || res.status !== 'answered' || !src || src.mark || S.marking.has(src)) return;
    S.marking.set(src, 'asked');
    const papers = S.papers;
    const done = (mark) => {
      S.marking.set(src, 'done');
      if (Array.isArray(mark) && mark.length >= 2) src.mark = mark;
      if (papers === S.papers && S.view === 'answer' && S.res && S.res.source === src) renderPapers(S.res);   // not if the question or the day has moved on
    };
    fetch(api('/api/mark', { q, on: res.on, papers })).then((r) => (r.ok ? r.json() : {})).then((b) => done(b.mark), () => done(null));
  }
  function show(res, real) {
    stopAsking();
    const before = S.res && S.res.status === 'answered' ? S.res.answer : '';
    S.res = res; S.view = 'answer';
    buildRail(res, res.question || S.q);
    if (real) S.segs.set(segOf(ms(res.on)), res);
    const sign = [res.status, res.source && res.source.doc, res.stamp && res.stamp.kind, res.stamp && res.stamp.part_changed_on, res.question, (res.missing[0] || {}).dated].join('|');
    wantMark(res, res.question || S.q);
    const fresh = sign !== S.lastSign;
    S.lastSign = sign;
    drawRail();
    renderAnswer(res, fresh, before);
    renderPapers(res);
    nowFor(res);
    announce(res);
  }
  function want({ push = false } = {}) {
    const q = S.q, on = S.on, seq = ++S.seq;
    clearTimeout(S.confirmT);
    if (S.ctrl) S.ctrl.abort();
    S.view = 'answer';
    document.body.classList.remove('is-first');
    writeURL(push);
    const exact = S.cache.get(cacheKey(q, on));
    if (exact) return show(exact, true);
    const near = S.rail.key === railKey(q) && S.rail.events.length ? S.segs.get(segOf(ms(on))) : null;
    if (near) {
      show({ ...near, on }, false);
      if (!S.info.stand_in) return fillSegments(q);   // each answer is a real run of Patram: one for each stretch is enough
      S.confirmT = setTimeout(() => fetchAnswer(q, on, seq), S.drag ? 260 : 60);
      return;
    }
    showAsking();
    fetchAnswer(q, on, seq);
  }
  async function fetchAnswer(q, on, seq) {
    const ctrl = (S.ctrl = new AbortController());
    S.waitSeq = seq;
    try {
      const r = await fetch(api('/api/answer', { q, on, papers: S.papers }), { signal: ctrl.signal });
      const body = await r.json().catch(() => ({}));
      if (seq !== S.seq) return;
      if (r.status === 404 && S.papers) return papersGone();
      if (!r.ok || !body.status) return showFailed(body.detail);
      S.cache.set(cacheKey(q, on), body);
      if (S.res && JSON.stringify(S.res) === JSON.stringify(body)) S.segs.set(segOf(ms(body.on)), body); else show(body, true);
      fillSegments(q);
    } catch (e) {
      if (e.name === 'AbortError' || seq !== S.seq) return;
      showFailed('');
    } finally {
      if (S.waitSeq === seq) {
        S.waitSeq = 0;
        if (S.pat && (S.pat.state === 'waking' || S.pat.state === 'asleep')) patram();   // the cover should say it is awake now
      }
    }
  }
  // Quietly learn the answer for each stretch between orders, so the pin never waits.
  async function fillSegments(q) {
    const R = S.rail, sign = R.sign;
    if (!S.info.stand_in && S.on === S.today) return;   // with Patram at work, wait until the person moves the day
    if (S.filling === sign || !R.events.length) return;
    S.filling = sign;
    const days = [R.events[0] - DAY, ...R.events].filter((t) => t <= ms(S.today));
    for (const t of days) {
      if (S.rail.sign !== sign) return;
      if (S.segs.has(segOf(t))) continue;
      try {
        const r = await fetch(api('/api/answer', { q, on: iso(t), papers: S.papers }));
        const body = await r.json();
        if (!r.ok || !body.status || S.rail.sign !== sign) continue;
        S.cache.set(cacheKey(q, iso(t)), body);
        S.segs.set(segOf(t), body);
      } catch (e) { return; }
    }
  }

  function submit() {
    const q = $q.value.trim(), note = $('#q-note');
    if (q.length < 3) { note.textContent = 'Write a question of at least 3 letters.'; $q.focus(); return; }
    note.textContent = '';
    const push = q !== S.q || S.view !== 'answer';
    S.q = q;
    want({ push });
    if (matchMedia('(max-width: 860px)').matches) { $q.blur(); setTimeout(() => $('#rail').scrollIntoView({ block: 'start', behavior: calm() ? 'auto' : 'smooth' }), 60); }
  }

  function speak(text) {
    clearTimeout(S.sayT);
    S.sayT = setTimeout(() => { $('#say').textContent = text; }, 450);
  }
  function announce(res) {
    const on = say(res.on), hand = res.stand_in ? ' Written by hand. Patram has not read this yet.' : '';
    let t = '';
    if (res.status === 'answered') {
      const k = res.stamp.kind;
      const st = k === 'in_force' ? 'Still in force.' : k === 'changed_in_part' ? 'Changed in part.' : k === 'in_force_then' ? `In force on that day. Replaced on ${say(res.stamp.until)}.`
        : k === 'not_sure' ? 'Not certain. Check the later order.' : 'Replaced.';
      const part = res.stamp.part_changed_on ? ` A part of this order was changed on ${say(res.stamp.part_changed_on)}.` : '';
      t = `As on ${on}: ${res.answer}. ${st}${part} Order dated ${say(res.source.dated)}.`;
    } else if (res.status === 'chain_incomplete') {
      t = `Chain incomplete. We cannot say what applied on ${on}. An order dated ${res.missing[0] ? say(res.missing[0].dated) : 'an unknown day'} is missing.`;
    } else if (res.status === 'not_in_papers') t = `Not in these papers. No order here covers this question on ${on}.`;
    else if (res.status === 'not_connected') t = 'No answer for this question yet. Patram is not connected.';
    else t = 'No answer that can be checked.';
    speak(t + hand);
  }

  // ---- first screen ----
  function firstScreen() {
    stopAsking();
    S.view = 'first'; S.res = null; S.lastSign = ''; S.paperSign = '';
    document.body.classList.add('is-first');
    nowLine('');
    S.q = '';
    const first = S.info && S.info.questions.length ? S.info.questions[0] : '';
    if (S.papers && $q.value === first) setQ('');
    if (!S.papers && first && !$q.value) setQ(first);
    if (S.papers) { S.rail = { key: '', min: 0, max: 0, steps: [], missing: [], events: [] }; }
    renderIntro();
    renderHero();
    drawRail();
    const q = $q.value.trim();
    if (q.length < 3 || S.papers) return;
    const seq = S.seq;
    fetch(api('/api/answer', { q, on: S.today, papers: S.papers })).then((r) => (r.ok ? r.json() : null)).then((body) => {
      if (!body || !body.status || seq !== S.seq || S.view !== 'first') return;
      S.peek = body;
      S.cache.set(cacheKey(q, S.today), body);
      buildRail(body, q);
      S.segs.set(segOf(ms(body.on)), body);
      drawRail();
      renderHero();
      fillSegments(q);
    }).catch(() => {});
  }

  // ---- Patram, awake or not ----
  // Asked once when the page opens, then only while an answer is on its way or Patram is waking.
  async function patram() {
    clearTimeout(S.patT); S.patT = 0;
    let text = 'Cannot be reached.', waking = false;
    try {
      const p = await (await fetch(api('/api/patram'))).json();
      S.pat = p;
      waking = p.state === 'waking';
      if (waking) text = 'Patram is waking up.' + (typeof p.minutes === 'number' ? ` About ${p.minutes} ${p.minutes === 1 ? 'minute' : 'minutes'}.` : '');
      else if (p.state === 'asleep') text = 'Asleep. Wakes with your question.';
      else if (p.state === 'ready') text = S.info && S.info.stand_in ? 'Connected. The main file is not read yet.' : 'Connected and reading.';
      else text = S.info && !S.info.stand_in ? 'Showing answers saved earlier.' : 'Not connected yet.';
    } catch (e) { S.pat = null; }
    document.body.classList.toggle('patram-waking', waking);
    all('.js-patram', (n) => { if (n.textContent !== text) n.textContent = text; n.classList.toggle('is-waking', waking); });
    all('.js-waking', (n) => { const w = waking ? text : ''; if (n.textContent !== w) n.textContent = w; n.classList.toggle('is-waking', waking); });
    wakeLine();
    clearTimeout(S.patT);
    S.patT = waking || S.waitSeq ? setTimeout(patram, S.waitSeq ? 4000 : 8000) : 0;
  }

  // ---- own orders ----
  const $panel = $('#own-panel'), $files = $('#files');
  const sizeOf = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');
  const act = (text, fn, cls = 'btn') => { const b = el('button', cls, text); b.type = 'button'; b.addEventListener('click', fn); return b; };
  const chooseAgain = () => { $files.value = ''; $files.click(); };
  function ownClose() { clearTimeout(S.pollT); $files.value = ''; $panel.replaceChildren(); }
  const forget = () => { S.cache.clear(); S.segs.clear(); S.kept = null; S.rail.sign = ''; S.peek = null; };
  const many = (n, one, more) => `${n.toLocaleString('en-IN')} ${n === 1 ? one : more}`;
  function drawCounts() {      // the cover counts the papers that questions go to
    const own = !!(S.papers && S.own);
    const text = own ? `${many(S.own.orders, 'order', 'orders')}, ${many(S.own.pages, 'page', 'pages')}` : S.counts;
    all('.js-counts', (n) => { n.textContent = text; n.previousElementSibling.textContent = own ? 'In this file, your papers' : 'In this file'; });
    $('#to-wanted').href = api('/', { view: 'wanted', papers: S.papers });
  }
  function again() {      // the papers in use changed: ask again for whatever is on screen
    drawCounts();
    writeURL(false);
    if (S.wanted) loadWanted();
    else if (S.q && S.view === 'answer') want();
    else if (S.booted) firstScreen();
  }
  function leavePapers() { S.papers = ''; S.own = null; S.gone = false; forget(); ownClose(); again(); }
  function papersGone() {
    clearTimeout(S.pollT);
    S.papers = ''; S.own = null; S.gone = true; forget();
    $panel.replaceChildren(el('h3', '', 'Your papers are gone'), el('p', 'own-msg bad', 'These papers are not here any more. Add them again.'),
      el('p', 'own-msg', 'Until then, questions go to the main file.'),
      put(el('div', 'own-actions'), act('Add them again', chooseAgain, 'btn btn-ink'), act('Use the main file', () => { S.gone = false; ownClose(); if (S.wanted) loadWanted(); })));
    again();
  }
  // The address names a set of papers: see if they are still here before any question goes to them.
  async function settlePapers(id) {
    if (!id) { S.papers = ''; S.own = null; forget(); if (!S.gone) ownClose(); drawCounts(); return; }
    try {
      const r = await fetch('/api/orders/' + encodeURIComponent(id));
      const job = await r.json().catch(() => ({}));
      if (r.ok && job.files) return ownShow(job, true);
      if (r.status === 404) return papersGone();
    } catch (e) { /* the server cannot be reached; the first question will say so */ }
    S.papers = ''; S.own = null; forget(); drawCounts();
  }

  function ownChosen() {
    const files = [...$files.files];
    if (!files.length) return;
    setTimeout(() => $panel.scrollIntoView({ block: 'nearest' }), 0);
    const list = el('ul', 'own-list');
    files.forEach((f) => put(list, put(el('li'), el('span', 'fname', f.name), el('span', 'fstate', sizeOf(f.size)))));
    const many = files.length > 10;
    $panel.replaceChildren(el('h3', '', files.length === 1 ? '1 file chosen' : `${files.length} files chosen`), list,
      many ? el('p', 'own-msg bad', 'Add between 1 and 10 files.') : el('p', 'own-msg', 'Patram will read each page. Then your questions go to these papers.'),
      put(el('div', 'own-actions'), many ? null : act('Read these orders', () => ownSend(files), 'btn btn-ink'), act('Choose other files', chooseAgain), act('Cancel', ownClose)));
  }
  async function ownSend(files) {
    $panel.replaceChildren(el('h3', '', 'Sending your files'), el('p', 'asking', 'Handing the files to Patram'));
    const form = new FormData();
    files.forEach((f) => form.append('files', f, f.name));
    try {
      const r = await fetch(api('/api/orders'), { method: 'POST', body: form });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) return ownFailed(body.detail || 'The files could not be sent. Try again.');
      ownShow(body);
    } catch (e) { ownFailed('The files could not be sent. Try again.'); }
  }
  function ownFailed(text, files) {
    $panel.replaceChildren(...[el('h3', '', 'Your orders were not read'), files, el('p', 'own-msg bad', text),
      put(el('div', 'own-actions'), act('Choose files again', chooseAgain, 'btn btn-ink'), act('Close', ownClose))].filter(Boolean));
  }
  function ownRows(job) {
    const list = el('ul', 'own-list');
    for (const f of job.files) {
      const li = put(el('li'), el('span', 'fname', f.name));
      if (f.problem && !f.doc) put(li, el('span', 'fstate', 'Left out'), el('span', 'fproblem', f.problem));
      else {
        put(li, el('span', 'fstate', `${f.read} of ${f.pages} ${f.pages === 1 ? 'page' : 'pages'} read`));
        const bar = el('span', 'pages');
        bar.setAttribute('role', 'progressbar'); bar.setAttribute('aria-valuemin', '0'); bar.setAttribute('aria-valuemax', String(f.pages)); bar.setAttribute('aria-valuenow', String(f.read));
        bar.setAttribute('aria-label', `Pages read in ${f.name}`);
        for (let i = 0; i < f.pages; i++) put(bar, el('i', i < f.read ? 'read' : ''));
        put(li, bar, f.problem ? el('span', 'fproblem', f.problem) : null);
      }
      put(list, li);
    }
    return list;
  }
  function ownShow(job, quiet) {
    clearTimeout(S.pollT);
    if (job.state === 'failed') return ownFailed(job.message || 'Your orders could not be read.', ownRows(job));
    if (job.state === 'done') {
      const good = job.files.filter((f) => f.doc && !f.problem);
      S.papers = job.papers; S.gone = false; forget();
      S.own = { orders: good.length, pages: good.reduce((n, f) => n + f.pages, 0) };
      $panel.replaceChildren(el('h3', '', 'Your orders are read'), ownRows(job), el('p', 'own-msg', 'Questions now go to your papers.'),
        put(el('div', 'own-actions'), act('Go back to the main file', leavePapers), wantedLink('See orders these papers name but do not hold')));
      if (quiet) drawCounts(); else again();
      return;
    }
    const allRead = job.files.every((f) => !f.doc || f.read >= f.pages);
    $panel.replaceChildren(el('h3', '', 'Patram is reading your orders'), ownRows(job),
      el('p', 'own-msg', allRead ? 'Keep this page open.' : 'Keep this page open. Each small square is one page.'),
      job.message ? el('p', 'own-msg own-step asking', job.message.replace(/\.$/, '')) : null);
    S.pollT = setTimeout(async () => {
      try {
        const r = await fetch('/api/orders/' + encodeURIComponent(job.papers));
        const body = await r.json().catch(() => ({}));
        if (!r.ok) return ownFailed(body.detail || 'The reading stopped. Add the files again.');
        ownShow(body);
      } catch (e) { ownFailed('The reading stopped. Add the files again.'); }
    }, 700);
  }

  // ---- wiring ----
  $('#ask').addEventListener('submit', (e) => { e.preventDefault(); submit(); });
  $q.addEventListener('input', () => { $('#q-note').textContent = ''; if ($q.value.includes('\n')) $q.value = $q.value.replace(/\s*\n\s*/g, ' '); grow(); });
  $q.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); submit(); } });
  $files.addEventListener('change', ownChosen);

  function commitDay() {
    const note = $('#on-note'), day = readDay($on.value);
    if (day && day === S.on && $on.value === say(day)) return;      // Enter and leaving the box both come here
    if (!day) { $on.classList.add('bad'); note.textContent = 'We could not use that as a day. Write it like 1 June 2021.'; return; }
    note.textContent = day > S.today ? 'Days after today cannot be asked, so today is used.' : '';
    setDay(day, { typed: true });
    $on.value = say(S.on);
  }
  $on.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commitDay(); } });
  $on.addEventListener('change', commitDay);
  $on.addEventListener('focus', () => $on.select());
  $('#earlier').addEventListener('click', () => hop(-1));
  $('#later').addEventListener('click', () => hop(1));
  $('#today').addEventListener('click', () => setDay(S.today));

  $track.addEventListener('pointerdown', (e) => {
    if (e.button || e.target.closest('.slipmark')) return;
    S.drag = true;
    try { $track.setPointerCapture(e.pointerId); } catch (err) { /* the drag still works while the pointer stays on the rail */ }
    $track.focus({ preventScroll: true });
    setDay(dayAt(e.clientX));
    e.preventDefault();
  });
  $track.addEventListener('pointermove', (e) => { if (S.drag) setDay(dayAt(e.clientX)); });
  const drop = () => {
    if (!S.drag) return;
    S.drag = false;
    if (S.res && S.res.on === S.on && !S.cache.has(cacheKey(S.q, S.on)) && S.q.length >= 3) want();
  };
  $track.addEventListener('pointerup', drop);
  $track.addEventListener('pointercancel', drop);
  $track.addEventListener('keydown', (e) => {
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
    let day = null;
    if (step) day = e.shiftKey ? addMonths(S.on, step) : iso(ms(S.on) + step * DAY);
    else if (e.key === 'PageUp') day = addMonths(S.on, 12);
    else if (e.key === 'PageDown') day = addMonths(S.on, -12);
    else if (e.key === 'Home') day = iso(S.rail.events.length ? S.rail.events[0] : S.rail.min);
    else if (e.key === 'End') day = S.today;
    if (!day) return;
    e.preventDefault();
    setDay(day);
  });
  let resizeT = 0;
  window.addEventListener('resize', () => { clearTimeout(resizeT); resizeT = setTimeout(() => { grow(); drawRail(); }, 120); });

  async function fromAddress() {
    const p = new URLSearchParams(location.search), turn = ++S.addrSeq;
    const papers = p.get('papers') || '';
    if (papers !== S.papers) { await settlePapers(papers); if (turn !== S.addrSeq) return; }
    S.booted = true;
    const given = p.get('on'), read = readDay(given || '');
    const q = (p.get('q') || '').trim(), on = read || S.today;
    S.on = on > S.today ? S.today : on;
    $on.value = say(S.on);
    $on.classList.remove('bad');
    $('#on-note').textContent = given && !read ? 'The day in the address could not be read, so today is shown.' : '';
    if (p.get('view') === 'wanted') return openWanted();
    shutWanted();
    if (q.length >= 3) { setQ(q); S.q = q; S.seq++; want(); }
    else { S.seq++; setQ(''); firstScreen(); }
  }
  window.addEventListener('popstate', () => { S.inside = false; fromAddress(); });

  // ---- papers called for: orders that others name but that are not here ----
  const $wanted = $('#wanted');
  const TITLE = document.title;
  const andList = (a) => (a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1]);
  function toWanted(e) {
    if (e && (e.ctrlKey || e.metaKey || e.shiftKey || e.button)) return;   // a new tab is the person's choice
    if (e) e.preventDefault();
    if (S.wanted) return;
    S.wanted = true;
    writeURL(true);
    S.inside = true;
    openWanted();
  }
  function openWanted() {
    stopAsking(); clearTimeout(S.confirmT);
    S.seq++;
    if (S.ctrl) S.ctrl.abort();
    S.wanted = true;
    document.body.classList.add('is-wanted');
    $wanted.hidden = false;
    document.title = 'Papers called for. ' + TITLE;
    window.scrollTo(0, 0);
    loadWanted(true);
  }
  function shutWanted() {
    if (!S.wanted && $wanted.hidden) return;
    S.wanted = false; S.wantSeq++;
    document.body.classList.remove('is-wanted');
    $wanted.hidden = true;
    document.title = TITLE;
  }
  function leaveWanted() {
    if (S.inside) return history.back();
    S.wanted = false;
    writeURL(true);
    fromAddress();
  }
  function wantTop(count) {
    const back = act(S.q && S.view === 'answer' ? 'Back to the question' : 'Back to the first sheet', leaveWanted, 'btn btn-plain want-back');
    const h = el('h2', 'want-title', 'Papers called for');
    h.tabIndex = -1;
    const words = put(el('div', 'want-words'), h,
      el('p', 'want-sub', S.papers ? 'Orders that your papers name, but that are not among them.' : 'Orders that this file names, but does not hold.'),
      el('p', 'want-lede', 'Each one may have changed a rule. Until it is added, an answer for the days it covers may be wrong or not given. Patram read this list from the pages, so a few entries may be misread.'));
    const st = count == null ? null : count ? stamp('Called for', many(count, 'order', 'orders') + ' not in the file', 'is-red is-broken') : stamp('Nothing called for', 'Every named order is here');
    const gone = S.gone ? el('p', 'own-msg bad', 'These papers are not here any more. Add them again. This list is for the main file.') : null;
    return [put(el('div', 'want-bar'), back), put(el('div', 'want-top'), words, st), gone];
  }
  function namerLine(group) {      // one order that names the missing one, with all it does to it
    const c = group[0], li = el('li', 'namer'), num = numberOf(c.number);
    const a = el('a', '', `Order of ${say(c.dated)}`);
    a.href = pageSrc(c.doc, c.page, 1600); a.target = '_blank'; a.rel = 'noopener';
    a.title = 'Open the page that names it';
    const verbs = new Map();
    group.forEach((g) => {
      const v = VERB[g.action] || 'Refers to';
      if (!verbs.has(v)) verbs.set(v, []);
      if (g.paragraph && !verbs.get(v).includes(g.paragraph)) verbs.get(v).push(g.paragraph);
    });
    const did = [...verbs].map(([v, ps]) => (ps.length ? `${v} ${ps.length === 1 ? 'paragraph' : 'paragraphs'} ${andList(ps)} of it.` : `${v} it.`)).join(' ');
    return put(li, put(el('p', 'namer-head'), a, (num ? `, No. ${num}` : '') + `, page ${c.page}`), el('p', 'namer-did', did), c.title ? el('p', 'subject', c.title) : null);
  }
  function wantRow(o) {
    const hit = !!S.wantHit && o.dated === S.wantHit;
    const li = el('li', 'want' + (o.ended ? ' is-ended' : '') + (hit ? ' is-hit' : '')), num = numberOf(o.number);
    const id = put(el('div', 'want-id'), el('span', 'no', '?'), el('p', 'want-date', say(o.dated)), el('p', 'want-num', num ? 'No. ' + num : 'Number not written out'));
    const body = el('div', 'want-body');
    if (hit) put(body, el('p', 'want-hit', 'Your question stopped at this order.'));
    if (o.ended && o.until) {
      const days = Math.round((ms(o.until) - ms(o.dated)) / DAY);
      put(body, el('p', 'want-state', `The rule on its subject cannot be proved from ${say(o.dated)} until ${say(o.until)}.`));
      if (days > 0) {
        const gap = put(el('div', 'gap'), el('span', '', sayShort(o.dated)), put(el('i'), el('b', '', many(days, 'day', 'days') + ' blank')), el('span', '', sayShort(o.until)));
        gap.setAttribute('aria-hidden', 'true');
        put(body, gap);
      }
    } else put(body, el('p', 'want-state', 'Nothing here ends it. Its text is not in these papers.'));
    const groups = new Map();
    (o.cited_by || []).forEach((c) => { const k = c.doc + '|' + c.page; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(c); });
    const ul = el('ul', 'namers');
    groups.forEach((g) => put(ul, namerLine(g)));
    put(body, el('h4', '', groups.size === 1 ? 'Named by' : `Named by ${groups.size} orders`), ul);
    return put(li, id, body);
  }
  const SHORT = 6;
  function wantPart(markText, title, lede, list) {
    if (!list.length) return null;
    list = [...list.filter((o) => o.dated === S.wantHit), ...list.filter((o) => o.dated !== S.wantHit)];
    const ol = el('ol', 'wants'), cut = !S.wantAll && list.length > SHORT + 2;
    (cut ? list.slice(0, SHORT) : list).forEach((o) => put(ol, wantRow(o)));
    const more = cut ? act(`Show all ${list.length}`, () => { S.wantAll = true; renderWanted(S.wantData); }) : null;
    return block(markText, el('h3', 'want-h', title), el('p', 'want-note', lede), ol, more ? put(el('div', 'own-actions'), more) : null);
  }
  function renderWanted(data) {
    S.wantData = data;
    const live = data.orders.filter((o) => !o.ended), ended = data.orders.filter((o) => o.ended);
    const counts = el('dl', 'cover-fields want-counts');
    [['Called for', data.orders.length], ['May still count', live.length], ['Ended, days left blank', ended.length]].forEach(([k, v]) =>
      put(counts, put(el('div'), el('dt', '', k), el('dd', '', v.toLocaleString('en-IN')))));
    const kids = [...wantTop(data.orders.length), data.stand_in ? handLabel() : null];
    if (!data.orders.length) kids.push(el('p', 'want-none', 'No order is called for. Every order that these papers name is among them.'));
    else kids.push(counts,
      wantPart('Open', 'May still count, text missing', 'Nothing in these papers ends these orders, so they may still count. What they say cannot be shown until they are added.', live),
      wantPart('Ended', 'Ended, but the days before stay blank', 'A later order ended each of these. For the days in between, the rule on its subject cannot be proved.', ended));
    $wanted.replaceChildren(...kids.filter(Boolean));
  }
  async function loadWanted(fresh) {
    const papers = S.papers, turn = ++S.wantSeq;
    $wanted.replaceChildren(...wantTop(null).filter(Boolean), el('p', 'asking', 'Going through the file for orders that are named but missing'));
    if (fresh) $wanted.querySelector('.want-title').focus({ preventScroll: true });
    try {
      const r = await fetch(api('/api/wanted', { papers }));
      const body = await r.json().catch(() => ({}));
      if (turn !== S.wantSeq) return;
      if (r.status === 404 && papers) return papersGone();
      if (!r.ok || !Array.isArray(body.orders)) throw new Error('no list');
      renderWanted(body);
      const mine = $wanted.querySelector('.is-hit');
      if (mine && fresh) mine.scrollIntoView({ block: 'center' });
      const n = body.orders.length;
      speak(`Papers called for. ${n ? many(n, 'order is', 'orders are') + ' named but missing.' : 'No order is missing.'}` + (body.stand_in ? ' Written by hand. Patram has not read this yet.' : ''));
    } catch (e) {
      if (turn !== S.wantSeq) return;
      $wanted.replaceChildren(...wantTop(null).filter(Boolean), el('h3', 'refuse', 'The list did not arrive.'),
        el('p', 'why', 'The server did not reply. You can try again.'), put(el('div', 'own-actions'), act('Try again', () => loadWanted(), 'btn btn-ink')));
    }
  }
  $('#to-wanted').addEventListener('click', (e) => { S.wantHit = ''; toWanted(e); });

  async function start() {
    S.on = S.today;
    try {
      S.info = await (await fetch('/api/info')).json();
      S.today = S.info.today || S.today;
      S.counts = `${S.info.orders.toLocaleString('en-IN')} orders, ${S.info.pages.toLocaleString('en-IN')} pages`;
      drawCounts();
      $('#foot-note').textContent = S.info.stand_in ? S.info.note : 'We asked 40 new questions. This way of answering got 25 right, and 6 answers used a rule that had ended. Read the page before you rely on an answer.';
    } catch (e) {
      S.counts = 'The file could not be opened.';
      drawCounts();
    }
    patram();
    fromAddress();
  }
  start();
  if (document.fonts) document.fonts.ready.then(() => drawRail());      // the labels are placed by their real width
})();
