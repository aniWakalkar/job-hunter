// The Applied history page: a calendar, and the jobs that were applied to on the chosen day.
import { $, $$, api, count, jobCard, say, waiting } from './common.js';

const pad = (n) => String(n).padStart(2, '0');
// Dates are texts like 2026-12-20. Noon in UTC is the same day in every place that matters here.
const inWords = (day, options) => new Date(day + 'T12:00:00Z').toLocaleDateString('en-GB', { timeZone: 'UTC', ...options });

let data, showing = '';

async function load(query) {
  try { data = await waiting($('#day-jobs'), api('history?' + query)); } catch (e) { say(e.message); return; }
  history.replaceState(null, '', '/history?' + (data.day ? 'day=' + data.day : 'month=' + data.month));
  showCalendar();
  showDay();
}

function otherMonth(step) {
  const [year, month] = data.month.split('-').map(Number), d = new Date(Date.UTC(year, month - 1 + step, 1));
  load(`month=${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}`);
}

function showCalendar() {
  $('#month-name').textContent = inWords(data.month + '-01', { month: 'long', year: 'numeric' });
  const [year, month] = data.month.split('-').map(Number);
  const empty = (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7; // days before the 1st, in a week that starts on Monday
  const last = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const cells = Array.from({ length: empty }, () => document.createElement('td'));
  for (let n = 1; n <= last; n++) {
    const day = `${data.month}-${pad(n)}`, td = document.createElement('td');
    if (day in data.days) {
      const button = document.createElement('button'), jobs = document.createElement('small');
      jobs.textContent = count(data.days[day], 'job');
      button.append(n, jobs);
      button.setAttribute('aria-label', `${inWords(day, { day: 'numeric', month: 'long' })}: ${count(data.days[day], 'job')}`);
      button.setAttribute('aria-pressed', day === data.day);
      button.addEventListener('click', () => load('day=' + day));
      td.append(button);
    } else td.textContent = n;
    cells.push(td);
  }
  const weeks = [];
  while (cells.length) {
    const tr = document.createElement('tr');
    tr.append(...cells.splice(0, 7));
    weeks.push(tr);
  }
  $('#days').replaceChildren(...weeks);
}

function showDay() {
  $('#day').hidden = !data.day;
  $('#no-applied').hidden = Boolean(data.day);
  if (!data.day) return;
  const fits = (job, who) => !who || (who === 'auto') === (job.how === 'auto');
  $('#day-name').textContent = inWords(data.day, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  $('#day-count').textContent = `${data.jobs.length} applied`;
  for (const button of $$('#show button')) {
    button.setAttribute('aria-pressed', button.value === showing);
    $('span', button).textContent = data.jobs.filter((job) => fits(job, button.value)).length;
  }
  const cards = data.jobs.filter((job) => fits(job, showing)).map((job) => jobCard(job, true));
  $('#day-jobs').replaceChildren(...cards);
  if (!cards.length) $('#day-jobs').textContent = 'No applications to show for this day.';
}

export function startHistory() {
  $('#month-before').addEventListener('click', () => otherMonth(-1));
  $('#month-after').addEventListener('click', () => otherMonth(1));
  for (const button of $$('#show button')) button.addEventListener('click', () => { showing = button.value; showDay(); });
  load(location.search.slice(1));
  document.addEventListener('changed', () => load(location.search.slice(1)));
}
