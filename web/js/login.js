// The password page.
const $ = (selector) => document.querySelector(selector);

$('#show').addEventListener('change', (e) => { $('#password').type = e.target.checked ? 'text' : 'password'; });

$('form').addEventListener('submit', async (e) => {
  e.preventDefault();
  let message = 'No connection. Check your internet and try again.';
  try {
    const answer = await fetch('/api/login', { method: 'POST', headers: { 'X-Tracker': '1' }, body: JSON.stringify({ password: $('#password').value }) });
    if (answer.ok) { location.reload(); return; }
    message = (await answer.json()).message;
  } catch { /* the message above */ }
  $('#problem').textContent = message;
  $('#problem').hidden = false;
});
