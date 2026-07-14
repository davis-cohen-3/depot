import { useCallback, useState } from 'react';
import { fetchFile, type Artifact } from '../api.ts';
import { renderMarkdown } from '../markdown.ts';

interface MarkdownPaneProps {
  paneId: string;
  project: string;
  workspace: string;
  title: string;
  onClose: (id: string) => void;
}

export function MarkdownPane({ paneId, project, workspace, title, onClose }: MarkdownPaneProps) {
  const [input, setInput] = useState('');
  const [loaded, setLoaded] = useState<string | null>(null);
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    (target: string) => {
      const path = target.trim();
      if (!path) return;
      fetchFile(project, workspace, path)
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
    [project, workspace],
  );

  return (
    <section className="pane md-pane">
      <header className="pane-header">
        <span className="pane-title">{loaded ? `${title}: ${loaded}` : title}</span>
        <button className="pane-close" onClick={() => onClose(paneId)} title="close pane">
          ×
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
