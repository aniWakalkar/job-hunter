// Used by every page: talking to backend/tracker.py, messages, dates, job cards, and opening a job.

export const $ = (selector, from = document) => from.querySelector(selector);
export const $$ = (selector, from = document) => [...from.querySelectorAll(selector)];
export const copy = (id) => document.getElementById(id).content.firstElementChild.cloneNode(true); // a <template> from index.html

// ---------- loaders ----------
// What takes longer than a moment shows that it is busy. What the page does by itself, such as looking for new jobs, stays quiet.
const MOMENT = 150;
let quiet = false, active = 0, line;

export function quietly(work) {
  quiet = true;
  try { work(); } finally { quiet = false; }
}

function progress(step) { // the line at the top of the screen
  active += step;
  clearTimeout(line);
  if (active) line = setTimeout(() => { $('#progress').hidden = false; }, MOMENT);
  else $('#progress').hidden = true;
}

// Marks a button or a part of the page as busy until the promise is done. style.css draws the turning circle.
const busy = new WeakMap(); // element: how many things it waits for
export function waiting(element, promise) {
  if (quiet) return promise;
  busy.set(element, (busy.get(element) || 0) + 1);
  const start = setTimeout(() => element.setAttribute('aria-busy', 'true'), MOMENT);
  return promise.finally(() => {
    clearTimeout(start);
    busy.set(element, busy.get(element) - 1);
    if (!busy.get(element)) element.removeAttribute('aria-busy');
  });
}

// ---------- tracker.py ----------
// Without data it reads, with data it changes something. Fails with the message of tracker.py.
export async function api(path, data) {
  if (quiet) return ask(path, data);
  progress(1);
  try { return await ask(path, data); } finally { progress(-1); }
}

async function ask(path, data) {
  let answer;
  try {
    answer = await fetch('/api/' + path, data === undefined ? {} : { method: 'POST', headers: { 'X-Tracker': '1' }, body: data instanceof Blob ? data : JSON.stringify(data),
      keepalive: !(data instanceof Blob) }); // also arrives when a phone leaves this page for the posting
  } catch { throw new Error('No connection. Check your internet and try again.'); }
  if (answer.status === 401) { location.reload(); return new Promise(() => {}); } // signed out: shows the password page
  const content = await answer.json().catch(() => ({ message: 'The tracker is not answering. Try again in a minute.' }));
  if (!answer.ok) throw new Error(content.message);
  return content;
}

// A message in the corner. It stays longer when there is more to read.
let hide;
export function say(text) {
  $('#toast').textContent = text;
  clearTimeout(hide);
  hide = setTimeout(() => { $('#toast').textContent = ''; }, 3000 + text.length * 50);
}

// Do something that changes data, and say what came of it. Everything on the page is then loaded again.
// button: what was pressed. It cannot be pressed again until this is done.
export async function change(path, data, button) {
  let worked = true;
  const work = api(path, data);
  if (button) {
    button.disabled = true;
    waiting(button, work).catch(() => {});
  }
  try { say((await work).message); } catch (e) { say(e.message); worked = false; }
  document.dispatchEvent(new Event('changed'));
  // The card of a job is replaced by a new one, so there the button stays off
  if (button && !(worked && button.closest('.job'))) button.disabled = false;
  return worked;
}

// Run now, after every change, and every 15 seconds while the page is visible and nothing is open.
export function keepFresh(load) {
  const refresh = () => { if (!document.hidden && !$('dialog[open]')) quietly(load); };
  load();
  setInterval(refresh, 15000);
  document.addEventListener('visibilitychange', refresh);
  document.addEventListener('changed', load);
}

