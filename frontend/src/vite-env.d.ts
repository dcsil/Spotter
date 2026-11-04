/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL: string;
  readonly VITE_EVENT_ID?: string;
  readonly VITE_MOCK_DEMO2?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
