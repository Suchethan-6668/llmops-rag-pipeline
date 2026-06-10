export const MAIN_CONTENT_MAX = "42rem";
export const MAX_UPLOAD_MB = 20;
export const THREAD_TITLE_MAX = 60;
export const CONTEXT_PREVIEW_MAX = 1500;

export const STARTUP_GRACE_MS = 15_000;
export const HEALTH_RETRIES = 3;
export const HEALTH_RETRY_DELAY_MS = 2000;

export const DEFAULT_USER_DISPLAY_NAME =
  import.meta.env.VITE_DEFAULT_USER_DISPLAY_NAME ?? "Local User";

export const PHOENIX_UI_URL =
  import.meta.env.VITE_PHOENIX_UI_URL ?? "http://localhost:6006";

export const SUGGESTION_PROMPTS = [
  {
    label: "Summarize my documents",
    prompt: "Provide a concise summary of my uploaded documents.",
  },
  {
    label: "Generate interview questions",
    prompt:
      "Generate interview questions based on the skills and experience in my documents.",
  },
  {
    label: "Extract key skills",
    prompt: "Extract and list the key skills mentioned across my uploaded documents.",
  },
  {
    label: "Find important information",
    prompt:
      "What are the most important facts and details in my uploaded documents?",
  },
] as const;
