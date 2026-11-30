import { fileURLToPath } from 'node:url';
import { defineConfig, loadEnv } from 'vite';

const root = fileURLToPath(new URL('.', import.meta.url));

export default defineConfig(({ mode }) => ({
  root,
  envDir: root,
  define: {
    __SURVEY_MODE__: JSON.stringify(loadEnv(mode, root, 'SURVEY_MODE').SURVEY_MODE ?? 'development'),
    __SURVEY_VERSION__: JSON.stringify(loadEnv(mode, root, 'SURVEY_VERSION').SURVEY_VERSION ?? '5'),
  },
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8000' } },
}));
