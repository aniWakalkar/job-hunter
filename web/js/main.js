// Starts the page that belongs to the address, and runs the menu and the windows over the page.
import { $, $$, api, say, waiting } from './common.js';
import { startHistory } from './history.js';
import { startJobs } from './jobs.js';
import { startSettings } from './settings.js';
import { startSources } from './sources.js';
import { startStatus } from './status.js';

const PAGES = { '/': ['jobs', startJobs], '/history': ['history', startHistory], '/sources': ['sources', startSources], '/settings': ['settings', startSettings] };
const [id, start] = PAGES[location.pathname];
const link = $(`aside a[href="${location.pathname}"]`);
link.setAttribute('aria-current', 'page');
document.getElementById(id).hidden = false;
startStatus();
start();

// ---------- menu on a phone ----------
function drawer(open) {
  document.body.classList.toggle('open', open);
  $('#menu').setAttribute('aria-expanded', open);
  (open ? link : $('#menu')).focus();
}
$('#menu').addEventListener('click', () => drawer(true));
$('#close-menu').addEventListener('click', () => drawer(false));
$('#shade').addEventListener('click', () => drawer(false));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && document.body.classList.contains('open')) drawer(false); });

$('#logout').addEventListener('click', async (e) => {
  try { await waiting(e.currentTarget, api('logout', {})); } catch (error) { say(error.message); return; }
  location.href = '/'; // now the password page
});

// ---------- windows over the page ----------
for (const box of $$('dialog')) {
  for (const button of $$('[data-close]', box)) button.addEventListener('click', () => box.close());
}
$('#drawer').addEventListener('click', (e) => { if (e.target === $('#drawer')) $('#drawer').close(); }); // pressed beside it

// ---------- dropdowns ----------
// A list opens below its field. When there is little room there, the page moves up first.
for (const select of $$('select')) {
  select.addEventListener('pointerdown', () => {
    if (innerHeight - select.getBoundingClientRect().bottom < 260) select.scrollIntoView({ block: 'center' });
  });
}
