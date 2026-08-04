import { afterEach, expect, test, vi } from 'vitest';

import {
  addProject,
  closeSession,
  createWorktree,
  fetchDiff,
  fetchFile,
  launchSession,
  startDevApp,
  stopDevApp,
  trashWorktree,
} from './api.ts';

afterEach(() => vi.unstubAllGlobals());

function ok(json: unknown = {}) {
  return { ok: true, json: async () => json, text: async () => '' };
}

test('project registration carries only operational project fields', async () => {
  const fetch = vi.fn().mockResolvedValue(ok({ name: 'payments' }));
  vi.stubGlobal('fetch', fetch);

  await addProject({
    name: 'payments',
    source: { kind: 'local', path: '/Users/davis/code/payments' },
    worktree_root: '/Users/davis/workspaces/payments',
    dev_cmd: 'npm run dev',
  });

  expect(fetch).toHaveBeenCalledWith('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: 'payments',
      source: { kind: 'local', path: '/Users/davis/code/payments' },
      worktree_root: '/Users/davis/workspaces/payments',
      dev_cmd: 'npm run dev',
    }),
  });
});

test('launch sends project, worktree, and launcher without a prompt', async () => {
  const fetch = vi.fn().mockResolvedValue(ok({ id: 's1' }));
  vi.stubGlobal('fetch', fetch);

  await launchSession('depot', 'main', 'codex');

  expect(fetch).toHaveBeenCalledWith('/api/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: 'depot', worktree: 'main', launcher: 'codex' }),
  });
});

test('worktree creation and trash use canonical routes', async () => {
  const fetch = vi.fn().mockResolvedValue(ok({ name: 'thing' }));
  vi.stubGlobal('fetch', fetch);

  await createWorktree('depot', 'feat/thing', 'main');
  await trashWorktree('depot', 'thing');

  expect(fetch).toHaveBeenNthCalledWith(1, '/api/worktrees', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: 'depot', branch: 'feat/thing', base: 'main' }),
  });
  expect(fetch).toHaveBeenNthCalledWith(2, '/api/worktrees/depot/thing/trash', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confirmed: true, allow_dirty: false }),
  });
});

test('session close, dev lifecycle, diff, and file reads use operational endpoints', async () => {
  const fetch = vi.fn().mockResolvedValue(ok({ files: [] }));
  vi.stubGlobal('fetch', fetch);

  await closeSession('session/1');
  await startDevApp('depot', 'main');
  await stopDevApp('depot', 'main');
  await fetchDiff('depot', 'main');
  await fetchFile('depot', 'main', '.workspace/notes.md');

  expect(fetch).toHaveBeenNthCalledWith(1, '/api/sessions/session%2F1/close', {
    method: 'POST',
    headers: {},
    body: undefined,
  });
  expect(fetch).toHaveBeenNthCalledWith(2, '/api/dev-apps/depot/main/start', { method: 'POST' });
  expect(fetch).toHaveBeenNthCalledWith(3, '/api/dev-apps/depot/main/stop', {
    method: 'POST',
    headers: {},
    body: undefined,
  });
  expect(fetch).toHaveBeenNthCalledWith(4, '/api/worktrees/depot/main/diff');
  expect(fetch).toHaveBeenNthCalledWith(
    5,
    '/api/worktrees/depot/main/file?path=.workspace%2Fnotes.md',
  );
});
