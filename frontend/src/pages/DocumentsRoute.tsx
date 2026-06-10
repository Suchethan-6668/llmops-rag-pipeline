import { useOutletContext } from "react-router-dom";
import { DocumentsPage } from "../components/documents/DocumentsPage";
import type { useThreads } from "../hooks/useThreads";

export function DocumentsRoute() {
  const threads = useOutletContext<ReturnType<typeof useThreads>>();

  return <DocumentsPage backendUp={threads.backendUp} />;
}
