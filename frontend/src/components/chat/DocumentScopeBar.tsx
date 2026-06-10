interface Props {
  indexedCount: number;
  documentsLoading: boolean;
  canChangeDocument: boolean;
  onUploadClick: () => void;
  onChangeDocument: () => void;
}

export function DocumentScopeBar({
  indexedCount,
  documentsLoading,
  canChangeDocument,
  onUploadClick,
  onChangeDocument,
}: Props) {
  if (documentsLoading) {
    return null;
  }

  if (indexedCount === 0) {
    return (
      <div className="scope-bar scope-bar--warn">
        <span>No indexed documents — upload a file to start chatting.</span>
        <button type="button" className="btn btn--ghost btn--sm" onClick={onUploadClick}>
          Upload
        </button>
      </div>
    );
  }

  if (!canChangeDocument) return null;

  return (
    <div className="scope-bar scope-bar--minimal">
      <button type="button" className="scope-bar__back" onClick={onChangeDocument}>
        ← Change document
      </button>
    </div>
  );
}
