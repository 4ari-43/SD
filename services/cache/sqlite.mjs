import { createServer } from "node:http"
import { mkdirSync } from "node:fs"
import { dirname } from "node:path"
import { DatabaseSync } from "node:sqlite"

const path = process.argv[2] ?? "infra/data/search-cache.sqlite"
const port = Number(process.argv[3] ?? 8003)
mkdirSync(dirname(path), { recursive: true })
const db = new DatabaseSync(path)
db.exec("PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 1000")
db.exec("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, expires_at INTEGER NOT NULL)")
const read = db.prepare("SELECT value FROM cache WHERE key = ? AND expires_at > ?")
const put = db.prepare("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)")
const expire = db.prepare("DELETE FROM cache WHERE expires_at <= ?")
setInterval(() => expire.run(Date.now()), 60_000).unref()

createServer(async (request, response) => {
  const send = (status, body) => {
    response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store" })
    response.end(JSON.stringify(body))
  }
  if (request.method === "GET" && request.url === "/health") return send(200, { ready: true, storage: "sqlite" })
  const key = /^\/cache\/((?:page|embedding)(?::|%3A)[a-f0-9-]{1,64})$/i.exec(request.url ?? "")?.[1]
  if (!key) return send(404, { detail: "Unknown cache key" })
  const decoded = decodeURIComponent(key)
  try {
    if (request.method === "GET") {
      const found = read.get(decoded, Date.now())
      return send(200, { value: found ? JSON.parse(found.value) : null })
    }
    if (request.method !== "PUT") return send(405, { detail: "Method unavailable" })
    const chunks = []
    let size = 0
    for await (const chunk of request) {
      size += chunk.length
      if (size > 8 * 1024 * 1024) return send(413, { detail: "Cache entry too large" })
      chunks.push(chunk)
    }
    let entry
    try {
      entry = JSON.parse(Buffer.concat(chunks).toString("utf8"))
    } catch {
      return send(422, { detail: "Invalid cache entry" })
    }
    if (!entry || !Object.hasOwn(entry, "value") || !Number.isInteger(entry.ttl) || entry.ttl < 1 || entry.ttl > 86400) {
      return send(422, { detail: "Invalid cache entry" })
    }
    put.run(decoded, JSON.stringify(entry.value), Date.now() + entry.ttl * 1000)
    return send(200, { ok: true })
  } catch (error) {
    console.error("Cache operation failed:", error.message)
    return send(503, { detail: "Cache unavailable" })
  }
}).listen(port, "127.0.0.1", () => console.log("SQLite cache listening on loopback port", port))
