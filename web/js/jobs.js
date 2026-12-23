// The Jobs page. The chosen filters are kept in the address, so they are still there after a refresh.
import { $, $$, COUNTRIES, api, count, jobCard, keepFresh, say, waiting } from './common.js';

// Chosen when the page opens, and after a reset. Jobs that give no salary or experience are always shown.
const DEFAULTS = { salary_min: '5', exp: '3' };
const SALARY = ['salary_min', 'salary_max'];
const FILTERS = ['country', 'state', 'city', 'salary', ...SALARY, 'exp'];
const UNITS = { india: 'LPA', japan: 'M yen' };

const chosen = new URLSearchParams(location.search);
const get = (name) => chosen.get(name) || '';
if (!get('salary') && !SALARY.some(get)) chosen.set('salary_min', DEFAULTS.salary_min);
if (!get('exp')) chosen.set('exp', DEFAULTS.exp);
chosen.delete('unstated'); // from an older address

let own = false; // typing a minimum and maximum, instead of the list
let shown = '', request = 0, places; // places: { india: { state: [cities] }, japan: ... }

// What is in the address: the defaults are left out
function address() {
  const short = new URLSearchParams(chosen);
  if (!get('salary') && !get('salary_max') && get('salary_min') === DEFAULTS.salary_min) short.delete('salary_min');
  if (get('exp') === DEFAULTS.exp) short.delete('exp');
  return short;
}
const filtered = () => FILTERS.some((name) => address().has(name));

function choose(changes) {
  for (const [name, value] of Object.entries(changes)) if (value) chosen.set(name, value); else chosen.delete(name);
  history.replaceState(null, '', address().size ? '/?' + address() : '/');
  showFilters();
  load();
}

async function load() {
  const mine = ++request;
  let data;
  try { data = await waiting($('#results'), api('jobs?' + chosen)); } catch (e) { if (mine === request) say(e.message); return; }
  const now = chosen + JSON.stringify(data);
  if (mine !== request || (now === shown && !$('#job-list button:disabled'))) return; // a newer choice was made, or nothing changed
  shown = now;
  show(data);
}

// ---------- filters ----------
const names = (list) => [...list].sort().map((name) => new Option(name, name));

// lists: { india: [names], japan: [names] }. With one country its names are shown as they are, otherwise below the country.
function fill(name, label, lists, extra) {
  const select = $(`[name=${name}]`), all = Object.entries(lists);
  select.replaceChildren(new Option(`${label}: All`, ''), ...all.flatMap(([country, list]) => {
    if (all.length === 1) return names(list);
    const group = document.createElement('optgroup');
    group.label = COUNTRIES[country];
    group.append(...names(list));
    return [group];
  }), ...extra.map(([value, text]) => new Option(text, value)));
  if (get(name) && ![...select.options].some((o) => o.value === get(name))) select.append(new Option(get(name), get(name)));
  select.value = get(name);
}

function salaryProblem() {
  const [min, max] = SALARY.map((name) => $(`[name=${name}]`).value);
  return min && max && Number(min) > Number(max) ? 'The lowest salary is more than the highest.' : '';
}

// Typed numbers are used a moment after the last key
let typing;
function typed() {
  clearTimeout(typing);
  typing = setTimeout(() => {
    const [salary_min, salary_max] = SALARY.map((name) => $(`[name=${name}]`).value);
    if (salaryProblem()) showFilters();
    else choose({ salary: salary_min || salary_max ? '' : 'all', salary_min, salary_max });
  }, 400);
}

// A list of amounts, or two boxes to type in. The same amounts for every country: LPA in India, million yen in Japan.
function showSalary(country) {
  const list = $('#salary'), [min, max] = SALARY.map(get);
  for (const option of $$('[data-amount]', list)) {
    option.textContent = `${option.value}${{ india: ' LPA', japan: 'M yen' }[country] || ''} or more`;
  }
  const listed = !max && (!min || [...list.options].some((o) => o.value === min));
  const boxes = own || !listed;
  list.hidden = boxes;
  $('.range').hidden = !boxes;
  list.value = boxes ? 'own' : get('salary') || min || 'all';
  $('#unit').textContent = UNITS[country] || '';
  for (const name of SALARY) {
    const input = $(`[name=${name}]`);
    if (input !== document.activeElement) input.value = get(name); // not while someone is typing in it
  }
  $('#range-hint').textContent = boxes ? salaryProblem() : '';
  $('#range-hint').hidden = !$('#range-hint').textContent;
  $('#units').hidden = Boolean(country) || !(min || max || boxes);
}

