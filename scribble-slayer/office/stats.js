// "Numbers" and "Who" in the Principal's Office: what players do, from the collection "stats".
// One document per player and day (UTC): { u, d:'yyyymmdd', first, v, os, paid, sess, sec, best, pen, pw, last, at,
//   lv: { s52: { d: deaths in the normal fight, s: boss fights begun, w: won, f: lost } }, ev: { name: count } }.  The names are listed in Tools/measuring-plan.md.
// Everything here is put in as text, never as HTML.
const SCHOOLS = ['', 'Middle ', 'High ', 'College ', 'Grad ', 'Prof '], MOST = 20000;
export const stage = n => { const s = Math.max(1, Math.round(n)) - 1, m = Math.floor(s / 100); return (SCHOOLS[Math.min(m, 5)]) + (Math.floor(s % 100 / 10) + 1) + '-' + (s % 10 + 1); };
const day = (back = 0) => new Date(Date.now() - back * 864e5).toISOString().slice(0, 10).replaceAll('-', ''), plus = (d, n) => new Date(Date.UTC(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6, 8)) + n * 864e5).toISOString().slice(0, 10).replaceAll('-', '');
const gap = (a, b) => Math.round((Date.UTC(+b.slice(0, 4), +b.slice(4, 6) - 1, +b.slice(6, 8)) - Date.UTC(+a.slice(0, 4), +a.slice(4, 6) - 1, +a.slice(6, 8))) / 864e5);
const short = d => new Date(Date.UTC(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6, 8))).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const num = n => Math.round(n).toLocaleString('en-US'), pct = (a, b) => b ? Math.round(a * 100 / b) + '%' : 'none yet', mins = s => s >= 5400 ? (s / 3600).toFixed(1) + ' h' : Math.round(s / 60) + ' min', many = (n, one) => `${num(n)} ${one}${n === 1 ? '' : 's'}`;
const nice = k => { const w = k.replaceAll('_', ' '); return w[0].toUpperCase() + w.slice(1); };
const STEPS = [['start', 'Opened the game'], ['draw', 'Drew the first gear'], ['wear', 'Put gear on'], ['pen', 'Leveled the pen'], ['auto', 'Turned Auto on'], ['tutorial_done', 'Finished the tutorial'], ['dungeon', 'Ran a dungeon'], ['move', 'Used a move'], ['pet', 'Got a pet'], ['research', 'Started research'], ['signin', 'Signed in'], ['star', 'Spent a Gold Star'], ['club', 'Joined a club'], ['duel', 'Fought a duel'], ['chat', 'Wrote in the chat'], ['wings', 'Got wings'], ['graduation', 'Graduated Elementary']];
const USES = [['quests', 'Quests'], ['research', 'Research'], ['pets', 'Pets'], ['moves', 'Moves'], ['science', 'Science Project'], ['spinner', 'Lucky Spinner'], ['doodlebook', 'Doodle Book'], ['shop', 'Shop'], ['rankings', 'Rankings'], ['chat', 'Chat'], ['club', 'Ink Clubs'], ['duel', 'Doodle Duel'], ['locker', 'Locker']];
const TROUBLE = [['signout', 'Signed out'], ['signin_fail', 'Sign-in did not work'], ['sync_fail', 'Saving online did not work'], ['lost', 'Game ended without a goodbye (crash or closed hard)'], ['error', 'Errors in the game'], ['slow', 'Stutters'], ['hot', 'Phone got hot'], ['lowbat', 'Battery was low']];

