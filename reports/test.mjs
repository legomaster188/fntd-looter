// node --test: the receiver on this computer, with a pretend Discord.
import assert from "node:assert/strict"
import { afterEach, beforeEach, test } from "node:test"
import worker from "./worker.js"

const JPEG = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, ...new Array(500).fill(7)])
const DISCORD = "https://discord.com/api/webhooks/1/secret"
let sent, answer, asked, allowed, room
const env = { DISCORD, LIMIT: { limit: async ({ key }) => (asked.push(key), { success: allowed }) },
  ALL: { limit: async () => ({ success: room }) } }
const real = globalThis.fetch

beforeEach(() => {
  sent = [], asked = [], allowed = room = true, answer = new Response("{}", { status: 200 })
  globalThis.fetch = async (url, how) => (sent.push({ url: String(url), how }), answer)
})
afterEach(() => { globalThis.fetch = real })

async function report(parts = {}, { method = "POST", headers = {} } = {}) {
  const form = new FormData()
  const all = { about: "2.0.3 on Windows 10.0.26100, window 816 x 638", what: "back in the lobby", log: new Blob(["22:41 match started\n"]),
    picture: new Blob([JPEG]), ...parts }
  for (const [name, value] of Object.entries(all)) if (value !== null) form.append(name, value)
  const packed = new Response(form), body = await packed.arrayBuffer()
  return worker.fetch(new Request("https://reports.example/", { method, body: method === "POST" ? body : undefined, headers: {
    "content-type": packed.headers.get("content-type"), "content-length": String(body.byteLength), "cf-connecting-ip": "203.0.113.7", ...headers } }), env)
}

test("a report ends up in the channel, with the log and the picture", async () => {
  assert.equal((await report()).status, 204)
  const [{ url, how }] = sent, told = JSON.parse(how.body.get("payload_json"))
  assert.equal(url, DISCORD)
  assert.match(told.content, /back in the lobby/)
  assert.match(told.content, /2\.0\.3 on Windows/)
  assert.deepEqual(told.allowed_mentions, { parse: [] })
  assert.equal(await how.body.get("files[0]").text(), "22:41 match started\n")
  assert.equal(how.body.get("files[0]").name, "log.txt")
  assert.deepEqual(new Uint8Array(await how.body.get("files[1]").arrayBuffer()), JPEG)
  assert.equal(how.body.get("files[1]").name, "game.jpg")
})

test("a second picture shows what was there before", async () => {
  const earlier = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3])
  assert.equal((await report({ before: new Blob([earlier]) })).status, 204)
  assert.equal(sent[0].how.body.get("files[1]").name, "game.jpg")
  assert.equal(sent[0].how.body.get("files[2]").name, "before.jpg")
  assert.deepEqual(new Uint8Array(await sent[0].how.body.get("files[2]").arrayBuffer()), earlier)
})

test("the picture may be missing", async () => {
  assert.equal((await report({ picture: null })).status, 204)
  assert.equal(sent[0].how.body.get("files[1]"), null)
})

test("the address of whoever sent it isn't passed on", async () => {
  await report()
  assert.doesNotMatch(sent[0].how.body.get("payload_json"), /203\.0\.113/)
  assert.deepEqual(asked, ["203.0.113.7"])
})

test("nobody can shout at the channel or draw a wall of text", async () => {
  await report({ what: "@everyone ```" + "x".repeat(5000), about: "y".repeat(5000) })
  const told = JSON.parse(sent[0].how.body.get("payload_json"))
  assert.ok(told.content.length < 700 && !told.content.includes("```"))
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
  ["there is too much from one place", 429, () => ((allowed = false), report())],
  ["there is too much from everywhere", 429, () => ((room = false), report())]])
  test(`nothing gets through when ${why}`, async () => {
    assert.equal((await ask()).status, status)
    assert.equal(sent.length, 0)
  })

test("it says so as long as nobody has told it the channel", async () => {
  delete env.DISCORD
  assert.equal((await report()).status, 503)
  env.DISCORD = DISCORD
  assert.equal(sent.length, 0)
})

test("it says so when Discord doesn't take it", async () => {
  answer = new Response("no", { status: 404 })
  assert.equal((await report()).status, 502)
})
