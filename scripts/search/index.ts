import { createReadStream } from "node:fs"
import { createInterface } from "node:readline"
import process from "node:process"
import { backfillEmbeddings, mapping, parseListing, promote, syncListings, upsertListings, versionedIndex, type IndexWrite } from "../../lib/server/search/ingest.ts"
import { eligibility } from "../../lib/server/search/query.ts"
import { deadline, indexName, openSearch } from "../../lib/server/search/transport.ts"

const [command, arg, extra] = process.argv.slice(2)

async function importFile(path: string, target: string) {
  // Validate the whole file before applying writes. Stream twice to bound memory.
  for (const write of [false, true]) {
    const lines = createInterface({ input: createReadStream(path), crlfDelay: Infinity })
    let batch: IndexWrite[] = []
    let number = 0
    let updated = 0
    for await (const line of lines) {
      number++
      if (!line.trim()) continue
      let item: IndexWrite
      try {
        item = parseListing(JSON.parse(line))
      } catch (error) {
        throw new Error(`Line ${number}: ${error instanceof Error ? error.message : error}`)
      }
      if (!write) continue
      batch.push(item)
      if (batch.length === 200) {
        updated += await upsertListings(batch, target)
        batch = []
      }
    }
    if (write) {
      updated += await upsertListings(batch, target)
      await openSearch(`/${target}/_refresh`, "POST", undefined, deadline(30000))
      console.info(`${updated} documents updated in ${target}`)
    }
  }
}

async function main() {
  if (command === "create" && arg) {
    await openSearch("/" + versionedIndex(arg), "PUT", mapping, deadline(30000))
    console.info(`Created ${arg}`)
  } else if (command === "promote" && arg) {
    await promote(versionedIndex(arg))
    console.info(`Alias ${indexName()} now points to ${arg}`)
  } else if (command === "import" && arg) {
    await importFile(arg, extra ? versionedIndex(extra) : indexName())
  } else if (command === "sync") {
    const target = arg ? versionedIndex(arg) : indexName()
    const items: IndexWrite[] = []
    for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
      try {
        items.push(parseListing(JSON.parse(line)))
      } catch (error) {
        let identity = "unknown"
        try { identity = JSON.parse(line)?.id ?? identity } catch {}
        console.error(`Invalid crawl record ${identity}: ${error instanceof Error ? error.message : error}`)
      }
    }
    const confirmed = await syncListings(items, target)
    if (confirmed.length) await openSearch(`/${target}/_refresh`, "POST", undefined, deadline(30000))
    console.log(JSON.stringify(confirmed))
  } else if (command === "status") {
    const target = arg ? versionedIndex(arg) : indexName()
    if (!arg) {
      await openSearch(`/_alias/${target}`, "GET", undefined, deadline(3000))
    }
    const result = await openSearch<{ count: number }>(`/${target}/_count`, "POST", {
      query: { bool: { filter: [
        ...eligibility({}, new Date()),
        { prefix: { id: "crawl-" } },
      ] } },
    }, deadline(10000))
    console.log(result.count)
  } else if (command === "backfill") {
    const target = arg ? versionedIndex(arg) : indexName()
    console.info(`${await backfillEmbeddings(target)} embeddings updated`)
  } else {
    throw new Error("Usage: create INDEX | promote INDEX | import FILE [INDEX] | sync [INDEX] | status [INDEX] | backfill [INDEX]")
  }
}

main().catch(error => {
  console.error(error instanceof Error ? error.message : error)
  process.exitCode = 1
})
