// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import type { Tree as TreeData } from './api.ts';
import { Tree } from './components/Tree.tsx';

afterEach(cleanup);

const fixture: TreeData = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      workspaces: [
        {
          name: 'main',
          path: '/ws/main',
          branch: 'feat/thing',
          dirty: true,
          ahead: 0,
          behind: 0,
          missing: false,
          chats: [
            {
              id: 'uuid-1',
              project: 'depot',
              workspace: 'main',
              profile: 'claude',
              tmux_session: 'chat-1a2b3c4d',
              created_at: 'x',
              closed_at: null,
              live: true,
              state: 'unknown',
            },
          ],
        },
        {
          name: 'gone',
          path: null,
          branch: null,
          dirty: null,
          ahead: null,
          behind: null,
          missing: true,
          chats: [],
        },
      ],
    },
  ],
  unassigned: [
    {
      id: 'uuid-stray',
      project: '',
      workspace: '',
      profile: '',
      tmux_session: 'chat-stray',
      created_at: 'x',
      closed_at: null,
      live: true,
      state: 'unknown',
    },
  ],
  profiles: ['claude', 'codex'],
};

const noop = { onToggle: () => {}, onLaunch: () => {}, onCloseChat: () => {} };

test('renders projects, workspaces, chats, and unassigned bucket', () => {
  render(<Tree tree={fixture} openSessions={new Set()} {...noop} />);

  expect(screen.getByText('depot')).toBeTruthy();
  expect(screen.getByText('main')).toBeTruthy();
  expect(screen.getByText('chat-1a2b3c4d')).toBeTruthy();
  expect(screen.getByText('missing')).toBeTruthy();
  expect(screen.getByText('unassigned')).toBeTruthy();
  expect(screen.getByText('chat-stray')).toBeTruthy();
});

test('clicking a chat row toggles its pane by tmux session', () => {
  const onToggle = vi.fn();
  render(<Tree tree={fixture} openSessions={new Set()} {...noop} onToggle={onToggle} />);

  fireEvent.click(screen.getByText('chat-1a2b3c4d'));

  expect(onToggle).toHaveBeenCalledWith('chat-1a2b3c4d', 'claude · chat-1a2b3c4d');
});

test('open panes are marked on their rows', () => {
  render(<Tree tree={fixture} openSessions={new Set(['chat-1a2b3c4d'])} {...noop} />);

  expect(screen.getByText('chat-1a2b3c4d').className).toContain('open');
});

test('new-chat form submits project, workspace, profile, and prompt', () => {
  const onLaunch = vi.fn();
  render(<Tree tree={fixture} openSessions={new Set()} {...noop} onLaunch={onLaunch} />);

  fireEvent.click(screen.getByTitle('new chat in main'));
  fireEvent.change(screen.getByLabelText('profile'), { target: { value: 'codex' } });
  fireEvent.change(screen.getByLabelText('prompt'), { target: { value: 'fix the bug' } });
  fireEvent.click(screen.getByText('launch'));

  expect(onLaunch).toHaveBeenCalledWith('depot', 'main', 'codex', 'fix the bug');
});

test('missing workspaces get no new-chat control', () => {
  render(<Tree tree={fixture} openSessions={new Set()} {...noop} />);

  expect(screen.queryByTitle('new chat in gone')).toBeNull();
});

test('closing a chat fires onCloseChat without toggling the pane', () => {
  const onToggle = vi.fn();
  const onCloseChat = vi.fn();
  render(
    <Tree
      tree={fixture}
      openSessions={new Set()}
      {...noop}
      onToggle={onToggle}
      onCloseChat={onCloseChat}
    />,
  );

  fireEvent.click(screen.getByTitle('close chat-1a2b3c4d'));

  expect(onCloseChat).toHaveBeenCalledWith('uuid-1');
  expect(onToggle).not.toHaveBeenCalled();
});
