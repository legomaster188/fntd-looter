// node --test: the receiver on this computer, with a database that is only in memory.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { DatabaseSync } from "node:sqlite"
import { beforeEach, test } from "node:test"
import worker from "./worker.js"

Uint8Array.prototype.toBase64 ??= function () { return Buffer.from(this).toString("base64") }      // Node has it since 25
const TABLE = readFileSync(new URL("./reports.sql", import.meta.url), "utf8")
const JPEG = Buffer.from([0xff, 0xd8, 0xff, 0xe0, ...new Array(500).fill(7)])
let db, asked, allowed, env

const statement = (sql, values = []) => ({
  bind: (...these) => statement(sql, these),
  run: async () => ({ meta: { changes: Number(db.prepare(sql).run(...values).changes) } }),
})
const kept = () => db.prepare("SELECT * FROM reports ORDER BY id").all()

beforeEach(() => {
  db = new DatabaseSync(":memory:")
  db.exec(TABLE)
  asked = [], allowed = true
  env = {
    DB: { prepare: sql => statement(sql), batch: async all => { const done = []; for (const one of all) done.push(await one.run()); return done } },
    LIMIT: { limit: async ({ key }) => (asked.push(key), { success: allowed }) },
  }
})

async function report(parts = {}, { method = "POST", headers = {} } = {}) {
  const form = new FormData()
  const all = { about: "2.0.3 on Windows 10.0.26100, window 816 x 638", what: "back in the lobby", log: new Blob(["22:41 match started\n"]),
    picture: new Blob([JPEG]), ...parts }
  for (const [name, value] of Object.entries(all)) if (value !== null) form.append(name, value)
  const packed = new Response(form), body = await packed.arrayBuffer()
  return worker.fetch(new Request("https://reports.example/", { method, body: method === "POST" ? body : undefined, headers: {
    "content-type": packed.headers.get("content-type"), "content-length": String(body.byteLength), "cf-connecting-ip": "203.0.113.7", ...headers } }), env)
}

test("a report is kept, with the log and the picture", async () => {
  assert.equal((await report()).status, 204)
  const [one, ...more] = kept()
  assert.equal(more.length, 0)
  assert.equal(one.what, "back in the lobby")
  assert.equal(one.about, "2.0.3 on Windows 10.0.26100, window 816 x 638")
  assert.equal(one.log, "22:41 match started\n")
  assert.deepEqual(Buffer.from(one.picture, "base64"), JPEG)
  assert.equal(one.before, null)
  assert.ok(Math.abs(Date.parse(one.at.replace(" ", "T") + "Z") - Date.now()) < 5000)
})

test("a second picture shows what was there before", async () => {
  const earlier = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3])
  assert.equal((await report({ before: new Blob([earlier]) })).status, 204)
  assert.deepEqual(Buffer.from(kept()[0].before, "base64"), earlier)
  assert.deepEqual(Buffer.from(kept()[0].picture, "base64"), JPEG)
})

test("the picture may be missing", async () => {
  assert.equal((await report({ picture: null })).status, 204)
  assert.equal(kept()[0].picture, null)
})

test("where it came from isn't kept", async () => {
  await report()
  assert.doesNotMatch(JSON.stringify(kept()), /203\.0\.113/)
  assert.deepEqual(asked, ["203.0.113.7"])
})

