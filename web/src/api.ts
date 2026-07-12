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
}

export async function fetchTree(): Promise<Tree> {
  const response = await fetch('/api/tree');
  if (!response.ok) throw new Error(`tree fetch failed: ${response.status}`);
  return (await response.json()) as Tree;
}
