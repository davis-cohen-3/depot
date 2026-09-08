import { useCallback, useState } from 'react';
import { fetchFile, type Artifact } from '../api.ts';
import { renderMarkdown } from '../markdown.ts';
import { BackIcon, CloseIcon } from './PaneIcons.tsx';

interface MarkdownPaneProps {
  paneId: string;
  project: string;
  worktree: string;
  title: string;
  onClose: (id: string) => void;
  onBack?: () => void;
}

export function MarkdownPane({
  paneId,
  project,
  worktree,
  title,
  onClose,
  onBack,
}: MarkdownPaneProps) {
  const [input, setInput] = useState('');
  const [loaded, setLoaded] = useState<string | null>(null);
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    (target: string) => {
      const path = target.trim();
      if (!path) return;
      fetchFile(project, worktree, path)
        .then((data) => {
          setArtifact(data);
          setLoaded(path);
          setError(null);
        })
        .catch((cause: unknown) => {
          setArtifact(null);
          setLoaded(null);
          setError(String(cause));
        });
    },
    [project, worktree],
  );

  return (
    <section className="pane">
      <header className={onBack ? 'pane-header phone-pane-header' : 'pane-header'}>
        {onBack ? (
          <button className="phone-pane-back" aria-label="Back to list" onClick={onBack}>
            <BackIcon />
          </button>
        ) : null}
        <span className="pane-title">{loaded ? `${title}: ${loaded}` : title}</span>
        <span className="spacer" />
        <button className="pane-icon" aria-label={`Close ${title}`} onClick={() => onClose(paneId)}>
          <CloseIcon />
        </button>
      </header>
      <form
        className="md-path"
        onSubmit={(event) => {
          event.preventDefault();
          load(input);
        }}
      >
        <input
          value={input}
          placeholder="specs/…/spec.md or README.md"
          aria-label="artifact path"
          onChange={(event) => setInput(event.target.value)}
        />
        <button type="submit" disabled={!input.trim()}>
          open
        </button>
      </form>
      <div className="pane-body md-body">
        {error ? <p className="error">{error}</p> : null}
        {artifact?.kind === 'markdown' ? (
          <div
            className="md-rendered"
            dangerouslySetInnerHTML={{ __html: renderMarkdown(artifact.content) }}
          />
        ) : artifact ? (
          <pre className="md-plain">{artifact.content}</pre>
        ) : null}
      </div>
    </section>
  );
}
