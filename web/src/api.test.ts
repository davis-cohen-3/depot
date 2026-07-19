import { afterEach, expect, test, vi } from 'vitest';

import { createWorkspace } from './api.ts';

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
