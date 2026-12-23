import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import path from 'path';
import { visualizer } from 'rollup-plugin-visualizer';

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