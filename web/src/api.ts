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

export interface DevServer {
  session: string;
  state: string;
  port: number | null;
}

export interface WorkspaceNode {
  name: string;
  path: string | null;
  branch: string | null;
  dirty: boolean | null;
  ahead: number | null;
  behind: number | null;
  missing: boolean;
  archived: boolean;
  chats: ChatNode[];
  dev_server: DevServer | null;
}

export interface ProjectNode {
  name: string;
  repo: string;
  dev: boolean;
  workspaces: WorkspaceNode[];
}

export interface Tree {
  projects: ProjectNode[];
  unassigned: ChatNode[];
  profiles: string[];
  terminal_profiles: string[];
}

export interface DevConflict {
  reason: string;
  running_workspace?: string;
  workspace?: string;
}

export interface DiffLine {
  kind: 'context' | 'add' | 'del';
  content: string;
  old_n: number | null;
  new_n: number | null;
}

export interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

export interface FileDiff {
  path: string;
  old_path: string | null;
  status: string;
  binary: boolean;
  additions: number;
  deletions: number;
  hunks: DiffHunk[];
}

export interface WorkspaceDiff {
  files: FileDiff[];
}

export interface Artifact {
  path: string;
  kind: 'markdown' | 'plaintext';
  content: string;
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

export async function createWorkspace(
  project: string,
  branch: string,
  title: string,
  objective: string,
): Promise<WorkspaceNode> {
  const response = await post('/api/workspaces', {
    project,
    branch,
    title,
    objective,
  });
  return (await response.json()) as WorkspaceNode;
}

function workspacePath(project: string, workspace: string, suffix: string): string {
  return `/api/workspaces/${encodeURIComponent(project)}/${encodeURIComponent(workspace)}/${suffix}`;
}

export async function archiveWorkspace(project: string, workspace: string): Promise<void> {
  await post(workspacePath(project, workspace, 'archive'));
}

export async function unarchiveWorkspace(project: string, workspace: string): Promise<void> {
  await post(workspacePath(project, workspace, 'unarchive'));
}

export async function trashWorkspace(project: string, workspace: string): Promise<void> {
  await post(workspacePath(project, workspace, 'trash'));
}

export async function createPr(
  project: string,
  workspace: string,
  title: string,
  body: string,
): Promise<string> {
  const response = await post(workspacePath(project, workspace, 'pr'), { title, body });
  return ((await response.json()) as { pr: string }).pr;
}

export async function fetchPrStatus(project: string, workspace: string): Promise<string> {
  const response = await fetch(workspacePath(project, workspace, 'pr'));
  if (!response.ok) throw new Error(`pr status failed: ${response.status}`);
  return ((await response.json()) as { status: string }).status;
}

function devServerPath(project: string, workspace: string, suffix: string): string {
  return `/api/dev-servers/${encodeURIComponent(project)}/${encodeURIComponent(workspace)}/${suffix}`;
}

export async function startDevServer(project: string, workspace: string): Promise<DevServer> {
  const response = await fetch(devServerPath(project, workspace, 'start'), { method: 'POST' });
  if (response.status === 409) {
    // The single_instance stop-and-start prompt reads structured detail off the rejection.
    const detail = ((await response.json()) as { detail: DevConflict }).detail;
    const error = new Error(`dev server conflict: ${detail.reason}`) as Error & {
      detail: DevConflict;
    };
    error.detail = detail;
    throw error;
  }
  if (!response.ok) {
    throw new Error(`start dev server failed: ${response.status} ${await response.text()}`);
  }
  return (await response.json()) as DevServer;
}

export async function stopDevServer(project: string, workspace: string): Promise<void> {
  await post(devServerPath(project, workspace, 'stop'));
}

export async function fetchDiff(project: string, workspace: string): Promise<WorkspaceDiff> {
  const response = await fetch(workspacePath(project, workspace, 'diff'));
  if (!response.ok) throw new Error(`diff fetch failed: ${response.status}`);
  return (await response.json()) as WorkspaceDiff;
}

export async function fetchFile(
  project: string,
  workspace: string,
  path: string,
): Promise<Artifact> {
  const url = `${workspacePath(project, workspace, 'file')}?path=${encodeURIComponent(path)}`;
  const response = await fetch(url);
  if (!response.ok) {
    const detail = (await response.text()).trim();
    throw new Error(detail || `file fetch failed: ${response.status}`);
  }
  return (await response.json()) as Artifact;
}
