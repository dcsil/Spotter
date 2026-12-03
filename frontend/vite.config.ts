import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

const footageDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../data/footage");
const prefix = "/live-feed/";

function sendFootage(req: http.IncomingMessage, res: http.ServerResponse, next: () => void) {
  const url = req.url?.split("?")[0] ?? "";
  if (!url.startsWith(prefix)) {
    next();
    return;
  }
  const name = path.basename(decodeURIComponent(url.slice(prefix.length)));
  if (!name || name === "." || name === "..") {
    res.statusCode = 400;
    res.end();
    return;
  }
  const file = path.join(footageDir, name);
  let stat: fs.Stats;
  try {
    stat = fs.statSync(file);
  } catch {
    res.statusCode = 404;
    res.end();
    return;
  }
  if (!stat.isFile()) {
    res.statusCode = 404;
    res.end();
    return;
  }
  const size = stat.size;
  res.setHeader("Content-Type", "video/mp4");
  res.setHeader("Accept-Ranges", "bytes");
  const range = req.headers.range;
  if (range) {
    const match = /^bytes=(\d+)-(\d*)$/.exec(range);
    if (!match) {
      res.statusCode = 416;
      res.end();
      return;
    }
    const start = Number(match[1]);
    const end = match[2] ? Number(match[2]) : size - 1;
    if (start >= size || end >= size || start > end) {
      res.statusCode = 416;
      res.setHeader("Content-Range", `bytes */${size}`);
      res.end();
      return;
    }
    res.statusCode = 206;
    res.setHeader("Content-Range", `bytes ${start}-${end}/${size}`);
    res.setHeader("Content-Length", String(end - start + 1));
    fs.createReadStream(file, { start, end }).pipe(res);
    return;
  }
  res.setHeader("Content-Length", String(size));
  fs.createReadStream(file).pipe(res);
}

function liveFeedPlugin(): Plugin {
  return {
    name: "live-feed",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        sendFootage(req, res, next);
      });
    },
    configurePreviewServer(server) {
      server.middlewares.use((req, res, next) => {
        sendFootage(req, res, next);
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), liveFeedPlugin()],
  resolve: {
    alias: {
      "@": path.resolve(path.dirname(fileURLToPath(import.meta.url)), "src"),
    },
  },
  server: {
    port: 5173,
  },
});
