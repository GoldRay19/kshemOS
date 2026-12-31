import { test, expect, openOfficer } from './fixtures.js';

// Deliberately release the mocked HTTP responses in a different order from
// the analyst's actions. No production API or real account data is used.
function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

function ring(accountId, withEdges = false) {
  return {
    account_id: accountId,
    ring_id: 'RING-SYNTHETIC',
    mule_probability: 0.25,
    is_flagged: false,
    connected_accounts: withEdges ? ['ACC-B', 'ACC-C'] : [],
    shared_signals: [],
    paths: [],
    edges: withEdges ? [
      { edge_id: 'edge-x', source: accountId, target: 'ACC-B', relationship_type: 'SAME_IP', confidence: 0.9 },
      { edge_id: 'edge-y', source: accountId, target: 'ACC-C', relationship_type: 'SHARED_DEVICE', confidence: 0.9 },
    ] : [],
  };
}

const history = (decision) => ({ current_decision: decision, events: [] });
const integrity = (count) => ({ verified: true, event_count: count });

async function openGraph(page, mockApi) {
  await openOfficer(page, mockApi);
  await page.getByRole('tab', { name: 'Investigation tools' }).click();
  await expect(page.getByRole('heading', { name: "Trace an account's fraud ring" })).toBeVisible();
  await page.getByLabel('Analyst access token').fill('synthetic-analyst-token');
}

async function trace(page, account) {
  await page.getByRole('textbox', { name: 'Account ID to trace fraud ring' }).fill(account);
  await page.getByRole('button', { name: 'Trace account fraud ring' }).click();
}

async function waitForCall(mockApi, path, count = 1) {
  await expect.poll(() => mockApi.calls(`GET ${path}`).length).toBe(count);
}

async function selectEdge(page, index = 0) {
  const connections = page.getByRole('region', { name: 'Accessible connection list' });
  await connections.getByRole('button', { name: 'Select for review' }).nth(index).click();
}