// ---------- texts ----------
export const COUNTRIES = { india: 'India', japan: 'Japan' };
const LABELS = {
  sent: 'Applied', clicked: 'Applied by link', sending: 'Sending', uncertain: 'Check Sent folder', failed: 'Failed', ready: 'Ready',
  review: 'Check first', no_email: 'No email', rejected: 'Filtered out', skipped: 'Skipped',
};
const format = (options) => (seconds) => (seconds ? new Date(seconds * 1000).toLocaleString('en-GB', { timeZone: 'Asia/Kolkata', hourCycle: 'h23', ...options }) : 'Unknown');
export const dateTime = format({ day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
const day = format({ day: 'numeric', month: 'short' });
export const time = format({ hour: '2-digit', minute: '2-digit' });
export const count = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;

export function ago(seconds) {
  const minutes = Math.floor((Date.now() / 1000 - seconds) / 60);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  return minutes < 1440 ? `${Math.floor(minutes / 60)} h ago` : `${count(Math.floor(minutes / 1440), 'day')} ago`;
}

export function salary({ salary_low: low, salary_high: high, country }) {
  if (!high) return '';
  const [sign, unit, size] = country === 'india' ? ['₹', 'LPA', 1e5] : ['¥', 'million yen', 1e6];
  const show = (n) => (n / size).toFixed(1).replace('.0', '');
  return `${sign}${low === high ? '' : show(low) + ' to '}${show(high)} ${unit}`;
}

// The searches of this month at SerpApi, in Sources and in Settings. Its month starts on the day of renewal.
export function showBalance(box, { left, month, renews }) {
  const used = Math.max(0, month - left);
  $('.left-now', box).textContent = left;
  $('.left-now', box).classList.toggle('few', left < month / 10);
  $('.meter div', box).style.width = `${Math.min(100, (used / month) * 100)}%`;
  $('.used-now', box).textContent = `${used} of ${month} used`;
  $('.again', box).textContent = `Starts again on ${new Date(renews + 'T12:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}`;
}

// ---------- jobs ----------
const HOW = { auto: 'Emailed automatically', email: 'Emailed by you', link: 'Applied by you through the link' };
const canSend = (job) => ['ready', 'review'].includes(job.status);
const canSkip = (job) => canSend(job) || job.status === 'no_email';
const canMark = (job) => canSkip(job) || ['rejected', 'skipped'].includes(job.status);
const isLink = (url) => /^https?:\/\//.test(url);

// Opening a posting marks the job as applied. With the left or the middle mouse button, or a tap.
function markWhenOpened(link, job, after = () => {}) {
  const mark = async (e) => {
    if (e.type === 'auxclick' && e.button !== 1) return;
    if (!canMark(job)) return;
    await change('click', { id: job.id });
    after();
  };
  link.onclick = link.onauxclick = mark;
}

// One job in a list. actions: with buttons
export function jobCard(job, actions) {
  const card = copy('job-card'), status = $('.status', card);
  $('.title', card).textContent = job.title;
  status.textContent = LABELS[job.status] ?? job.status;
  status.classList.add(job.status);
  $('.company', card).textContent = job.company;
  $('.flag', card).classList.add(job.country || 'none');
  $('.flag', card).hidden = !job.country;
  $('.place > span', card).textContent = job.place;
  $('.salary', card).textContent = salary(job);
  $('.exp', card).textContent = job.experience;
  $('.source', card).textContent = job.source;
  $('.posted', card).textContent = job.posted ? `Posted ${day(job.posted)}` : '';
  $('.preview', card).hidden = !job.preview || job.status === 'rejected';
  $('.how', card).textContent = job.how ? `${HOW[job.how]} at ${time(job.at)}` : ''; // only in the history
  $('.reason', card).textContent = job.reason && `Why: ${job.reason}`;

  $('.send', card).hidden = !canSend(job);
  $('.skip', card).hidden = !canSkip(job);
  const clicked = job.status === 'clicked';
  $('.posting', card).hidden = !(job.status === 'no_email' || clicked) || !isLink(job.url);
  $('.posting', card).href = job.url;
  markWhenOpened($('.posting', card), job);
  $('.undo', card).hidden = !clicked;
  $('.undo', card).addEventListener('click', (e) => change('unclick', { id: job.id }, e.target));
  if (!actions) for (const button of $$('.actions > :not(.view)', card)) button.hidden = true;
  for (const button of ['.title', '.view']) $(button, card).addEventListener('click', () => openJob(job.id, $('.view', card)));
  $('.skip', card).addEventListener('click', (e) => change('skip', { id: job.id }, e.target));
  $('.send', card).addEventListener('click', (e) => {
    if (confirm(`Send your application to ${job.email} now?`)) change('apply', { id: job.id }, e.target);
  });
  return card;
}

async function openJob(id, button = $('#d-link')) {
  let job;
  try { job = await waiting(button, api('job?id=' + encodeURIComponent(id))); } catch (e) { say(e.message); return; }
  const sent = job.application, text = (name, value) => { $(name).textContent = value; };
  text('#d-kind', [COUNTRIES[job.country], LABELS[job.status] ?? job.status].filter(Boolean).join(', '));
  text('#d-title', job.title);
  const facts = { Company: job.company || 'Not given', Location: job.location || job.place || 'Not given', Salary: salary(job) || 'Not given', Experience: job.experience || 'Not given' };
  $('#d-facts').replaceChildren(...Object.entries(facts).map(([name, value]) => {
    const div = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
    dt.textContent = name;
    dd.textContent = value;
    div.append(dt, dd);
    return div;
  }));
  const notes = [...job.notes, job.problem].filter(Boolean).join('; ').replaceAll('not stated', 'not given');
  text('#d-note', notes && notes[0].toUpperCase() + notes.slice(1));
  $('#d-note').hidden = !notes;
  text('#d-more', `Posted ${dateTime(job.posted)}. Found on ${job.source}.${sent ? ` ${sent.status === 'sent' ? 'Sent' : 'Tried'} ${dateTime(sent.at)}.` : ''}${job.clicked ? ` Posting opened ${dateTime(job.clicked)}.` : ''}`);
  $('#d-link').hidden = !isLink(job.url);
  $('#d-link').href = job.url;
  markWhenOpened($('#d-link'), job, () => openJob(id)); // shows it as applied
  $('#d-email').hidden = !job.email_text;
  if (job.email_text) {
    text('#d-email-title', sent ? 'Email' : 'Email preview');
    text('#d-to', job.email);
    text('#d-subject', job.email_text.subject);
    text('#d-body', job.email_text.body);
  }
  text('#d-text', job.text);

  $('#drawer footer').hidden = !canSkip(job) && job.status !== 'clicked';
  $('#d-send').hidden = !canSend(job);
  $('#d-skip').hidden = !canSkip(job);
  $('#d-undo').hidden = job.status !== 'clicked';
  for (const [button, path] of [['#d-send', 'apply'], ['#d-skip', 'skip'], ['#d-undo', 'unclick']]) {
    $(button).disabled = false;
    $(button).onclick = async () => {
      $('#d-send').disabled = $('#d-skip').disabled = $('#d-undo').disabled = true;
      await change(path, { id }, $(button));
      $('#drawer').close();
    };
  }
  if (!$('#drawer').open) $('#drawer').showModal();
  $('.dialog-body').scrollTop = 0;
}
