interface Props {
  label?: string;
  size?: "sm" | "md";
}

export function Spinner({ label, size = "md" }: Props) {
  return (
    <span className={`spinner-wrap spinner-wrap--${size}`} role="status">
      <span className="spinner" aria-hidden="true" />
      {label ? <span className="spinner-wrap__label">{label}</span> : null}
    </span>
  );
}
