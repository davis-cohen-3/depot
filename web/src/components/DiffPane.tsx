import { useCallback, useEffect, useState } from 'react';
import { fetchDiff, type WorktreeDiff } from '../api.ts';
import { BackIcon, CloseIcon, RefreshIcon } from './PaneIcons.tsx';

interface DiffPaneProps {
  paneId: string;
  project: string;
  worktree: string;
  title: string;
  onClose: (id: string) => void;
  onBack?: () => void;
}

const sign = (kind: string) => (kind === 'add' ? '+' : kind === 'del' ? '−' : ' ');

export function DiffPane({ paneId, project, worktree, title, onClose, onBack }: DiffPaneProps) {
  const [diff, setDiff] = useState<WorktreeDiff | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchDiff(project, worktree)
      .then((data) => {
        setDiff(data);
        setError(null);
      })
      .catch((cause: unknown) => setError(String(cause)));
  }, [project, worktree]);

  useEffect(load, [load]);

  const files = diff?.files.length ?? 0;
  const additions = diff?.files.reduce((total, file) => total + file.additions, 0) ?? 0;
  const deletions = diff?.files.reduce((total, file) => total + file.deletions, 0) ?? 0;

  return (
    <section className="pane">
      <header className={onBack ? 'pane-header phone-pane-header' : 'pane-header'}>
        {onBack ? (
          <button className="phone-pane-back" aria-label="Back to list" onClick={onBack}>
            <BackIcon />
          </button>
        ) : null}
        <span className="pane-title">{title}</span>
        {diff ? (
          <span className="pane-meta">
            {files} {files === 1 ? 'file' : 'files'} · <span className="add">+{additions}</span>{' '}
            <span className="del">−{deletions}</span>
          </span>
        ) : null}
        <span className="spacer" />
        <button className="pane-icon" aria-label={`Refresh ${title}`} onClick={load}>
          <RefreshIcon />
        </button>
        <button className="pane-icon" aria-label={`Close ${title}`} onClick={() => onClose(paneId)}>
          <CloseIcon />
        </button>
      </header>
      <div className="pane-body diff-body">
        {error ? <p className="error">{error}</p> : null}
        {diff && diff.files.length === 0 ? <p className="diff-empty">no changes</p> : null}
        {diff?.files.map((file) => (
          <div className="diff-file" key={file.path}>
            <div className="diff-file-head">
              <span className="diff-status">{file.status}</span>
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