/** Rows of one player and day put together per player. */
export function gather(rows) {
  const by = new Map(); for (const r of [...rows].sort((a, b) => a.d < b.d ? -1 : 1)) {
    const u = r.u || r.id.slice(9); let p = by.get(u); if (!p) by.set(u, p = { u, first: r.first || r.d, days: [], best: 0, bests: [], sec: 0, sess: 0, pen: 0, paid: false, ev: {}, lv: {}, os: '', v: '', last: '' });
    if (r.first && r.first < p.first) p.first = r.first; p.days.push(r.d); p.best = Math.max(p.best, r.best || 0); p.bests.push(p.best); p.sec += r.sec || 0; p.sess += r.sess || 0; p.pen = Math.max(p.pen, r.pen || 0); p.paid ||= !!r.paid; p.os = r.os || p.os; p.v = r.v || p.v; p.last = r.last || p.last; p.seen = r.d;
    for (const [k, v] of Object.entries(r.ev || {})) p.ev[k] = (p.ev[k] || 0) + (+v || 0); for (const [k, o] of Object.entries(r.lv || {})) { const t = p.lv[k] ||= { d: 0, s: 0, w: 0, f: 0 }; for (const x of 'dswf') t[x] += +o[x] || 0; }
  }
  return [...by.values()];
}
const add = players => { const ev = {}, who = {}, lv = {}; for (const p of players) { for (const [k, v] of Object.entries(p.ev)) { ev[k] = (ev[k] || 0) + v; who[k] = (who[k] || 0) + 1; } for (const [k, o] of Object.entries(p.lv)) { const n = +k.slice(1), t = lv[n] ||= { n, d: 0, s: 0, w: 0, f: 0, p: 0 }; for (const x of 'dswf') t[x] += o[x]; if (o.d || o.f) t.p++; } } return { ev, who, lv: Object.values(lv) }; };
const stuck = p => p.days.length >= 3 && p.bests.at(-1) === p.bests.at(-3), gone = p => gap(p.seen, day()) >= 3;
const spot = l => { const m = /^s(\d+)(?:\/(.+))?$/.exec(l || ''); return m ? stage(+m[1]) + (m[2] ? ', ' + m[2] : '') : l || 'unknown'; };

