import { useCallback, useEffect, useState } from 'react';
import { fetchDiff, type WorkspaceDiff } from '../api.ts';

interface DiffPaneProps {
  paneId: string;
  project: string;
  workspace: string;
  title: string;
  onClose: (id: string) => void;
}

const sign = (kind: string) => (kind === 'add' ? '+' : kind === 'del' ? '−' : ' ');

export function DiffPane({ paneId, project, workspace, title, onClose }: DiffPaneProps) {
  const [diff, setDiff] = useState<WorkspaceDiff | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchDiff(project, workspace)
      .then((data) => {
        setDiff(data);
        setError(null);
      })
      .catch((cause: unknown) => setError(String(cause)));
  }, [project, workspace]);

  useEffect(load, [load]);

  return (
    <section className="pane diff-pane">
      <header className="pane-header">
        <span className="pane-title">{title}</span>
        <button className="pane-refresh" onClick={load} title="refresh diff">
          ↻
        </button>
        <button className="pane-close" onClick={() => onClose(paneId)} title="close pane">
          ×
        </button>
      </header>
      <div className="pane-body diff-body">
        {error ? <p className="error">{error}</p> : null}
        {diff && diff.files.length === 0 ? <p className="diff-empty">no changes</p> : null}
        {diff?.files.map((file) => (
          <div className="diff-file" key={file.path}>
            <div className="diff-file-head">
              <span className={`diff-status ${file.status}`}>{file.status}</span>
              <span className="diff-path">
                {file.old_path ? `${file.old_path} → ${file.path}` : file.path}
              </span>
              {file.binary ? (
                <span className="diff-binary">binary</span>
              ) : (
                <span className="diff-stat">
                  <span className="add">+{file.additions}</span>{' '}
                  <span className="del">−{file.deletions}</span>
                </span>
              )}
            </div>
            {file.hunks.map((hunk, hunkIndex) => (
              <div className="diff-hunk" key={`${file.path}:${hunkIndex}`}>
                <div className="diff-hunk-head">{hunk.header}</div>
                {hunk.lines.map((line, lineIndex) => (
                  <div className={`diff-line ${line.kind}`} key={lineIndex}>
                    <span className="diff-ln">{line.old_n ?? ''}</span>
                    <span className="diff-ln">{line.new_n ?? ''}</span>
                    <span className="diff-sign">{sign(line.kind)}</span>
                    <span className="diff-content">{line.content}</span>
                  </div>
                ))}
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}
