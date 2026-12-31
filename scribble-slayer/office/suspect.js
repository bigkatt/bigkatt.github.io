// Who is further than somebody can be who plays fair. Used by the page "Watch" and, copied by publish.mjs, by the email alert (alert.gs). It only points somebody out; Kevin decides.
// PACE: the fastest honest player the balance tests ever made (buys and skips everything), at the end of each day. From Tools/days on the version named here.
// sec100 and sec200 are NOT from that run (it opens the game for hours): the least for somebody who looks in for 15 minutes a day, 10-10 on day 12 and Middle School done on day 43.
export const PACE = { version: '0.14.10, 31 December 2026, highest of 0.14.6 and 0.14.10, events on and off', days: [1, 2, 3, 5, 7, 10, 14, 21, 30, 45, 60, 90, 120, 180], best: [67, 78, 85, 95, 98, 100, 130, 143, 169, 206, 212, 299, 347, 378], pen: [10, 12, 13, 15, 16, 18, 20, 23, 26, 30, 34, 43, 50, 50], pw: [4791, 6438, 7372, 8266, 8593, 9367, 27234, 42699, 115452, 402924, 757717, 6496905, 51219311, 78088211], rise: 22, sec100: 10000, sec200: 38000 };
const ROOM = { best: 1.15, pen: 1.12, pw: 2 }, CLEAR = { best: 1.5, pen: 1.4, pw: 6 };
const date = d => Date.UTC(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6, 8));
/** The most for this day of play, between two lines of the table. */
export function limit(what, d) { const x = PACE.days, y = PACE[what]; if (d <= x[0]) return y[0]; for (let i = 1; i < x.length; i++) if (d <= x[i]) return y[i - 1] + (y[i] - y[i - 1]) * (d - x[i - 1]) / (x[i] - x[i - 1]); return y[y.length - 1] * d / x[x.length - 1]; }
/** The first day on which the fastest honest player gets there. */
export function dayOf(what, v) { for (let d = 1; d < 2000; d++) if (limit(what, d) >= v) return d; return 2000; }
/** A ranking entry read like a day of the statistics: for everybody who said no to being counted. Entries before 0.14.7 have no first day, they can't be judged alone. */
export function asRow(rank) { return rank && rank.f && rank.at ? { d: new Date(rank.at).toISOString().slice(0, 10).replaceAll('-', ''), first: String(rank.f), best: rank.st || 1, pen: rank.lv || 0, pw: rank.pw || 0, tot: rank.t } : null; }
/**
 * row: one player's newest day from "stats"; rank: the entry in the rankings; watch: the note about a program; fine: "looked at, all right" up to these values. words: how a stage is written.
 * Gives [{ hard, text }]. hard: not possible by a wide margin.
 */
export function suspect({ row, rank, watch, fine } = {}, words = String) {
  row = row || asRow(rank); const out = [], add = (hard, text) => out.push({ hard, text }), big = n => Math.round(n).toLocaleString('en-US');
  if (row) {
    // One day more than counted: the first day may be short, and days change at midnight UTC.
    const d = Math.max(1, Math.round((date(row.d) - date(row.first || row.d)) / 864e5) + 1), days = d === 1 ? 'on the first day' : `on day ${d}`, seen = { best: Math.max(row.best || 0, rank && rank.st || 0), pen: Math.max(row.pen || 0, rank && rank.lv || 0), pw: Math.max(row.pw || 0, rank && rank.pw || 0) };
    const known = { best: fine ? fine.best * 1.1 : 0, pw: fine ? fine.pw * 1.5 : 0, pen: 0 };
    for (const [k, name, show] of [['best', 'Stage', words], ['pen', 'Pen level', big], ['pw', 'Power', big]]) { const v = seen[k], l = limit(k, d + 1); if (v <= l * ROOM[k] || v <= known[k] || k === 'pen' && fine) continue; const at = dayOf(k, v); add(v > l * CLEAR[k], `${name} ${show(v)} ${days}. The fastest fair player gets there ${at >= 2000 ? 'never' : 'about day ' + at}.`); }
    if (row.b0 && d > 3) { const up = row.best - row.b0; if (up > PACE.rise * 1.5 && row.best > known.best) add(up > PACE.rise * 3, `${big(up)} stages in one day. More than ${big(PACE.rise)} is not normal after the third day.`); }
    if (row.pw0 && d > 3 && row.pw > row.pw0 * 5 && row.pw > 1e4 && row.pw > known.pw) add(row.pw > row.pw0 * 15, `Power went from ${big(row.pw0)} to ${big(row.pw)} in one day.`);
    for (const [s, k] of [[200, 'sec200'], [100, 'sec100']]) if (seen.best >= s && row.tot != null) { if (row.tot < PACE[k] * .7 && seen.best > known.best) add(row.tot < PACE[k] * .3, `Stage ${words(s)} after ${(row.tot / 3600).toFixed(1)} hours of play. Even a quick fair player needs about ${(PACE[k] / 3600).toFixed(1)}.`); break; }
    if (rank && row.best && rank.st > row.best + 30 && rank.at && date(row.d) + 864e5 > rank.at) add(true, `The rankings say stage ${words(rank.st)}, the game counted ${words(row.best)}.`);
  }
  if (watch && !(fine && fine.at >= watch.at)) { const n = { awake: 'a whole day of taps without a break', interval: 'a hundred taps in a row at exactly the same speed', spot: 'two hundred taps in a row on exactly the same spot' }; add(false, 'Taps like a program: ' + String(watch.signs || '').split(' ').map(s => n[s] || s).join(', ') + '.'); }
  return out;
}
