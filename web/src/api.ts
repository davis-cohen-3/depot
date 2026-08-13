export interface SessionNode {
  id: string;
  project: string;
  worktree: string;
  tmux_session: string;
  launcher: string;
  provider: string | null;
  kind: 'agent' | 'terminal';
  created_at: string;
  closed_at: string | null;
  last_seen_at: string | null;
  live: boolean;
  state: 'live' | 'exited' | 'missing';
}

export interface DevApp {
  session: string;
  state: 'live' | 'exited' | 'missing';
  port: number | null;
}

export interface WorktreeNode {
  name: string;
  path: string | null;
  branch: string | null;
  dirty: boolean | null;
  ahead: number | null;
  behind: number | null;
  missing: boolean;
  sessions: SessionNode[];
  dev_app: DevApp | null;
}

export interface ProjectNode {
  name: string;
  repo: string;
  dev: boolean;
  worktrees: WorktreeNode[];
}

export interface Launcher {
  name: string;
  launch: string;
  provider: string | null;
  kind: 'agent' | 'terminal';
}

export interface Tree {
  projects: ProjectNode[];
  unassigned_sessions: SessionNode[];
  launchers: Launcher[];
}

export interface DevConflict {
  reason: string;
  running_worktree?: string;
  worktree?: string;
}

export interface ConflictDetail {
  code?: string;
  reason?: string;
  message?: string;
  project?: string;
  worktree?: string;
  session?: string;
  dirty?: boolean;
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

export interface WorktreeDiff {
  files: FileDiff[];
}

export interface Artifact {
  path: string;
  kind: 'markdown' | 'plaintext';
  content: string;
}

export type ProjectSource =
  { kind: 'local'; path: string } | { kind: 'github'; repository: string; destination: string };

export interface AddProjectInput {
  name: string;
  source: ProjectSource;
  worktree_root?: string;
  setup_cmd?: string;
  dev_cmd?: string;
  single_instance?: boolean;
}

export interface RegisteredProject {
  name: string;
  repo: string;
  worktree_root: string;
  setup_cmd: string | null;
  dev_cmd: string | null;
  single_instance: boolean;
}

async function post(url: string, body?: object): Promise<Response> {
  const response = await fetch(url, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 409) throw await conflictError(url, response);
  if (!response.ok) {
    throw new Error(`${url} failed: ${response.status} ${await response.text()}`);
  }
  return response;
}

// A 409 carries a typed `detail` the UI can branch on (mirroring startDevApp's conflict shape);
// anything unparseable falls back to a plain error string.
async function conflictError(url: string, response: Response): Promise<Error> {
  const text = await response.text();
  try {
    const detail = (JSON.parse(text) as { detail?: ConflictDetail | string }).detail;
    if (detail && typeof detail === 'object') {
      const error = new Error(
        `${url} conflict: ${detail.code ?? detail.reason ?? 'conflict'}`,
      ) as Error & { detail: ConflictDetail };
      error.detail = detail;
      return error;
    }
    if (typeof detail === 'string') return new Error(`${url} failed: 409 ${detail}`);
  } catch {
    // not JSON — fall through to the raw body
  }
  return new Error(`${url} failed: 409 ${text}`);
}

export async function fetchTree(): Promise<Tree> {
  const response = await fetch('/api/tree');
  if (!response.ok) throw new Error(`tree fetch failed: ${response.status}`);
  return (await response.json()) as Tree;
}

export async function addProject(input: AddProjectInput): Promise<RegisteredProject> {
  return (await post('/api/projects', input).then((response) =>
    response.json(),
  )) as RegisteredProject;
}

export async function launchSession(
  project: string,
  worktree: string,
  launcher: string,
): Promise<SessionNode> {
  return (await post('/api/sessions', { project, worktree, launcher }).then((response) =>
    response.json(),
  )) as SessionNode;
}

export async function closeSession(sessionId: string): Promise<void> {
  await post(`/api/sessions/${encodeURIComponent(sessionId)}/close`);
}

export async function createWorktree(
  project: string,
  branch: string,
  base = 'origin/main',
): Promise<WorktreeNode> {
  return (await post('/api/worktrees', { project, branch, base }).then((response) =>
    response.json(),
  )) as WorktreeNode;
}

export async function trashWorktree(
  project: string,
  worktree: string,
  allowDirty = false,
): Promise<void> {
  await post(worktreePath(project, worktree, 'trash'), {
    confirmed: true,
    allow_dirty: allowDirty,
  });
}

function worktreePath(project: string, worktree: string, suffix: string): string {
  return `/api/worktrees/${encodeURIComponent(project)}/${encodeURIComponent(worktree)}/${suffix}`;
}

function devAppPath(project: string, worktree: string, suffix: string): string {
  return `/api/dev-apps/${encodeURIComponent(project)}/${encodeURIComponent(worktree)}/${suffix}`;
}

export async function startDevApp(project: string, worktree: string): Promise<DevApp> {
  const response = await fetch(devAppPath(project, worktree, 'start'), {
    method: 'POST',
  });
  if (response.status === 409) {
    const detail = ((await response.json()) as { detail: DevConflict }).detail;
    const error = new Error(`dev app conflict: ${detail.reason}`) as Error & {
      detail: DevConflict;
    };
    error.detail = detail;
    throw error;
  }
  if (!response.ok)
    throw new Error(`start dev app failed: ${response.status} ${await response.text()}`);
  return (await response.json()) as DevApp;
}

export async function stopDevApp(project: string, worktree: string): Promise<void> {
  await post(devAppPath(project, worktree, 'stop'));
}

export async function fetchDiff(project: string, worktree: string): Promise<WorktreeDiff> {
  const response = await fetch(worktreePath(project, worktree, 'diff'));
  if (!response.ok) throw new Error(`diff fetch failed: ${response.status}`);
  return (await response.json()) as WorktreeDiff;
}

export async function fetchFile(
  project: string,
  worktree: string,
  path: string,
): Promise<Artifact> {
  const url = `${worktreePath(project, worktree, 'file')}?path=${encodeURIComponent(path)}`;
  const response = await fetch(url);
  if (!response.ok)
    throw new Error((await response.text()).trim() || `file fetch failed: ${response.status}`);
  return (await response.json()) as Artifact;
}
