import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.dirname(fileURLToPath(import.meta.url));
const backend = path.resolve(root, "../backend");
const vite = path.resolve(root, "node_modules/vite/bin/vite.js");

async function availablePort(start) {
  for (let port = start; port < start + 100; port += 1) {
    const free = await new Promise((resolve) => {
      const server = createServer();
      server.unref();
      server.once("error", () => resolve(false));
      server.listen(port, "127.0.0.1", () => server.close(() => resolve(true)));
    });
    if (free) return port;
  }
  throw new Error("没有找到可用的 FastAPI 端口");
}

const requestedApiPort = Number(process.env.VITE_API_PORT || 0);
const apiPort = requestedApiPort || await availablePort(8000);
const args = process.argv.slice(2);
const children = new Set();
let closing = false;

function stop(child) {
  if (!child?.pid || child.killed) return;
  if (process.platform === "win32") {
    spawn("taskkill", ["/pid", String(child.pid), "/t", "/f"], { stdio: "ignore" });
  } else {
    child.kill("SIGTERM");
  }
}

function shutdown(code = 0) {
  if (closing) return;
  closing = true;
  for (const child of children) stop(child);
  const timer = setTimeout(() => process.exit(code), 1500);
  timer.unref();
}

function launch(command, commandArgs, options) {
  const child = spawn(command, commandArgs, { stdio: "inherit", ...options });
  children.add(child);
  child.once("error", (error) => {
    console.error(`启动失败：${error.message}`);
    shutdown(1);
  });
  child.once("exit", (code) => {
    children.delete(child);
    if (!closing) shutdown(code || 0);
  });
  return child;
}

const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
launch(python, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(apiPort)], { cwd: backend });
launch(process.execPath, [vite, ...args], {
  cwd: root,
  env: { ...process.env, VITE_API_PROXY_TARGET: `http://127.0.0.1:${apiPort}` },
});

process.once("SIGINT", () => shutdown(0));
process.once("SIGTERM", () => shutdown(0));
process.once("exit", () => {
  for (const child of children) stop(child);
});
