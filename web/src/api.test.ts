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
    single_instance: true,
  });

  expect(fetch).toHaveBeenCalledWith('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: 'payments',
      source: { kind: 'local', path: '/Users/davis/code/payments' },
      worktree_root: '/Users/davis/workspaces/payments',
      dev_cmd: 'npm run dev',
      single_instance: true,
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
  await createWorktree('depot', 'feat/other', '  ');
  await trashWorktree('depot', 'thing');
  await trashWorktree('depot', 'thing', true);

  expect(fetch).toHaveBeenNthCalledWith(1, '/api/worktrees', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: 'depot', branch: 'feat/thing', base: 'main' }),
  });
  expect(fetch).toHaveBeenNthCalledWith(2, '/api/worktrees', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: 'depot', branch: 'feat/other' }),
  });
  expect(fetch).toHaveBeenNthCalledWith(3, '/api/worktrees/depot/thing/trash', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confirmed: true, allow_dirty: false }),
  });
  // the allow-dirty retry must reach the wire, not just the mock seam
  expect(fetch).toHaveBeenNthCalledWith(4, '/api/worktrees/depot/thing/trash', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confirmed: true, allow_dirty: true }),
  });
});

test('a 409 with a typed detail surfaces the conflict code on the error', async () => {
  const detail = { code: 'dirty_worktree', dirty: true, message: 'worktree is dirty' };
  const fetch = vi.fn().mockResolvedValue({
    ok: false,
    status: 409,
    text: async () => JSON.stringify({ detail }),
  });
  vi.stubGlobal('fetch', fetch);

  const error = await trashWorktree('depot', 'main').catch((cause: unknown) => cause);

  expect(error).toBeInstanceOf(Error);
  expect((error as Error & { detail?: unknown }).detail).toEqual(detail);
  expect(String(error)).toContain('dirty_worktree');
});

test('a 409 with a plain string detail falls back to a readable error', async () => {
  const fetch = vi.fn().mockResolvedValue({
    ok: false,
    status: 409,
    text: async () => JSON.stringify({ detail: 'dev server is running' }),
  });
  vi.stubGlobal('fetch', fetch);

  const error = await stopDevApp('depot', 'main').catch((cause: unknown) => cause);

  expect(String(error)).toContain('409 dev server is running');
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
