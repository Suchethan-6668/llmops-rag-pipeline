/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_BACKEND_URL?: string;
  readonly VITE_QUERY_TIMEOUT?: string;
  readonly VITE_UPLOAD_TIMEOUT?: string;
  readonly VITE_DEFAULT_USER_DISPLAY_NAME?: string;
  readonly VITE_PHOENIX_UI_URL?: string;
  readonly VITE_SUPABASE_URL?: string;
  readonly VITE_SUPABASE_ANON_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
