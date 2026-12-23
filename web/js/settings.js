// The Settings page: the rules, daily limits, resumes and email formats. The switches are in status.js.
import { $, $$, api, change, count, dateTime, say, showBalance, waiting } from './common.js';

const MAX_RESUME = 5_000_000;
const limits = $$('.limit-form').map((form) => ({
  form, name: form.dataset.limit, slider: $('[type=range]', form), number: $('[type=number]', form),
  typed: false, // a limit that is not saved yet must not be replaced
}));

// ---------- rules ----------
const rules = $('#rules');
let allCities = [], cities = [], changed = false; // changed: rules that are not saved yet must not be replaced

function showCities() {
  const add = document.createElement('select');
  add.setAttribute('aria-label', 'Add a city');
  add.append(new Option('Add a city', ''), ...allCities.filter((c) => !cities.includes(c)).map((c) => new Option(c, c)));
  add.addEventListener('change', () => { cities = [...cities, add.value]; changed = true; showCities(); });
  $('#cities').replaceChildren(...cities.map((city) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-label', `Remove ${city}`);
    button.append(city, $('#close-menu svg').cloneNode(true)); // the cross
    button.addEventListener('click', () => { cities = cities.filter((c) => c !== city); changed = true; showCities(); });
    return button;
  }), add);
}

function showRules(data) {
  const r = data.rules;
  $('#rules-short').replaceChildren(...[
    `India: ${r.india_min} to ${r.india_max} LPA, ${r.exp_min} to ${r.exp_max} years`, `Japan: ${r.japan_min} million yen or more, up to ${r.japan_exp_max} years`,
    `Posted in the last ${count(r.age, 'day')}`, `${count(r.cities.length, 'city', 'cities')} or remote`, `Same address again after ${count(r.again, 'day')}`,
  ].map((text) => Object.assign(document.createElement('span'), { className: 'tag', textContent: text })));
  if (changed) return;
  allCities = data.cities;
  cities = data.rules.cities;
  for (const input of $$('input', rules)) input.value = data.rules[input.name];
  showCities();
}

async function saveRules(e) {
  e.preventDefault();
  const form = Object.fromEntries($$('input', rules).map((input) => [input.name, input.value]));
  try {
    const { message } = await waiting(e.submitter ?? rules, api('rules', { ...form, cities }));
    changed = false;
    say(message);
    document.dispatchEvent(new Event('changed'));
  } catch (error) { say(error.message); } // what was typed stays
}

// ---------- everything ----------
async function load() {
  let data;
  try { data = await api('settings'); } catch (e) { say(e.message); return; }
  showRules(data);
  for (const l of limits) {
    l.slider.max = l.number.max = data[l.name].most;
    if (!l.typed) l.slider.value = l.number.value = data[l.name].limit;
  }
  for (const part of $$('#resumes [data-country]')) {
    const at = data.resumes[part.dataset.country];
    $('.sub', part).textContent = at ? `Replaced on ${dateTime(at)}` : 'The original one is in use';
  }
  for (const part of $$('#emails .email')) $('.sub', part).textContent = data.templates[$('button', part).value] || 'Not written yet';
}

// The searches of this month, fresh from SerpApi
async function loadMonth() {
  try {
    showBalance($('#month .balance'), await waiting($('#month'), api('balance')));
    $('#month .balance').hidden = false;
  } catch (e) {
    $('#left').textContent = e.message;
    $('#left').hidden = false;
  }
}

// ---------- email formats ----------
const editor = $('#editor'), form = $('form', editor);
let name;

async function edit(button) {
  let email;
  name = button.value;
  try { email = await waiting(button, api('template?name=' + name)); } catch (e) { say(e.message); return; }
  $('#e-title').textContent = $('b', button.parentElement).textContent;
  $('#e-problem').hidden = true;
  form.elements.subject.value = email.subject;
  form.elements.body.value = email.body;
  editor.showModal();
}

async function save(e) {
  e.preventDefault();
  try {
    const { message } = await waiting(e.submitter ?? form, api('template', { name, subject: form.elements.subject.value, body: form.elements.body.value }));
    editor.close();
    say(message);
    load();
  } catch (error) { // the window stays open, so no typing is lost
    $('#e-problem').textContent = `Not saved. ${error.message}`;
    $('#e-problem').hidden = false;
    $('.dialog-body', editor).scrollTop = 0;
  }
}

export function startSettings() {
  rules.addEventListener('input', () => { changed = true; });
  rules.addEventListener('submit', saveRules);
  for (const l of limits) {
    l.slider.addEventListener('input', () => { l.number.value = l.slider.value; l.typed = true; });
    l.number.addEventListener('input', () => { l.slider.value = l.number.value; l.typed = true; });
    l.form.addEventListener('submit', async (e) => { e.preventDefault(); l.typed = false; await change('limit', { [l.name]: l.number.value }, e.submitter); });
  }

  for (const part of $$('#resumes [data-country]')) {
    const input = $('input', part), country = part.dataset.country;
    input.addEventListener('change', async () => {
      const file = input.files[0];
      if (!file) return;
      if (file.size > MAX_RESUME) say('That file is larger than 5 MB. Your resume was not changed.');
      else if (confirm(`Use "${file.name}" for all ${country === 'india' ? 'India' : 'Japan'} jobs from now on?`)) await waiting(part, change('resume?country=' + country, file));
      input.value = '';
    });
  }

  for (const button of $$('#emails button')) button.addEventListener('click', () => edit(button));
  form.addEventListener('submit', save);
  load();
  loadMonth();
  document.addEventListener('changed', load);
}
