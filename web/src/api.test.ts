import { afterEach, expect, test, vi } from 'vitest';

import {
  addProject,
  createWorkspace,
  createWorkspaceCheckpoint,
  fetchWorkspaceMemory,
  fetchWorkspaceSetup,
  initializeWorkspaceMemory,
  retryWorkspaceSetup,
} from './api.ts';

afterEach(() => {
  vi.unstubAllGlobals();
});

test('workspace creation sends its memory title and objective', async () => {
  const fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ name: 'checkout-race' }),
  });
  vi.stubGlobal('fetch', fetch);

  await createWorkspace(
    'payments',
    'fix/checkout-race',
    'Investigate checkout race',
    'Find and fix duplicate charges.',
  );

  expect(fetch).toHaveBeenCalledWith('/api/workspaces', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      project: 'payments',
      branch: 'fix/checkout-race',
      title: 'Investigate checkout race',
      objective: 'Find and fix duplicate charges.',
    }),
  });
});

test('local project onboarding sends a typed source payload', async () => {
  const fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ name: 'payments' }),
  });
  vi.stubGlobal('fetch', fetch);

  await addProject({
    name: 'payments',
    source: { kind: 'local', path: '/Users/davis/code/payments' },
    worktree_root: '/Users/davis/workspaces/payments',
    setup_cmd: 'make setup',
  });

  expect(fetch).toHaveBeenCalledWith('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: 'payments',
      source: { kind: 'local', path: '/Users/davis/code/payments' },
      worktree_root: '/Users/davis/workspaces/payments',
      setup_cmd: 'make setup',
    }),
  });
});

test('workspace memory is fetched from the selected workspace', async () => {
  const projection = {
    map: {
      workspace_id: 'workspace-1',
      updated_at: '2026-07-20T10:00:00Z',
      title: 'Checkout race',
      objective: 'Stop duplicate charges.',
      state: 'active',
      current_position: 'Reproduced in tests.',
      next_milestone: 'Add idempotency guard.',
      blockers: [],
      active_documents: ['scoping/diagnosis.md'],
      recent_records: [],
      handoff: null,
    },
    validation: { valid: true, issues: [] },
    history: [],
  };
  const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => projection });
  vi.stubGlobal('fetch', fetch);

  const memory = await fetchWorkspaceMemory('payments api', 'checkout/race');

  expect(fetch).toHaveBeenCalledWith('/api/workspaces/payments%20api/checkout%2Frace/memory');
  expect(memory.map.objective).toBe('Stop duplicate charges.');
});

test('checkpoint creation carries the optimistic concurrency token', async () => {
  const fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ record_id: 'checkpoint-1', path: 'history/checkpoint-1.md' }),
  });
  vi.stubGlobal('fetch', fetch);

  await createWorkspaceCheckpoint('payments', 'checkout', {
    expected_updated_at: '2026-07-20T10:00:00Z',
    progress: 'Reproduced the race.',
    current_position: 'The webhook can run twice.',
    next_milestone: 'Add an idempotency guard.',
  });

  expect(fetch).toHaveBeenCalledWith('/api/workspaces/payments/checkout/checkpoints', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      expected_updated_at: '2026-07-20T10:00:00Z',
      progress: 'Reproduced the race.',
      current_position: 'The webhook can run twice.',
      next_milestone: 'Add an idempotency guard.',
    }),
  });
});

test('setup state is read from the persisted workspace projection', async () => {
  const projection = {
    configured: true,
    run: {
      id: 'setup-1',
      workspace_id: 'workspace-1',
      command: 'make setup',
      status: 'failed',
      started_at: '2026-07-20T10:00:00Z',
      finished_at: '2026-07-20T10:00:03Z',
      exit_code: 2,
    },
    log: 'installing\nsetup failed\n',
    truncated: false,
  };
  const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => projection });
  vi.stubGlobal('fetch', fetch);

  const setup = await fetchWorkspaceSetup('payments', 'checkout');

  expect(fetch).toHaveBeenCalledWith('/api/workspaces/payments/checkout/setup');
  expect(setup.run?.status).toBe('failed');
  expect(setup.log).toContain('setup failed');
});

test('setup retry is an explicit workspace-scoped action', async () => {
  const fetch = vi.fn().mockResolvedValue({ ok: true });
  vi.stubGlobal('fetch', fetch);

  await retryWorkspaceSetup('payments', 'checkout');

  expect(fetch).toHaveBeenCalledWith('/api/workspaces/payments/checkout/setup/retry', {
    method: 'POST',
    headers: {},
    body: undefined,
  });
});

test('existing worktree memory is initialized explicitly', async () => {
  const fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ workspace_id: 'workspace-1' }),
  });
  vi.stubGlobal('fetch', fetch);

  await initializeWorkspaceMemory(
    'payments',
    'checkout',
    'Investigate checkout',
    'Find the duplicate charge race.',
  );

  expect(fetch).toHaveBeenCalledWith('/api/workspaces/payments/checkout/memory', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      title: 'Investigate checkout',
      objective: 'Find the duplicate charge race.',
    }),
  });
});
