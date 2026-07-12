export interface ChatNode {
  id: string;
  project: string;
  workspace: string;
  profile: string;
  tmux_session: string;
  created_at: string;
  closed_at: string | null;
  live: boolean;
  state: string;
}

export interface WorkspaceNode {
  name: string;
  path: string | null;
  branch: string | null;
  dirty: boolean | null;
  ahead: number | null;
  behind: number | null;
  missing: boolean;
  chats: ChatNode[];
}

export interface ProjectNode {
  name: string;
  repo: string;
  workspaces: WorkspaceNode[];
}

export interface Tree {
  projects: ProjectNode[];
  unassigned: ChatNode[];
  profiles: string[];
}

export async function fetchTree(): Promise<Tree> {
  const response = await fetch('/api/tree');
  if (!response.ok) throw new Error(`tree fetch failed: ${response.status}`);
  return (await response.json()) as Tree;
}

async function post(url: string, body?: object): Promise<Response> {
  const response = await fetch(url, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${url} failed: ${response.status} ${detail}`);
  }
  return response;
}

export async function launchChat(
  project: string,
  workspace: string,
  profile: string,
  prompt: string,
): Promise<ChatNode> {
  const response = await post('/api/chats', { project, workspace, profile, prompt });
  return (await response.json()) as ChatNode;
}

export async function closeChat(chatId: string): Promise<void> {
  await post(`/api/chats/${encodeURIComponent(chatId)}/close`);
}
