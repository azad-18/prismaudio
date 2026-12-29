import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

function inlineCssPlugin(): Plugin {
  return {
    name: 'inline-css',
    enforce: 'post',
    generateBundle(_, bundle) {
      const htmlAsset = bundle['index.html'];
      if (!htmlAsset || htmlAsset.type !== 'asset') return;
      let html = String(htmlAsset.source);
      const linkRe = /<link\s+rel="stylesheet"[^>]*href="\/?([^"]+\.css)"[^>]*>/g;
      html = html.replace(linkRe, (match, fileName: string) => {
        const cssAsset = bundle[fileName];
        if (!cssAsset || cssAsset.type !== 'asset') return match;
        delete bundle[fileName];
        return `<style>${String(cssAsset.source)}</style>`;
      });
      htmlAsset.source = html;
    },
  };
}

export default defineConfig({
  envPrefix: 'VITE_',
  plugins: [react(), tailwindcss(), inlineCssPlugin()],
  build: {
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
});

