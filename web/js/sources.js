// The Sources page: each site, how its last search went, and how many Google searches are left.
import { $, ago, api, change, copy, keepFresh, quietly, say, showBalance, waiting } from './common.js';

const ABOUT = {
  'LinkedIn, Indeed, Naukri via Google': ['Google search', 'One search each time, taking turns through your cities and skills. Uses your SerpApi limit.'],
  TokyoDev: ['Job board, Japan', 'Python jobs on tokyodev.com'],
  'Japan Dev': ['Job board, Japan', 'New jobs on japan-dev.com'],
  Himalayas: ['Remote jobs', 'Python jobs open to India or Japan on himalayas.app'],
  'Hacker News': ['Monthly thread', 'The "Who is hiring?" posts on news.ycombinator.com'],
  'Remote OK': ['Remote jobs', 'Python jobs on remoteok.com'],
  Remotive: ['Remote jobs', 'Python jobs on remotive.com. Read at most every 6 hours.'],
  Jobicy: ['Remote jobs', 'Python jobs on jobicy.com. Read at most every 6 hours.'],
};

let shown = '';

async function load() {
  let data;
  try { data = await waiting($('#sites'), api('sources')); } catch (e) { say(e.message); return; }
  $('#running').textContent = data.running ? 'A search is running now.' : 'Searched by themselves, every 3 hours.';
  const now = JSON.stringify(data) + Math.floor(Date.now() / 60000); // also each minute, for the times
  if (now === shown) return;
  shown = now;
  $('#sites').replaceChildren(...data.sites.map((site) => {
    const card = copy('site-card'), [kind, about] = ABOUT[site.source] || ['Site', ''], button = $('.switch', card), balance = site.google;
    $('.kind', card).textContent = kind;
    $('h2', card).textContent = site.source;
    $('.about', card).textContent = about;
    card.classList.toggle('paused', site.paused);
    button.setAttribute('aria-checked', !site.paused);
    button.setAttribute('aria-label', `Search ${site.source}`);
    button.addEventListener('click', () => change('pause', { site: site.source, paused: !site.paused }, button));
    $('.balance', card).hidden = !balance;
    if (balance) showBalance($('.balance', card), balance);
    $('.error', card).textContent = /TimeoutError|URLError|timed out/.test(site.error) ? 'The site did not answer last time. It is tried again in the next search.' : site.error;
    $('.when', card).textContent = site.at ? `Last checked ${ago(site.at)}` : 'Not checked yet';
    $('.found', card).textContent = site.paused ? 'Paused' : [site.at && !site.error && `${site.found} read`, `${site.fits} ${site.fits === 1 ? 'fits' : 'fit'} your rules`].filter(Boolean).join(', ');
    return card;
  }));
}

export function startSources() {
  keepFresh(load);
  api('balance').then(() => quietly(load)).catch(() => {}); // the searches that are left, fresh from SerpApi
}