function chooseSalary(value) {
  own = value === 'own';
  if (own) {
    choose({ salary: get('salary_min') ? '' : 'all' });
    $('[name=salary_min]').focus();
  } else if (value === 'all' || value === 'none') choose({ salary: value, salary_min: '', salary_max: '' });
  else choose({ salary: '', salary_min: value, salary_max: '' });
}

function showFilters() {
  const country = get('country'), state = get('state');
  const here = Object.entries(places).filter(([name]) => !country || name === country);
  for (const button of $$('#country button')) button.setAttribute('aria-pressed', button.value === country);
  fill('state', 'State', Object.fromEntries(here.map(([name, states]) => [name, Object.keys(states)])), [['Remote', 'Remote'], ['none', 'No state given']]);
  // With a state: only its cities
  const cities = here.map(([name, states]) => [name, state ? states[state] || [] : Object.values(states).flat()]).filter(([, list]) => list.length);
  fill('city', 'City', Object.fromEntries(cities), state === 'Remote' ? [] : [['none', 'No city given']]);

  showSalary(country);
  $('[name=exp]').value = get('exp');

  // "No salary given" is not the same as "All", so say what is shown
  const missing = [['state', 'state'], ['city', 'city'], ['salary', 'salary'], ['exp', 'experience']].filter(([name]) => get(name) === 'none').map(([, text]) => text);
  $('#missing').textContent = `Showing only jobs that do not mention the ${missing.join(' or the ')}.`;
  $('#missing').hidden = !missing.length;
  $('.pill-row .link').hidden = !filtered();
  for (const button of $$('#tabs button')) button.setAttribute('aria-pressed', button.value === (get('tab') || 'all'));
}

// ---------- jobs ----------
function show(data) {
  for (const button of $$('#tabs button')) $('span', button).textContent = data.counts[button.value];
  $('#job-list').replaceChildren(...data.jobs.map((job) => jobCard(job, true)));

  // How many of the saved jobs the filters leave out
  const { total, saved } = data;
  const out = get('tab') === 'rejected';
  $('#about-out').hidden = !out; // there the reason is on each card
  $('#silent').hidden = out || total === saved;
  $('#silent span').textContent = `Showing ${total} of ${count(saved, 'job')}. ${saved - total} ${saved - total === 1 ? 'does' : 'do'} not fit the filters.`;

  const some = filtered() || total < saved;
  $('#no-jobs').hidden = data.jobs.length > 0;
  $('#no-jobs h3').textContent = some ? 'No jobs match these filters' : 'No jobs here yet';
  $('#no-jobs p').textContent = some ? 'Reset the filters, or choose "All" for salary and experience, to see more jobs.' : 'Press "Run search now" to look for jobs. New ones also appear here by themselves.';
  $('#no-jobs [data-reset]').hidden = !filtered();
  $('#job-foot').textContent = data.total > data.jobs.length ? `Showing the newest ${data.jobs.length} of ${data.total}.` : '';
}

export async function startJobs() {
  try { places = await waiting($('#results'), api('places')); } catch (e) { say(e.message); return; }
  showFilters();
  for (const button of $$('#country button')) button.addEventListener('click', () => choose({ country: button.value, state: '', city: '' }));
  $('[name=state]').addEventListener('change', (e) => choose({ state: e.target.value, city: '' }));
  $('[name=city]').addEventListener('change', (e) => choose({ city: e.target.value }));
  $('#salary').addEventListener('change', (e) => chooseSalary(e.target.value));
  $('#list').addEventListener('click', () => { clearTimeout(typing); chooseSalary(DEFAULTS.salary_min); });
  for (const name of SALARY) $(`[name=${name}]`).addEventListener('input', () => { own = true; typed(); });
  $('[name=exp]').addEventListener('change', (e) => choose({ exp: e.target.value }));
  for (const button of $$('#tabs button')) button.addEventListener('click', () => choose({ tab: button.value === 'all' ? '' : button.value }));
  for (const button of $$('[data-reset]')) {
    button.addEventListener('click', () => { own = false; choose({ ...Object.fromEntries(FILTERS.map((name) => [name, ''])), ...DEFAULTS }); });
  }
  keepFresh(load);
}
