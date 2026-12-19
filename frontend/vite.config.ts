import { spawn } from 'node:child_process'
import { createServer } from 'node:net'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const root = path.dirname(fileURLToPath(import.meta.url))
const backend = path.resolve(root, '../backend')

async function availablePort(start: number) {
  for (let port = start; port < start + 100; port += 1) {
    const free = await new Promise<boolean>((resolve) => {
      const server = createServer()
      server.unref()
      server.once('error', () => resolve(false))
      server.listen(port, '127.0.0.1', () => server.close(() => resolve(true)))
    })
    if (free) return port
  }
  throw new Error('没有找到可用的 FastAPI 端口')
}

async function startApi() {
  const port = await availablePort(8000)
  const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
  const child = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(port)], {
    cwd: backend,
    stdio: 'inherit',
  })

  await new Promise<void>((resolve, reject) => {
    child.once('spawn', resolve)
    child.once('error', reject)
  })

  const stop = () => {
    process.removeListener('exit', stop)
    if (!child.pid || child.exitCode !== null || child.signalCode) return
    if (process.platform === 'win32') {
      const killer = spawn('taskkill', ['/pid', String(child.pid), '/t', '/f'], { stdio: 'ignore' })
      killer.unref()
    } else {
      child.kill('SIGTERM')
    }
  }

  child.once('exit', () => process.removeListener('exit', stop))
  process.once('exit', stop)
  return { target: `http://127.0.0.1:${port}`, stop }
}

export default defineConfig(async ({ command }) => {
  const externalTarget = process.env.VITE_API_PROXY_TARGET
  const api = command === 'serve' && !externalTarget ? await startApi() : null

  return {
    // Prefer source modules over ignored JS left by earlier TypeScript builds.
    resolve: { extensions: ['.ts','.tsx','.mts','.mjs','.js','.jsx','.json'] },
    plugins: [
      vue(),
      {
        name: 'local-fastapi-lifecycle',
        configureServer(server) {
          if (api && server.httpServer) server.httpServer.once('close', api.stop)
        },
      },
    ],
    server: {
      port: 5173,
      proxy: {
        '/api': {
          target: externalTarget || api?.target || 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
    },
  }
})
