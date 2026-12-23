// What is shown on every page: the sidebar, the numbers, the switches and the "Run search now" buttons.
import { $, $$, ago, api, change, count, keepFresh, quietly, say } from './common.js';

let searching = false, again, counts;

async function load() {
  let s;
  try { s = await api('status'); } catch { return; } // the page itself says what is wrong
  const on = s.switches.auto_send;
  const text = (id, value) => { document.getElementById(id).textContent = value; };

  for (const button of $$('.switch[data-setting]')) button.setAttribute('aria-checked', s.switches[button.dataset.setting]);
  $('#side-dot').classList.toggle('on', on);
  text('side-text', on ? 'On. Matching jobs are emailed after each search.' : 'Off. Nothing is emailed until you press Send application.');
  text('side-used', s.most_searches ? `${s.searches} / ${s.most_searches}` : 'Off');
  $('[data-meter]').style.width = `${s.most_searches ? Math.min(100, (s.searches / s.most_searches) * 100) : 0}%`;
  $('#bar-auto').classList.toggle('good', on);
  text('bar-auto', on ? 'Auto on' : 'Auto off');
  text('nav-jobs', s.jobs.ready + s.jobs.review || '');
  text('nav-sources', s.sites);

  // While a search runs: a turning circle on the button, and a look every 3 seconds whether it is done
  for (const button of $$('[data-scan]')) {
    button.disabled = s.running;
    button.classList.toggle('searching', s.running);
    $('span', button).textContent = s.running ? `Searching… ${s.doing || ''}`.trim() : 'Run search now';
    button.title = s.running && s.doing ? `Reading ${s.doing}` : '';
  }
  // Each job is saved as soon as it is found: while the search runs, the list shows it as soon as the numbers change
  const now = JSON.stringify(s.jobs);
  if (s.running && counts && now !== counts) quietly(() => document.dispatchEvent(new Event('changed')));
  counts = now;
  clearTimeout(again);
  if (s.running) again = setTimeout(() => quietly(load), 3000);
  if (searching && !s.running) {
    say('Search finished.');
    setTimeout(() => quietly(() => document.dispatchEvent(new Event('changed'))));
  }
  searching = s.running;

  text('last-search', s.running ? 'Searching now' : s.last_search ? `Last search ${ago(s.last_search)}` : 'No search yet');
  text('n-total', s.jobs.found);
  text('n-today', `+${s.today} today`);
  text('n-ready', s.jobs.ready);
  text('n-applied', s.jobs.applied);
  text('n-day', `${s.sent + s.clicked} in 24 h`);
  text('n-review', s.jobs.review);
  text('used', `${count(s.sent, 'email')} sent`);
  text('used-searches', `${s.searches} today`);

  $('#problems').hidden = !s.problems.length;
  $('#problems ul').replaceChildren(...s.problems.map((problem) => Object.assign(document.createElement('li'), { textContent: problem })));
}

export function startStatus() {
  for (const button of $$('.switch[data-setting]')) {
    button.addEventListener('click', () => {
      const key = button.dataset.setting, on = button.getAttribute('aria-checked') !== 'true';
      if (key === 'auto_send' && on && !confirm('Turn on automatic applying? Matching jobs will be emailed by themselves after each search.')) return;
      change('switch', { key, on }, button);
    });
  }
  for (const button of $$('[data-scan]')) {
    button.addEventListener('click', () => change('scan', {}, button));
  }
  keepFresh(load);
}
