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
  workspace_id?: string | null;
  memory_initialized?: boolean;
  setup?: SetupRun | null;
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
  profile_statuses?: ProfileStatus[];
}

export interface ProfileStatus {
  name: string;
  provider: string;
  agent: boolean;
  available: boolean;
  executable: string | null;
  source: string | null;
  error: string | null;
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

export type ProjectSource =
  { kind: 'local'; path: string } | { kind: 'github'; repository: string; destination: string };

export interface AddProjectInput {
  name: string;
  source: ProjectSource;
  worktree_root?: string;
  setup_cmd?: string;
  dev_cmd?: string;
  archive_cmd?: string;
  single_instance?: boolean;
}

export interface RegisteredProject {
  name: string;
  repo: string;
  worktree_root: string;
  setup_cmd: string | null;
  dev_cmd: string | null;
  archive_cmd: string | null;
  single_instance: boolean;
}

export interface WorkspaceOrientation {
  workspace_id: string;
  updated_at: string;
  title: string;
  objective: string;
  state: string;
  current_position: string;
  next_milestone: string;
  blockers: string[];
  active_documents: string[];
  recent_records: string[];
  handoff: string | null;
}

export interface ValidationIssue {
  code: string;
  message: string;
  path: string;
}

export interface HistoryEntry {
  record_id: string;
  record_type: string;
  created_at: string;
  path: string;
}

export interface WorkspaceMemoryProjection {
  map: WorkspaceOrientation;
  validation: { valid: boolean; issues: ValidationIssue[] };
  history: HistoryEntry[];
}

export interface WorkspaceCheckpointInput {
  expected_updated_at: string;
  progress: string;
  current_position?: string;
  next_milestone?: string;
  blockers?: string[];
  related?: string[];
}

export interface WorkspaceCheckpointResult {
  record_id: string;
  path: string;
  updated_at: string;
}

export interface SetupRun {
  id: string;
  workspace_id: string;
  command: string;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  exit_code: number | null;
}

export interface WorkspaceSetupProjection {
  configured: boolean;
  run: SetupRun | null;
  log: string;
  truncated: boolean;
}

export async function fetchTree(): Promise<Tree> {
  const response = await fetch('/api/tree');
  if (!response.ok) throw new Error(`tree fetch failed: ${response.status}`);
  return (await response.json()) as Tree;
}

export async function addProject(input: AddProjectInput): Promise<RegisteredProject> {
  const response = await post('/api/projects', input);
  return (await response.json()) as RegisteredProject;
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

export async function fetchWorkspaceMemory(
  project: string,
  workspace: string,
): Promise<WorkspaceMemoryProjection> {
  const response = await fetch(workspacePath(project, workspace, 'memory'));
  if (!response.ok) throw new Error(`workspace memory fetch failed: ${response.status}`);
  return (await response.json()) as WorkspaceMemoryProjection;
}

export async function initializeWorkspaceMemory(
  project: string,
  workspace: string,
  title: string,
  objective: string,
): Promise<{ workspace_id: string }> {
  const response = await post(workspacePath(project, workspace, 'memory'), {
    title,
    objective,
  });
  return (await response.json()) as { workspace_id: string };
}

export async function createWorkspaceCheckpoint(
  project: string,
  workspace: string,
  input: WorkspaceCheckpointInput,
): Promise<WorkspaceCheckpointResult> {
  const response = await post(workspacePath(project, workspace, 'checkpoints'), input);
  return (await response.json()) as WorkspaceCheckpointResult;
}

export async function fetchWorkspaceSetup(
  project: string,
  workspace: string,
): Promise<WorkspaceSetupProjection> {
  const response = await fetch(workspacePath(project, workspace, 'setup'));
  if (!response.ok) throw new Error(`workspace setup fetch failed: ${response.status}`);
  return (await response.json()) as WorkspaceSetupProjection;
}

export async function retryWorkspaceSetup(project: string, workspace: string): Promise<void> {
  await post(workspacePath(project, workspace, 'setup/retry'));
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
