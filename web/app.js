'use strict';
const $ = id => document.getElementById(id);
const money = cents => new Intl.NumberFormat('en-US', {style:'currency', currency:'USD'}).format(cents/100);
const escapeHtml = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let releaseToken = '';
let evidence = null;
let busy = false;
const eventId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), value => value.toString(16).padStart(2,'0')).join('');
const safeUrl = value => {
  try { const url = new URL(value); return url.protocol === 'https:' && url.hostname === 'gitlab.com' ? url.href : '#repair'; }
  catch { return '#repair'; }
};
async function api(path, data) {
  const response = await fetch(path, data ? {method:'POST', headers:{'Content-Type':'application/json','X-Release-Token':releaseToken}, body:JSON.stringify(data)} : {});
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'Request failed');
  return body;
}
function showError(error) { $('notice').textContent = error.message; }
function updateControls() {
  document.querySelectorAll('[data-scenario]').forEach(button => button.disabled = busy || !releaseToken);
  $('approve').disabled = busy || !releaseToken || !evidence?.ready_for_review || !!evidence?.review;
  $('reject').disabled = busy || !releaseToken || !evidence?.available || !!evidence?.review;
}
async function checkout() {
  const result = await api('/api/checkout', {subtotal_cents:10000,discount_percent:20,tax_percent:10});
  $('charge').textContent = money(result.charged_cents);
}
function gate(label, passed, success = 'PASS', failure = 'NOT VERIFIED') {
  return `<div class="gate"><span>${escapeHtml(label)}</span><strong class="${passed?'pass':'pending'}">${escapeHtml(passed?success:failure)}</strong></div>`;
}
async function refreshEvidence() {
  evidence = await api('/api/evidence');
  $('evidence-empty').hidden = evidence.available;
  $('evidence-content').hidden = !evidence.available;
  if (!evidence.available) { updateControls(); return; }
  const {repair,validation,pipeline} = evidence;
  $('repair-status').textContent = `MR !1 · ${repair.state}`;
  $('gate-status').textContent = validation.passed && validation.bound_to_source ? 'Verified locally' : 'Not verified';
  $('mr-title').textContent = repair.title;
  $('mr-state').textContent = repair.draft ? 'DRAFT MR' : repair.state.toUpperCase();
  $('commit').textContent = repair.sha;
  $('branches').textContent = `${repair.source_branch} → ${repair.target_branch}`;
  $('collected').textContent = new Date(evidence.collected_at).toLocaleString()+' · snapshot, not live';
  $('evidence-links').innerHTML = `<a href="${safeUrl(repair.url)}" target="_blank" rel="noopener noreferrer">Open merge request ↗</a><a href="${safeUrl(pipeline.url)}" target="_blank" rel="noopener noreferrer">Pipeline ↗</a><a href="/api/evidence" download="repair-evidence.json">Export evidence ↓</a>`;
  $('files').innerHTML = repair.files.map(file => `<div>${escapeHtml(file)}</div>`).join('');
  const stages = validation.stages;
  $('gates').innerHTML = gate('GitLab pipeline',pipeline.status==='success') + gate('Published source matches validation',validation.bound_to_source) + gate('Regression on defective baseline',stages.before.exit_code===1,'FAILS AS EXPECTED') + gate('Regression on repair',stages.after.exit_code===0) + gate('Existing test suite',stages.existing_tests.exit_code===0) + gate(`${validation.property_cases ?? 'Unknown'} independent pricing cases`,stages.contracts.exit_code===0) + gate('Source unchanged in every stage',Object.values(stages).every(stage=>stage.source_unchanged));
  $('scope').textContent = evidence.scope;
  $('review-heading').textContent = evidence.review ? `Candidate ${evidence.review.decision}` : 'Review this exact evidence bundle';
  $('review-state').textContent = evidence.review ? `${new Date(evidence.review.at).toLocaleString()} · ${evidence.review.scope}` : 'This records a local decision. It does not approve the GitLab MR, merge code, or deploy.';
  updateControls();
}
async function refresh() {
  const state = await api('/api/state');
  releaseToken = state.release_token || '';
  $('revision').textContent = state.active_revision;
  $('incidents').innerHTML = state.incidents.slice().reverse().map(incident => `<div class="event"><span class="kind">#${incident.id}</span><div>${escapeHtml(incident.status)}<br><a class="evidence-link" href="/api/incidents/${incident.id}" download="incident-${incident.id}.json">Download incident evidence ↓</a><div class="hint">Local fixture · ${escapeHtml(incident.candidate)}</div></div></div>`).join('') || '<p>No local incidents captured.</p>';
  $('events').innerHTML = state.events.slice().reverse().map(event => `<div class="event"><span class="kind ${escapeHtml(event.kind)}">${escapeHtml(event.kind)}</span><div>${escapeHtml(event.message)}<div class="hint">${escapeHtml(new Date(event.at).toLocaleTimeString())}</div></div></div>`).join('') || '<p>No local events yet.</p>';
  await Promise.all([checkout(), refreshEvidence()]);
  updateControls();
}
document.querySelectorAll('[data-scenario]').forEach(button => {
  button.addEventListener('click', async () => {
    busy = true; updateControls(); $('notice').textContent = '';
    try {
      const result = await api('/api/releases', {scenario:button.dataset.scenario,event_id:eventId()});
      $('results').innerHTML = result.results.length ? `<table><thead><tr><th>JOURNEY</th><th>EXPECTED</th><th>CANDIDATE</th><th>RESULT</th></tr></thead><tbody>${result.results.map(row => `<tr><td>${escapeHtml(row.name)}</td><td>${money(row.expected_cents)}</td><td>${money(row.actual_cents)}</td><td class="${row.passed?'pass':'fail'}">${row.passed?'PASS':'FAIL'}</td></tr>`).join('')}</tbody></table>` : '<p>Promotion held: insufficient verification evidence.</p>';
      await refresh();
    } catch (error) { showError(error); }
    finally { busy = false; updateControls(); }
  });
});
for (const decision of ['approved','rejected']) {
  $(decision==='approved'?'approve':'reject').addEventListener('click', async () => {
    busy=true; updateControls();
    try { await api('/api/reviews', {fingerprint:evidence.fingerprint,decision}); await refreshEvidence(); }
    catch(error) { showError(error); }
    finally { busy=false; updateControls(); }
  });
}
$('checkout').addEventListener('click', () => checkout().catch(showError));
$('refresh').addEventListener('click', () => refresh().catch(showError));
refresh().catch(showError);
