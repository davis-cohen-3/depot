// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { ChatNode, Tree as TreeData } from './api.ts';

const launchChat = vi.fn();
const closeChat = vi.fn();
const fetchTree = vi.fn();

vi.mock('./api.ts', () => ({
  fetchTree: () => fetchTree(),
  launchChat: (...args: unknown[]) => launchChat(...args),
  closeChat: (...args: unknown[]) => closeChat(...args),
}));
vi.mock('./useEvents.ts', () => ({ useEvents: () => {} }));
vi.mock('./components/TerminalPane.tsx', () => ({
  TerminalPane: ({ session }: { session: string }) => <div data-testid="pane">{session}</div>,
}));

import { App } from './App.tsx';

const chat: ChatNode = {
  id: 'uuid-1',
  project: 'depot',
  workspace: 'main',
  profile: 'claude',
  tmux_session: 'chat-1a2b3c4d',
  created_at: 'x',
  closed_at: null,
  live: true,
  state: 'unknown',
};

const tree: TreeData = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      workspaces: [
        {
          name: 'main',
          path: '/ws/main',
          branch: 'feat/thing',
          dirty: false,
          ahead: 0,
          behind: 0,
          missing: false,
          chats: [chat],
        },
      ],
    },
  ],
  unassigned: [],
  profiles: ['claude'],
};

beforeEach(() => {
  vi.clearAllMocks();
  fetchTree.mockResolvedValue(tree);
});
afterEach(cleanup);

test('launching opens a pane for the returned session', async () => {
  launchChat.mockResolvedValue({ ...chat, id: 'uuid-2', tmux_session: 'chat-new' });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('new chat in main'));
  fireEvent.change(screen.getByLabelText('prompt'), { target: { value: 'go' } });
  fireEvent.click(screen.getByText('launch'));

  expect(launchChat).toHaveBeenCalledWith('depot', 'main', 'claude', 'go');
  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('chat-new'));
});

test('confirmed close calls closeChat and closes the open pane', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  closeChat.mockResolvedValue(undefined);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByText('chat-1a2b3c4d'));
  expect(screen.getByTestId('pane').textContent).toBe('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('close chat-1a2b3c4d'));

  expect(closeChat).toHaveBeenCalledWith('uuid-1');
  await waitFor(() => expect(screen.queryByTestId('pane')).toBeNull());
});

test('cancelled close does not call closeChat', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(false);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('close chat-1a2b3c4d'));

  expect(closeChat).not.toHaveBeenCalled();
});
