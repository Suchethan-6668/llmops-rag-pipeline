export function normalizeDocName(name: string): string {
  return name.trim().toLowerCase();
}

/** True if an indexed document already uses this filename. */
export function isFilenameAlreadyIndexed(
  filename: string,
  indexedFilenames: string[],
): boolean {
  const norm = normalizeDocName(filename);
  return indexedFilenames.some((f) => normalizeDocName(f) === norm);
}