test("what it says about itself is one short, plain line", async () => {
  await report({ what: "\u001b[2J\u202e stuck\r\n" + "x".repeat(5000), about: "y".repeat(5000) })
  const [{ what, about }] = kept()
  assert.match(what, /^\[2J stuck x+$/)
  assert.ok(what.length <= 300 && about.length <= 300)
})

for (const [why, status, ask] of [
  ["someone opens it in a browser", 405, () => report({}, { method: "GET" })],
  ["it is too big", 413, () => report({ log: new Blob(["x".repeat(1_100_000)]) })],
  ["it doesn't say how big it is", 413, () => report({}, { headers: { "content-length": "" } })],
  ["it isn't a form", 400, () => report({}, { headers: { "content-type": "text/plain" } })],
  ["the log is missing", 400, () => report({ log: null })],
  ["the log is only a word", 400, () => report({ log: "hello" })],
  ["the picture is something else", 400, () => report({ picture: new Blob(["MZ a program"]) })],
  ["the second one is", 400, () => report({ before: new Blob(["MZ a program"]) })],
  ["there is too much from one place", 429, () => ((allowed = false), report())]])
  test(`nothing is kept when ${why}`, async () => {
    assert.equal((await ask()).status, status)
    assert.equal(kept().length, 0)
  })

test("nobody can read them here", async () => {
  await report()
  for (const method of ["GET", "HEAD", "PUT", "DELETE", "OPTIONS"]) {
    const answer = await worker.fetch(new Request("https://reports.example/1?id=1", { method }), env)
    assert.equal(answer.status, 405)
    assert.doesNotMatch(await answer.text(), /lobby|match/)
  }
  assert.equal(kept().length, 1)
})

test("nobody can fill it up: only the newest 350 stay", async () => {
  const add = db.prepare("INSERT INTO reports (at, what, about, log) VALUES (datetime('now', '-2 days'), ?, '', 'x')")
  for (let i = 1; i <= 355; i++) add.run(`number ${i}`)
  await report()
  const all = kept()
  assert.equal(all.length, 350)
  assert.equal(all[0].what, "number 7")
  assert.equal(all.at(-1).what, "back in the lobby")
})

test("there are at most 300 a day, whoever sends them", async () => {
  const add = db.prepare("INSERT INTO reports (at, what, about, log) VALUES (datetime('now', ?), '', '', 'x')")
  add.run("-25 hours")
  for (let i = 0; i < 299; i++) add.run("-1 hours")
  assert.equal((await report()).status, 204)
  assert.equal((await report()).status, 429)
  assert.equal(kept().length, 301)
  db.exec("UPDATE reports SET at = datetime('now', '-25 hours') WHERE id = 2")
  assert.equal((await report()).status, 204)
})

test("one copy of the app can't use them all up, but what somebody sends by hand always comes through", async () => {
  const mine = { about: "2.0.8, copy 1a2b, Windows-11, window 816 x 638" }
  const add = db.prepare("INSERT INTO reports (at, what, about, log) VALUES (datetime('now', ?), 'lost the night', ?, 'x')")
  add.run("-25 hours", mine.about)
  for (let i = 0; i < 11; i++) add.run("-1 hours", mine.about.replace("2.0.8", "2.0.7"))        // it was updated meanwhile
  for (let i = 0; i < 20; i++) add.run("-1 hours", mine.about.replace("1a2b", "3c4d"))
  assert.equal((await report(mine)).status, 204)
  assert.equal((await report(mine)).status, 429)
  assert.equal((await report({ ...mine, what: "sent by hand" })).status, 204)
  assert.equal((await report({ about: mine.about.replace("1a2b", "5e6f") })).status, 204)
  assert.equal((await report()).status, 204)                                                    // the first versions don't say which copy
  db.exec("UPDATE reports SET at = datetime('now', '-25 hours') WHERE id IN (2, 3)")
  assert.equal((await report(mine)).status, 204)
})

test("they are deleted after 30 days", async () => {
  const add = db.prepare("INSERT INTO reports (at, what, about, log) VALUES (datetime('now', ?), ?, '', 'x')")
  add.run("-31 days", "old")
  add.run("-29 days", "newer")
  await worker.scheduled({}, env)
  assert.deepEqual(kept().map(one => one.what), ["newer"])
})

test("it says so when it couldn't keep one", async t => {
  const said = t.mock.method(console, "error", () => {})
  db.exec("DROP TABLE reports")
  assert.equal((await report()).status, 500)
  assert.match(said.mock.calls[0].arguments[0], /no such table/)
})