let filter = { days: 7, os: '' }, kept = null;
export function statistics({ el, button, find, where, put, nobody, turn, say, show, ask }) {
  async function rows() { const from = day(filter.days - 1); if (!kept || kept.from > from || Date.now() - kept.at > 3e5) kept = { from, at: Date.now(), rows: await find('stats', { by: 'd', only: [where('d', 'GREATER_THAN_OR_EQUAL', from)], most: MOST }) }; return kept.rows.filter(r => r.d >= from && (!filter.os || r.os === filter.os)); }
  const soft = t => el('p', { className: 'soft', textContent: t });
  function controls(page) {
    const span = [[1, 'Today'], [7, '7 days'], [30, '30 days'], [90, '90 days']].map(([n, t]) => el('button', { type: 'button', textContent: t, 'aria-pressed': String(filter.days === n), on: { click: () => { filter.days = n; show(page); } } }));
    const os = el('select', { ariaLabel: 'Device', on: { change: e => { filter.os = e.target.value; show(page); } } }, ...[['', 'All devices'], ['ios', 'iPhone and iPad'], ['android', 'Android']].map(([v, t]) => el('option', { value: v, textContent: t, selected: v === filter.os })));
    return el('div', { className: 'controls' }, ...span, os, button('Refresh', () => { kept = null; show(page); }));
  }
  const tile = (v, t) => el('div', { className: 'tile' }, el('strong', { textContent: v }), el('span', { textContent: t }));
  const table = (head, lines) => el('div', { className: 'wide' }, el('table', {}, el('thead', {}, el('tr', {}, ...head.map((h, i) => el('th', { textContent: h, className: i ? 'n' : '' })))), el('tbody', {}, ...lines.map(l => el('tr', {}, ...l.map((c, i) => el('td', { className: i ? 'n' : '' }, c)))))));
  /** Lines with a bar: [name, value, words at the end, words for the pointer]. */
  const bars = (list, top = Math.max(1, ...list.map(l => l[1]))) => el('div', { className: 'bars' }, ...list.map(([n, v, t, tip]) => { const b = el('i'); b.style.width = Math.max(v ? 1 : 0, v / top * 100) + '%'; return el('div', { className: 'bar', title: tip || `${n}: ${t}` }, el('span', { textContent: n }), el('div', {}, b), el('b', { textContent: t })); }));
  const card = (title, note, ...kids) => el('section', { className: 'card' }, el('h3', { textContent: title }), note ? soft(note) : null, ...kids);
  const more = (words, ...kids) => el('details', {}, el('summary', { textContent: words }), ...kids);
  function daily(list, all) {
    const days = Array.from({ length: filter.days }, (_, i) => day(filter.days - 1 - i)), per = days.map(d => { const on = all.filter(r => r.d === d).map(r => r.u || r.id.slice(9)), fresh = list.filter(p => p.first === d).length; return { d, all: on.length, fresh: Math.min(fresh, on.length) }; }), top = Math.max(1, ...per.map(p => p.all)), box = el('div', { className: 'days' });
    per.forEach((p, i) => { const a = el('i', { className: 'fresh' }), b = el('i'); a.style.height = p.fresh / top * 150 + 'px'; b.style.height = (p.all - p.fresh) / top * 150 + 'px'; const step = Math.ceil(days.length / 10); box.append(el('div', { className: 'day', title: `${short(p.d)}: ${many(p.all, 'player')}, ${p.fresh} new` }, p.all === top || days.length <= 7 ? el('b', { textContent: p.all }) : '', p.fresh ? a : '', p.all - p.fresh ? b : '', el('span', { textContent: (days.length - 1 - i) % step ? '' : short(p.d) }))); });
    return [el('p', { className: 'legend' }, el('i', { className: 'fresh' }), 'New players ', el('i'), 'Coming back'), box, more('As a table', table(['Day', 'Players', 'New'], [...per].reverse().map(p => [short(p.d), num(p.all), num(p.fresh)])))];
  }
  async function numbers() {
    const t = turn(), all = await rows(), list = gather(all), today = day(), from = day(filter.days - 1); if (!list.length) return put(t, el('h2', { textContent: 'Numbers' }), controls('Numbers'), nobody('Nobody has played in this time, or the game does not count yet.'));
    const { ev, who, lv } = add(list), n = list.length, fresh = list.filter(p => p.first >= from), dead = lv.filter(x => x.d + x.f > 0).sort((a, b) => b.d + b.f - a.d - a.f), sorted = pre => Object.entries(ev).filter(([k]) => k.startsWith(pre)).map(([k, v]) => [k.slice(pre.length), v, who[k]]).sort((a, b) => b[1] - a[1]);
    // come back: only players whose day 1 or day 7 is already over
    const back = d => { const ok = fresh.filter(p => gap(p.first, today) > d); return [ok.filter(p => p.days.includes(plus(p.first, d))).length, ok.length]; }, b1 = back(1), b7 = back(7);
    const quits = sorted('quit_s').map(([k, v, w]) => [stage(+k), v, num(v), `${stage(+k)}: left ${many(v, 'time')}, ${many(w, 'player')}`]).slice(0, 12), windows = sorted('quit_w_').slice(0, 8), kills = sorted('kill_').slice(0, 10), steps = STEPS.map(([k, name]) => [name, fresh.filter(p => p.ev['step_' + k]).length]), deaths = dead.reduce((a, x) => a + x.d + x.f, 0);
    const uses = [...USES.map(([k, name]) => [name, who['use_' + k] || 0]), ...Object.keys(who).filter(k => k.startsWith('use_') && !USES.some(u => 'use_' + u[0] === k)).map(k => [nice(k.slice(4)), who[k]])].sort((a, b) => b[1] - a[1]);
    const dungeons = [...new Set(Object.keys(ev).map(k => /^dun_(.+)_[swf]$/.exec(k)?.[1]).filter(Boolean))].map(k => [k, ev[`dun_${k}_s`] || 0, ev[`dun_${k}_w`] || 0, ev[`dun_${k}_f`] || 0]).sort((a, b) => b[1] - a[1]), goods = [...new Set(Object.keys(ev).map(k => /^(?:try|buy|cancel)_(.+)$/.exec(k)?.[1]).filter(Boolean))].map(k => [k, ev['try_' + k] || 0, ev['buy_' + k] || 0, ev['cancel_' + k] || 0]).sort((a, b) => b[2] - a[2] || b[1] - a[1]);
    const reach = Array.from({ length: Math.min(40, Math.ceil(Math.max(...list.map(p => p.best)) / 10)) }, (_, i) => [i ? 'Page ' + stage(i * 10 + 1).replace(/-1$/, '') : 'Page 1', list.filter(p => p.best >= i * 10 + 1).length]), drop = reach.slice(1).map((r, i) => [r[0], reach[i][1] - r[1], reach[i][1]]).filter(x => x[2] >= 5).sort((a, b) => b[1] / b[2] - a[1] / a[2])[0];
    if (!put(t, el('h2', { textContent: 'Numbers' }), controls('Numbers'), all.length >= MOST ? soft('More players than this page loads at once. Choose fewer days for exact numbers.') : '',
      el('div', { className: 'tiles' }, tile(num(n), 'players'), tile(num(list.filter(p => p.days.includes(today)).length), 'played today'), tile(num(fresh.length), 'new'), tile(b1[1] ? pct(...b1) : 'not yet', 'back the next day'), tile(b7[1] ? pct(...b7) : 'not yet', 'back a week later'), tile(mins(list.reduce((a, p) => a + p.sec, 0) / all.length), 'a player a day'), tile(num(list.filter(p => p.paid).length), 'paid')),
      el('div', { className: 'line actions' }, button('Copy for Claude', async () => { const o = { days: filter.days, device: filter.os || 'all', players: n, new: fresh.length, back1: b1, back7: b7, minutesPerPlayerDay: Math.round(list.reduce((a, p) => a + p.sec, 0) / all.length / 60), paid: list.filter(p => p.paid).length, versions: list.reduce((a, p) => (a[p.v] = (a[p.v] || 0) + 1, a), {}), stages: lv, reach, steps, events: ev, playersPerEvent: who }; await navigator.clipboard.writeText('Scribble Slayer numbers\n' + JSON.stringify(o)); say('Copied. No names and no player IDs are in it.'); }), button('See who it is', () => { show('Who'); })),
      card('Players each day', '', ...daily(list, all)),
      card('Where players die', dead.length ? `${many(deaths, 'loss')} in this time. Most of them here:`.replace('losss', 'losses') : '', dead.length ? bars(dead.slice(0, 12).map(x => [stage(x.n), x.d + x.f, num(x.d + x.f), `${stage(x.n)}: ${x.d} in the fight, ${x.f} against the boss, ${many(x.p, 'player')}`])) : nobody('Nobody lost a fight.'), dead.length ? more('Every stage, with boss wins', table(['Stage', 'Players', 'Lost in the fight', 'Boss fights', 'Boss won'], [...lv].sort((a, b) => a.n - b.n).map(x => [stage(x.n), num(x.p), num(x.d), num(x.s), x.s ? pct(x.w, x.s) + (x.s >= 5 && x.w / x.s < .4 ? ' (hard)' : '') : '']))) : ''),
      kills.length ? card('Who beats them', 'The enemy that landed the last hit.', bars(kills.map(([k, v, w]) => [nice(k), v, num(v), `${nice(k)}: ${many(v, 'time')}, ${many(w, 'player')}`]))) : '',
      card('Where players leave the game', 'The stage they were on each time they left. Many on one stage can mean it feels stuck there.', quits.length ? bars(quits) : nobody('Nothing yet.'), windows.length ? more('Which window was open', bars(windows.map(([k, v]) => [nice(k), v, num(v)]))) : ''),
      card('How far players get', drop && drop[1] ? `Biggest step down: ${num(drop[1])} of ${many(drop[2], 'player')} have not reached ${drop[0].replace('Page', 'page')} yet.` : 'Players who reached each page.', bars(reach.slice(0, 20).map(([k, v]) => [k, v, pct(v, n), `${k}: ${many(v, 'player')} of ${num(n)}`]), n), reach.length > 20 ? more('Later pages', bars(reach.slice(20).map(([k, v]) => [k, v, pct(v, n)]), n)) : ''),
      card('The first steps of new players', fresh.length ? `Of ${many(fresh.length, 'new player')}, how many did each of these.` : 'No new players in this time.', fresh.length ? bars(steps.map(([k, v]) => [k, v, pct(v, fresh.length), `${k}: ${num(v)} of ${num(fresh.length)}`]), fresh.length) : ''),
      card('What they use, and what they ignore', 'Players who opened it at least once. The bottom of the list is what nobody finds or wants.', bars(uses.map(([k, v]) => [k, v, pct(v, n), `${k}: ${many(v, 'player')} of ${num(n)}`]), n)),
      dungeons.length ? card('Dungeons', '', table(['Dungeon', 'Runs', 'Won', 'Lost'], dungeons.map(d => [nice(d[0]), num(d[1]), pct(d[2], d[1]), num(d[3])]))) : '',
      card('Shop', '', goods.length ? table(['Product', 'Looked at the price', 'Bought', 'Stopped halfway'], goods.map(g => [nice(g[0]), ...g.slice(1).map(num)])) : nobody('Nobody tapped a product yet.')),
      card('Trouble', 'Signed out, crashed, too hot.', table(['What', 'Players', 'Times'], TROUBLE.map(([k, name]) => [name, num(who[k] || 0), num(ev[k] || 0)]))))) return;
  }
  const KINDS = { Everybody: () => true, 'Stopped playing': gone, Stuck: stuck, 'Signed out': p => p.ev.signout, 'Had trouble': p => p.ev.lost || p.ev.error || p.ev.signin_fail || p.ev.sync_fail || p.ev.hot, Paid: p => p.paid }; let kind = 'Everybody', shown = 50;
  async function who(k = kind, most = 50) {
    kind = k in KINDS ? k : 'Everybody'; shown = most; const t = turn(), list = gather(await rows()).sort((a, b) => a.seen === b.seen ? b.best - a.best : a.seen < b.seen ? 1 : -1), hit = list.filter(KINDS[kind]), part = hit.slice(0, shown), names = await ask(part.map(p => 'ranks/' + p.u));
    const lost = p => Object.entries(p.lv).map(([s, o]) => [+s.slice(1), o.d + o.f]).sort((a, b) => b[1] - a[1])[0];
    put(t, el('h2', { textContent: 'Who' }), controls('Who'), el('div', { className: 'controls' }, ...Object.keys(KINDS).map(x => el('button', { type: 'button', className: 'small', 'aria-pressed': String(x === kind), textContent: `${x} (${num(list.filter(KINDS[x]).length)})`, on: { click: () => show('Who', x) } }))),
      soft({ 'Stopped playing': 'Not seen for three days or more.', Stuck: 'No new best stage on the last three days they played.', 'Signed out': 'Signed out of their account in this time.', 'Had trouble': 'A crash, an error, a failed sign-in or save, or a hot phone.' }[kind] || 'Tap a name to see the player, write a letter, mute or ban.'),
      hit.length ? table(['Player', 'Last seen', 'Best', 'Pen', 'Days', 'Time', 'Lost most at', 'Left the game at'], part.map((p, i) => { const l = lost(p); return [el('button', { type: 'button', className: 'name', textContent: (names[i]?.n || 'Player ' + p.u.slice(0, 6)) + (p.paid ? ' (paid)' : ''), on: { click: () => show('Players', p.u) } }), short(p.seen), stage(p.best), num(p.pen), num(p.days.length), mins(p.sec), l && l[1] ? `${stage(l[0])}, ${many(l[1], 'time')}` : '', spot(p.last)]; })) : nobody('Nobody here.'),
      hit.length > shown ? button('Show more', () => { show('Who', kind, shown + 50); }) : '');
  }
  return { numbers, who };
}
