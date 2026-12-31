import { defineConfig, loadEnv, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import fs from 'fs';
import path from 'path';
import { visualizer } from 'rollup-plugin-visualizer';

function stockpulsePwaPlugin(): Plugin {
  let outDir = path.resolve(__dirname, 'dist');
  return {
    name: 'stockpulse-pwa-sw',
    apply: 'build',
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      const swPath = path.join(outDir, 'sw.js');
      if (!fs.existsSync(swPath)) return;

      const assetsDir = path.join(outDir, 'assets');
      const assetFiles: string[] = [];
      if (fs.existsSync(assetsDir)) {
        const walk = (dir: string, rel: string) => {
          for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
            const fullPath = path.join(dir, entry.name);
            const relPath = path.posix.join(rel, entry.name);
            if (entry.isDirectory()) {
              walk(fullPath, relPath);
            } else if (/\.(js|css|woff2?)$/i.test(entry.name) && !entry.name.endsWith('.map')) {
              assetFiles.push(`/assets/${relPath}`);
            }
          }
        };
        walk(assetsDir, '');
      }

      const precacheAssets = Array.from(
        new Set([
          '/',
          '/index.html',
          '/manifest.json',
          '/favicon.svg',
          '/icons/icon-192x192.png',
          '/icons/icon-512x512.png',
          '/icons/maskable-192x192.png',
          '/icons/maskable-512x512.png',
          '/icons/apple-touch-icon.png',
          ...assetFiles,
        ])
      );

      const version = process.env.npm_package_version
        ? `${process.env.npm_package_version}-${Date.now().toString(36)}`
        : Date.now().toString(36);

      const swContent = fs
        .readFileSync(swPath, 'utf-8')
        .replace('__SW_CACHE_VERSION__', version)
        .replace(
          /\/\* __PRECACHE_ASSETS__ \*\/ \[[\s\S]*?\];/,
          `${JSON.stringify(precacheAssets, null, 2)};`
        );

      fs.writeFileSync(swPath, swContent, 'utf-8');
    },
  };
}

export default defineConfig(({ mode }) => {
  // Load environment variables
  const env = loadEnv(mode, process.cwd(), 'VITE_');

  // Proxy targets: fall back to the local backend when the env uses
  // same-origin relative URLs (e.g. VITE_API_URL=/api behind nginx).
  const apiProxyTarget = env.VITE_API_URL?.startsWith('http')
    ? env.VITE_API_URL.replace(/\/api$/, '')
    : 'http://localhost:8000';
  const wsProxyTarget = /^wss?:\/\//.test(env.VITE_WS_URL || '')
    ? env.VITE_WS_URL.replace(/^ws/, 'http').replace(/\/ws$/, '')
    : 'http://localhost:8000';

  return {
    plugins: [
      tailwindcss(),
      react(),
      stockpulsePwaPlugin(),
      visualizer({ open: false, filename: 'bundle-analysis.html', gzipSize: true, brotliSize: true }),
    ],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
        '@components': path.resolve(__dirname, './src/components'),
        '@stores': path.resolve(__dirname, './src/stores'),
        '@lib': path.resolve(__dirname, './src/lib'),
        '@hooks': path.resolve(__dirname, './src/hooks'),
        '@types': path.resolve(__dirname, './src/types'),
        '@utils': path.resolve(__dirname, './src/utils'),
        '@api': path.resolve(__dirname, './src/api'),
        '@mocks': path.resolve(__dirname, './src/mocks'),
      },
    },
    define: {
      // Make env variables available at build time
      'import.meta.env.VITE_APP_VERSION': JSON.stringify(process.env.npm_package_version || '0.0.0'),
      'import.meta.env.VITE_BUILD_TIME': JSON.stringify(new Date().toISOString()),
    },
    legacy: {
      // Prevent WebSocket connection failure when client reconnects across server restarts or stale tokens
      skipWebSocketTokenCheck: true,
    },
    server: {
      port: parseInt(env.VITE_PORT || '5173'),
      // true → dual-stack bind (:: accepts IPv4-mapped too); '0.0.0.0' left ::1 unreachable
      host: true,
      strictPort: true,
      // No custom `hmr` object: a clientPort equal to the server port is redundant
      // and defining hmr as an object disables Vite's automatic direct-connection
      // fallback when the HMR websocket fails (e.g. after a dev-server restart).
      proxy: {
        '/api': {
          target: apiProxyTarget,
          changeOrigin: true,
          secure: false,
        },
        '/ws': {
          target: wsProxyTarget,
          changeOrigin: true,
          ws: true,
          secure: false,
        },
      },
    },
    build: {
      target: 'es2022',
      minify: 'esbuild',
      cssMinify: true,
      modulePreload: {
        polyfill: true,
      },
      rollupOptions: {
        output: {
          manualChunks: {
            vendor: ['react', 'react-dom', 'react-router-dom'],
            query: ['@tanstack/react-query'],
            charts: ['lightweight-charts', 'recharts'],
            utils: ['zustand', 'clsx', 'tailwind-merge', 'date-fns', 'zod'],
            forms: ['react-hook-form', '@hookform/resolvers'],
          },
        },
      },
      sourcemap: mode !== 'production',
    },
    optimizeDeps: {
      include: [
        'react',
        'react-dom',
        'react-router-dom',
        'zustand',
        '@tanstack/react-query',
        'clsx',
        'tailwind-merge',
        'date-fns',
        'zod',
        'lucide-react',
      ],
    },
  };
});