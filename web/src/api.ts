import type { components } from './api-types.ts';

// Every payload shape below is the generated one — see api-types.ts, regenerated from the
// daemon's OpenAPI document by `make contract-sync` and diffed by the gate's contract-check.
type Schemas = components['schemas'];

export type SessionNode = Schemas['SessionNode'];
export type DevApp = Schemas['DevApp'];
export type WorktreeNode = Schemas['WorktreeNode'];
export type ProjectNode = Schemas['ProjectNode'];
export type Launcher = Schemas['LaunchPreset'];
export type Tree = Schemas['Tree'];
export type DiffLine = Schemas['DiffLine'];
export type DiffHunk = Schemas['Hunk'];
export type FileDiff = Schemas['FileDiff'];
export type WorktreeDiff = Schemas['WorktreeDiff'];
export type Artifact = Schemas['Artifact'];
export type ProjectSource = Schemas['AddProjectInput']['source'];
export type AddProjectInput = Schemas['AddProjectInput'];
export type RegisteredProject = Schemas['Project'];
export type CreatedWorktree = Schemas['CreatedWorktree'];
export type StartedDevApp = Schemas['StartedDevApp'];

// The 409 `detail` bodies, generated like everything else. Kept per-route rather than merged:
// `ProjectConflict.code` is an open `string`, so folding it in would make every `=== '…'` test on
// the trash union compile regardless of typos.
export type TrashConflict = Schemas['TrashConflictBody']['detail'];
export type DevConflict = Schemas['DevAppConflictBody']['detail'];
export type ProjectConflict = Schemas['ProjectConflict'];
export type ConflictDetail = TrashConflict | DevConflict | ProjectConflict;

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

// A 409 carries a typed `detail` the UI can branch on; a route that raises a plain-string detail
// (or anything unparseable) falls back to an error string.
async function conflictError(url: string, response: Response): Promise<Error> {
  const text = await response.text();
  try {
    const detail = (JSON.parse(text) as { detail?: ConflictDetail | string }).detail;
    if (detail && typeof detail === 'object') {
      const error = new Error(`${url} conflict: ${conflictLabel(detail)}`) as Error & {
        detail: ConflictDetail;
      };
      error.detail = detail;
      return error;
    }
    if (typeof detail === 'string') return new Error(`${url} failed: 409 ${detail}`);
  } catch {
    // not JSON — fall through to the raw body
  }
  return new Error(`${url} failed: 409 ${text}`);
}

// The two discriminator families are disjoint, so only a presence test reads across both; the
// tail covers a parsed body that matches neither.
function conflictLabel(detail: ConflictDetail): string {
  return ('code' in detail ? detail.code : detail.reason) ?? 'conflict';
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

// `base` is omitted rather than defaulted client-side: the daemon owns the default (origin/main),
// so an empty field in the form must not pin the branch point here.
export async function createWorktree(
  project: string,
  branch: string,
  base?: string,
): Promise<CreatedWorktree> {
  const body = base?.trim() ? { project, branch, base: base.trim() } : { project, branch };
  return (await post('/api/worktrees', body).then((response) =>
    response.json(),
  )) as CreatedWorktree;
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

export async function startDevApp(project: string, worktree: string): Promise<StartedDevApp> {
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
  return (await response.json()) as StartedDevApp;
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
