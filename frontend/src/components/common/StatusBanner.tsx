import type { BackendStatus } from "../../hooks/useBackendHealth";

interface Props {
  status: BackendStatus;
}

export function StatusBanner({ status }: Props) {
  if (status !== "offline") return null;

  return (
    <div className="status-banner status-banner--warn" role="alert">
      API offline — run <code>./run.sh</code> from the project root.
    </div>
  );
}
