interface Props {
  name: string;
  meta: string;
  selected: boolean;
  onSelect: () => void;
}

export function DocOption({ name, meta, selected, onSelect }: Props) {
  return (
    <li>
      <button
        type="button"
        className={`new-chat-doc-option${selected ? " new-chat-doc-option--selected" : ""}`}
        onClick={onSelect}
        aria-pressed={selected}
      >
        <span className="new-chat-doc-option__check" aria-hidden="true" />
        <span className="new-chat-doc-option__body">
          <span className="new-chat-doc-option__name" title={name}>
            {name}
          </span>
          <span className="new-chat-doc-option__meta">{meta}</span>
        </span>
      </button>
    </li>
  );
}