for (const lateResult of ['success', 'error']) {
  test(`newer account B wins when older A finishes late (${lateResult})`, async ({ page, mockApi }) => {
    const a = deferred();
    const b = deferred();
    mockApi.set('GET /api/graph/ring/ACC-A', () => a.promise);
    mockApi.set('GET /api/graph/ring/ACC-B', () => b.promise);
    await openGraph(page, mockApi);

    await trace(page, 'ACC-A');
    await waitForCall(mockApi, '/api/graph/ring/ACC-A');
    await trace(page, 'ACC-B');
    await waitForCall(mockApi, '/api/graph/ring/ACC-B');

    b.resolve({ json: ring('ACC-B') });
    await expect(page.getByRole('group', { name: 'Fraud graph centered on account ACC-B' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Trace account fraud ring' })).toHaveAttribute('aria-busy', 'false');

    const response = page.waitForResponse((res) => new URL(res.url()).pathname === '/api/graph/ring/ACC-A');
    a.resolve(lateResult === 'error'
      ? { status: 500, json: { detail: 'Stale lookup error A' } }
      : { json: ring('ACC-A') });
    await response;

    await expect(page.getByRole('group', { name: 'Fraud graph centered on account ACC-B' })).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Account ID to trace fraud ring' })).toHaveValue('ACC-B');
    await expect(page.getByText('Stale lookup error A')).toHaveCount(0);
  });
}

test('old account A finishing first does not clear active B loading state', async ({ page, mockApi }) => {
  const a = deferred();
  const b = deferred();
  mockApi.set('GET /api/graph/ring/ACC-A', () => a.promise);
  mockApi.set('GET /api/graph/ring/ACC-B', () => b.promise);
  await openGraph(page, mockApi);

  await trace(page, 'ACC-A');
  await waitForCall(mockApi, '/api/graph/ring/ACC-A');
  await trace(page, 'ACC-B');
  await waitForCall(mockApi, '/api/graph/ring/ACC-B');

  const response = page.waitForResponse((res) => new URL(res.url()).pathname === '/api/graph/ring/ACC-A');
  a.resolve({ json: ring('ACC-A') });
  await response;
  await expect(page.getByRole('button', { name: 'Trace account fraud ring' })).toHaveAttribute('aria-busy', 'true');
  await expect(page.getByRole('group', { name: 'Fraud graph centered on account ACC-A' })).toHaveCount(0);

  b.resolve({ json: ring('ACC-B') });
  await expect(page.getByRole('group', { name: 'Fraud graph centered on account ACC-B' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Trace account fraud ring' })).toHaveAttribute('aria-busy', 'false');
});

test('late edge X history and integrity never appear under selected edge Y', async ({ page, mockApi }) => {
  const xHistory = deferred();
  const xIntegrity = deferred();
  mockApi.set('GET /api/graph/ring/ACC-A', () => ({ json: ring('ACC-A', true) }));
  mockApi.set('GET /api/graph/edges/edge-x/reviews', () => xHistory.promise);
  mockApi.set('GET /api/graph/edges/edge-x/reviews/integrity', () => xIntegrity.promise);
  mockApi.set('GET /api/graph/edges/edge-y/reviews', () => ({ json: history('confirm') }));
  mockApi.set('GET /api/graph/edges/edge-y/reviews/integrity', () => ({ json: integrity(2) }));
  await openGraph(page, mockApi);

  await trace(page, 'ACC-A');
  await selectEdge(page);
  await expect(page.getByText('edge-x', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Load review history' }).click();
  await waitForCall(mockApi, '/api/graph/edges/edge-x/reviews');

  // Select Y while X is pending. Y's controls must be usable immediately.
  await selectEdge(page);
  await expect(page.getByText('edge-y', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Load review history' })).toBeEnabled();
  await page.getByRole('button', { name: 'Load review history' }).click();

  await expect(page.getByText('Current decision: CONFIRM')).toBeVisible();
  await expect(page.getByText('Events checked: 2')).toBeVisible();

  const xResponses = Promise.all([
    page.waitForResponse((r) => new URL(r.url()).pathname === '/api/graph/edges/edge-x/reviews'),
    page.waitForResponse((r) => new URL(r.url()).pathname === '/api/graph/edges/edge-x/reviews/integrity'),
  ]);
  xHistory.resolve({ json: history('reject') });
  xIntegrity.resolve({ json: integrity(99) });
  await xResponses;

  await expect(page.getByText('Current decision: CONFIRM')).toBeVisible();
  await expect(page.getByText('Events checked: 2')).toBeVisible();
  await expect(page.getByText('Events checked: 99')).toHaveCount(0);
});

test('decision completion stays scoped to the original edge after a selection change', async ({ page, mockApi }) => {
  const decision = deferred();
  mockApi.set('GET /api/graph/ring/ACC-A', () => ({ json: ring('ACC-A', true) }));
  mockApi.set('POST /api/graph/edges/edge-x/reviews', () => decision.promise);
  await openGraph(page, mockApi);

  await trace(page, 'ACC-A');
  await selectEdge(page);
  await page.getByPlaceholder('Explain the evidence supporting your decision...').fill('Synthetic evidence');
  await page.getByRole('button', { name: 'Confirm', exact: true }).click();
  await expect.poll(() => mockApi.calls('POST /api/graph/edges/edge-x/reviews').length).toBe(1);

  await selectEdge(page);
  await expect(page.getByText('edge-y', { exact: true })).toBeVisible();
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/graph/edges/edge-x/reviews' && r.request().method() === 'POST');
  decision.resolve({ json: { event_id: 'event-x' } });
  await response;

  await expect(page.getByText('CONFIRM recorded successfully. Event: event-x')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Load review history' })).toBeEnabled();
  expect(mockApi.calls('GET /api/graph/edges/edge-y/reviews')).toHaveLength(0);
  expect(mockApi.calls('GET /api/graph/edges/edge-x/reviews')).toHaveLength(0);
});

test('reversal uses the original edge and cannot report success under a new selection', async ({ page, mockApi }) => {
  const reversal = deferred();
  mockApi.set('GET /api/graph/ring/ACC-A', () => ({ json: ring('ACC-A', true) }));
  mockApi.set('GET /api/graph/edges/edge-x/reviews', () => ({
    json: {
      current_decision: 'confirm',
      events: [{
        event_id: 'prior-event',
        event_type: 'decision',
        decision: 'confirm',
        analyst_id: 'synthetic-officer',
        created_at: '2026-12-31T12:00:00Z',
        reason: 'Synthetic review',
      }],
    },
  }));
  mockApi.set('GET /api/graph/edges/edge-x/reviews/integrity', () => ({ json: integrity(1) }));
  mockApi.set('POST /api/graph/edges/edge-x/reviews/prior-event/reverse', () => reversal.promise);
  await openGraph(page, mockApi);

  await trace(page, 'ACC-A');
  await selectEdge(page);
  await page.getByRole('button', { name: 'Load review history' }).click();
  await expect(page.getByText('Current decision: CONFIRM')).toBeVisible();
  await page.getByPlaceholder('Explain why the previous decision needs reversal...').fill('Synthetic correction');
  await page.getByRole('button', { name: 'Reverse this decision' }).click();
  await expect.poll(() =>
    mockApi.calls('POST /api/graph/edges/edge-x/reviews/prior-event/reverse').length
  ).toBe(1);

  await selectEdge(page);
  await expect(page.getByText('edge-y', { exact: true })).toBeVisible();
  const response = page.waitForResponse((r) =>
    new URL(r.url()).pathname === '/api/graph/edges/edge-x/reviews/prior-event/reverse'
  );
  reversal.resolve({ json: { event_id: 'reversal-event' } });
  await response;
  await expect(page.getByText('Reversal recorded successfully. Event: reversal-event')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Load review history' })).toBeEnabled();
  expect(mockApi.calls('GET /api/graph/edges/edge-y/reviews')).toHaveLength(0);
});

test('a late review error cannot stop the active edge Y loading indicator', async ({ page, mockApi }) => {
  const xHistory = deferred();
  const yHistory = deferred();
  const yIntegrity = deferred();
  mockApi.set('GET /api/graph/ring/ACC-A', () => ({ json: ring('ACC-A', true) }));
  mockApi.set('GET /api/graph/edges/edge-x/reviews', () => xHistory.promise);
  mockApi.set('GET /api/graph/edges/edge-x/reviews/integrity', () => ({ json: integrity(1) }));
  mockApi.set('GET /api/graph/edges/edge-y/reviews', () => yHistory.promise);
  mockApi.set('GET /api/graph/edges/edge-y/reviews/integrity', () => yIntegrity.promise);
  await openGraph(page, mockApi);

  await trace(page, 'ACC-A');
  await selectEdge(page);
  await page.getByRole('button', { name: 'Load review history' }).click();
  await waitForCall(mockApi, '/api/graph/edges/edge-x/reviews');

  await selectEdge(page);
  await page.getByRole('button', { name: 'Load review history' }).click();
  await waitForCall(mockApi, '/api/graph/edges/edge-y/reviews');
  const xResponse = page.waitForResponse((r) =>
    new URL(r.url()).pathname === '/api/graph/edges/edge-x/reviews'
  );
  xHistory.resolve({ status: 500, json: { detail: 'Old X review failure' } });
  await xResponse;
  await expect(page.getByRole('button', { name: 'Loading…' })).toBeDisabled();
  await expect(page.getByRole('alert').filter({ hasText: 'Old X review failure' })).toHaveCount(0);

  yHistory.resolve({ json: history('confirm') });
  yIntegrity.resolve({ json: integrity(3) });
  await expect(page.getByText('Current decision: CONFIRM')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Load review history' })).toBeEnabled();
});
