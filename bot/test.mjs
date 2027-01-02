// node --test: the bot on this computer, with a database that is only in memory and a Discord that only writes down what it is asked.
import assert from "node:assert/strict"
import { generateKeyPairSync, sign } from "node:crypto"
import { readFileSync } from "node:fs"
import { DatabaseSync } from "node:sqlite"
import { beforeEach, test } from "node:test"
import worker from "./worker.js"

Uint8Array.prototype.toHex ??= function () { return Buffer.from(this).toString("hex") }                  // Node has them since 25
Uint8Array.fromHex ??= text => new Uint8Array(Buffer.from(text, "hex"))
const TABLE = readFileSync(new URL("./bot.sql", import.meta.url), "utf8")
const JPEG = Buffer.from([0xff, 0xd8, 0xff, 0xe0, ...new Array(500).fill(7)])
const { publicKey, privateKey } = generateKeyPairSync("ed25519")
const PUBLIC_KEY = publicKey.export({ format: "der", type: "spki" }).subarray(-32).toString("hex")
const ACCOUNT = { name: "Account A", doing: "Game 1, Night 3: wave 5", won: 12, lost: 1, runs: 0, wave: 0 }
const POST = { name: "Account A", how: "won", title: "Won Game 1, Night 3, Nightmare", text: "All of the health is left", foot: "12 won, 1 lost. This one took 2:41" }
let db, env, asked, answers, limits, later

const statement = (sql, values = []) => ({
  bind: (...these) => statement(sql, these),
  run: async () => ({ meta: { changes: Number(db.prepare(sql).run(...values).changes) } }),
  first: async () => db.prepare(sql).get(...values) ?? null,
  all: async () => ({ results: db.prepare(sql).all(...values) }),
})
const links = () => db.prepare("SELECT * FROM links ORDER BY at, rowid").all()
const older = (seconds, where = "1") => db.exec(`UPDATE links SET at = at - ${seconds} WHERE ${where}`)

beforeEach(() => {
  db = new DatabaseSync(":memory:")
  db.exec(TABLE)
  asked = [], answers = {}, limits = [], later = []
  const limit = name => ({ limit: async ({ key }) => (limits.push([name, key]), { success: limits.filter(one => one[0] === name).length <= env[name + "_MOST"] }) })
  env = {
    PUBLIC_KEY, TOKEN: "the-secret-of-the-bot", CODES: limit("CODES"), LIMIT: limit("LIMIT"), CODES_MOST: 99, LIMIT_MOST: 99,
    DB: { prepare: sql => statement(sql), batch: async all => { const done = []; for (const one of all) done.push(await one.run()); return done } },
  }
  globalThis.fetch = async (address, { method, headers, body }) => {
    const path = address.replace("https://discord.com/api/v10", ""), form = body instanceof FormData
    asked.push({ method, path, headers, said: JSON.parse(form ? body.get("payload_json") : body), picture: form ? body.get("files[0]") : null })
    const [status, said] = Object.entries(answers).find(([begins]) => path.startsWith(begins))?.[1] ?? [200, { id: path === "/users/@me/channels" ? "555" : "1" }]
    return said === undefined ? new Response("<html>", { status }) : Response.json(said, { status })
  }
})

async function send(path, { method = "POST", body, headers = {} } = {}) {
  const packed = new Response(body ?? ""), bytes = await packed.arrayBuffer()
  const type = body instanceof FormData ? { "content-type": packed.headers.get("content-type") } : {}
  return worker.fetch(new Request("https://bot.example" + path, { method, body: method === "POST" ? bytes : undefined,
    headers: { ...type, "content-length": String(bytes.byteLength), "cf-connecting-ip": "203.0.113.7", ...headers } }), env, { waitUntil: one => later.push(one) })
}
const begin = async () => (await send("/begin")).json()
const packed = (about, picture) => {
  const form = new FormData()
  form.append("about", typeof about === "string" ? about : JSON.stringify(about))
  if (picture) form.append("picture", new Blob([picture]), "game.jpg")
  return form
}
const sent = (key, about = { accounts: [ACCOUNT] }, picture) => send("/sent", { body: packed(about, picture), headers: { authorization: `Bearer ${key}` } })

/** Somebody types that command. Gives what they see in the end. */
async function types(name, options = {}, { who = "111", server = true, may = "0", channel = "777" } = {}) {
  const user = { id: who, username: "somebody" }
  const it = { type: 2, application_id: "42", token: "once", channel_id: channel, ...server ? { member: { user, permissions: may } } : { user },
    data: { name, options: Object.entries(options).map(([name, value]) => ({ name, value })) } }
  const answer = await discordSends(it)
  assert.equal(answer.status, 200)
  const { type, data } = await answer.json()
  await Promise.all(later)
  if (type === 4) return data
  assert.deepEqual([type, data.flags], [5, 64])
  const last = asked.at(-1)
  assert.deepEqual([last.method, last.path], ["PATCH", "/webhooks/42/once/messages/@original"])
  return last.said
}
function discordSends(it, { time = "1798790400", change = text => text } = {}) {
  const body = JSON.stringify(it), signature = sign(null, Buffer.from(time + body), privateKey).toString("hex")
  return send("/discord", { body: change(body), headers: { "x-signature-ed25519": signature, "x-signature-timestamp": time } })
}
async function linked(how = {}, options = {}) {
  const { key, code } = await begin()
  const said = await types("link", { code, ...options }, how)
  assert.match(said.content, /^Done/)
  asked.length = 0
  return key
}

test("the app gets a code to show, and nobody has typed it yet", async () => {
  const { key, code, minutes } = await begin()
  assert.match(code, /^[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}$/)
  assert.match(key, /^[0-9a-f]{64}$/)
  assert.equal(minutes, 15)
  assert.equal((await sent(key)).status, 202)
  assert.ok(!JSON.stringify(links()).includes(key), "only a hash of the key is kept")
})

test("whoever types the code gets the posts in a direct message", async () => {
  const { key, code } = await begin()
  const said = await types("link", { code: ` ${code.toLowerCase().replace("-", " ")} ` })
  assert.match(said.content, /I have just written to you/)
  assert.deepEqual(asked.map(one => [one.method, one.path]).slice(0, 2), [["POST", "/users/@me/channels"], ["POST", "/channels/555/messages"]])
  assert.deepEqual(asked[0].said, { recipient_id: "111" })
  assert.equal(asked[0].headers.authorization, "Bot the-secret-of-the-bot")
  asked.length = 0

  assert.equal((await sent(key, { accounts: [ACCOUNT], post: POST }, JPEG)).status, 204)
  const [{ path, said: message, picture }] = asked
  assert.equal(path, "/channels/555/messages")
  assert.deepEqual(message, { allowed_mentions: { parse: [] }, embeds: [{ author: { name: "Account A" }, title: "Won Game 1, Night 3, Nightmare",
    color: 0x2e9e5b, description: "All of the health is left", footer: { text: "12 won, 1 lost. This one took 2:41" }, image: { url: "attachment://game.jpg" } }] })
  assert.equal(picture.size, JPEG.length)
})

test("nothing is posted when only how it is doing was sent, and no picture is needed", async () => {
  const key = await linked()
  assert.equal((await sent(key)).status, 204)
  assert.equal(asked.length, 0)
  assert.equal((await sent(key, { accounts: [], post: { how: "alert", title: "Back in the lobby" } })).status, 204)
  assert.deepEqual(asked[0].said.embeds, [{ author: { name: "FNTD Looter 2" }, title: "Back in the lobby", color: 0xffb224 }])
})

test("a code works once, and only for some minutes", async () => {
  const { code } = await begin()
  await types("link", { code })
  assert.match((await types("link", { code }, { who: "222" })).content, /I don't know that code/)
  const other = await begin()
  older(16 * 60, "person IS NULL")
  assert.match((await types("link", { code: other.code })).content, /I don't know that code/)
  assert.equal((await sent(other.key)).status, 410)
  assert.match((await types("link", { code: "" })).content, /I don't know that code/)
  assert.deepEqual(links().map(one => one.person).sort(), ["111", null])
})

test("it posts in a channel for those who manage that", async () => {
  const { key, code } = await begin()
  assert.match((await types("link", { code, here: true }, { may: "2048" })).content, /Only somebody who manages this channel/)
  assert.equal(links()[0].person, null)
  for (const may of ["16", "8"]) {
    const one = may === "16" ? { key, code } : await begin()
    assert.match((await types("link", { code: one.code, here: true }, { may })).content, /in this channel/)
    asked.length = 0
    await sent(one.key, { accounts: [], post: POST })
    assert.equal(asked[0].path, "/channels/777/messages")
  }
})

test("in a direct message to the bot all of that works as well", async () => {
  const key = await linked({ server: false, channel: "555" }, { here: true })
  await sent(key, { accounts: [ACCOUNT], post: POST })
  assert.equal(asked[0].path, "/channels/555/messages")
  assert.match(JSON.stringify(await types("status", {}, { server: false })), /Account/)
})

test("says so when it can't write to somebody, and the code stays good", async () => {
  const { key, code } = await begin()
  answers["/channels/555"] = [403, { code: 50007, message: "Cannot send messages to this user" }]
  assert.match((await types("link", { code })).content, /I can't write to you/)
  answers["/channels/777"] = [403, { code: 50013, message: "Missing Permissions" }]
  assert.match((await types("link", { code, here: true }, { may: "16" })).content, /I can't write in this channel/)
  assert.equal((await sent(key)).status, 202)
  answers = {}
  assert.match((await types("link", { code })).content, /^Done/)
})

test("an error while it links is no silence", async t => {
  t.mock.method(console, "error", () => {})
  const { code } = await begin()
  const real = globalThis.fetch
  globalThis.fetch = async (address, how) => { if (address.endsWith("/users/@me/channels")) throw new Error("no network"); return real(address, how) }
  assert.match((await types("link", { code })).content, /That didn't work/)
})

test("the link is gone when the bot may not write there any more", async t => {
  t.mock.method(console, "error", () => {})
  for (const code of [50007, 50278, 10003, 50001, 50013]) {
    const key = await linked()
    answers["/channels/555"] = [403, { code }]
    assert.equal((await sent(key, { accounts: [], post: POST })).status, 410)
    answers = {}
    assert.equal((await sent(key)).status, 410)
  }
  assert.equal(links().length, 0)
})

test("the app tries again later when Discord is busy or out of order", async t => {
  const errors = t.mock.method(console, "error", () => {})
  const key = await linked()
  answers["/channels/555"] = [429, { message: "You are being rate limited.", retry_after: 1.3, global: false }]
  const busy = await sent(key, { accounts: [], post: POST })
  assert.deepEqual([busy.status, busy.headers.get("retry-after")], [503, "2"])
  answers["/channels/555"] = [502, undefined]
  const down = await sent(key, { accounts: [], post: POST })
  assert.deepEqual([down.status, down.headers.get("retry-after")], [503, "30"])
  assert.equal(links().length, 1)
  assert.ok(errors.mock.calls.length && !JSON.stringify(errors.mock.calls.map(one => one.arguments)).includes("555"), "no channel in the log")
})

test("/status shows each account, and only to whoever asks", async () => {
  const mine = await linked()
  await linked({ who: "222" })
  await sent(mine, { accounts: [ACCOUNT, { name: "Account B", doing: "Endless: wave 31", won: 0, lost: 0, runs: 1, wave: 87 }] })
  const { embeds, flags, content } = await types("status")
  assert.equal(flags, 64)
  assert.equal(content, undefined)
  assert.equal(embeds.length, 1)
  assert.match(embeds[0].description, /^\*\*Account A\*\*: Game 1, Night 3: wave 5\n12 won, 1 lost\n\n\*\*Account B\*\*: Endless: wave 31\n1 run, best wave 87\n\nI last heard from it <t:\d+:R>\.$/)
  assert.equal((await types("status", { show: true })).flags, 0)
  assert.match((await types("status", { show: true }, { who: "333" })).content, /There is no macro linked to you/)
  assert.equal((await types("status", { show: true }, { who: "333" })).flags, 64)
})

test("somebody with two computers sees both", async () => {
  const one = await linked(), two = await linked()
  await sent(one), await sent(two)
  const { embeds } = await types("status")
  assert.deepEqual(embeds.map(embed => embed.title), ["Your macro, number 1", "Your macro, number 2"])
})

test("one person can't fill it up", async () => {
  const keys = []
  for (let i = 0; i < 12; i++) keys.push(await linked()), older(10)
  assert.equal(links().length, 10)
  assert.equal((await sent(keys[0])).status, 410)
  assert.equal((await sent(keys[11])).status, 204)
  assert.ok((await types("status")).embeds.length <= 10)
})

test("/unlink deletes everything of whoever types it", async () => {
  const mine = await linked(), other = await linked({ who: "222" })
  await sent(mine)
  assert.match((await types("unlink")).content, /^Done/)
  assert.equal((await sent(mine)).status, 410)
  assert.equal((await sent(other)).status, 204)
  assert.match((await types("unlink")).content, /There is no macro linked to you/)
})

test("the app can end it as well", async () => {
  const key = await linked()
  assert.equal((await send("/end", { headers: { authorization: `Bearer ${key}` } })).status, 204)
  assert.equal(links().length, 0)
  assert.equal((await send("/end", { headers: { authorization: `Bearer ${key}` } })).status, 204)
})

test("nobody gets in without the key, or with something like one", async () => {
  const key = await linked(), { key: hashed } = links()[0]
  for (const authorization of ["", "Bearer", `Bearer ${hashed}`, `Bearer ${key}x`, `Bot ${key}`, `Bearer ${"0".repeat(64)}`]) {
    const answer = await send("/sent", { body: packed({ accounts: [], post: POST }), headers: { authorization } })
    assert.equal(answer.status, 410)
  }
  assert.equal(asked.length, 0)
})

test("what the app sends can't become a link, a mention or something huge", async () => {
  const key = await linked()
  const bad = "@everyone <@1> [free](https://evil.example) `code` **bold** \n# big " + "x".repeat(5000)
  await sent(key, { accounts: [{ name: bad, doing: bad, won: "9e99", lost: -4, runs: {}, wave: null }], post: { name: bad, how: "toString", title: bad, text: bad, foot: bad } })
  const [{ said }] = asked, [embed] = said.embeds
  for (const text of [embed.author.name, embed.title, embed.description, embed.footer.text]) assert.doesNotMatch(text, /[@<>[\]`*#/\n]/)
  assert.ok(embed.title.length <= 256 && embed.description.length <= 4096 && embed.footer.text.length <= 2048)
  assert.equal(embed.color, 0x1677e6)
  assert.deepEqual(said.allowed_mentions, { parse: [] })
  const { embeds } = await types("status")
  assert.match(embeds[0].description, /1000000 won, 0 lost/)
  assert.doesNotMatch(embeds[0].description.replace(/^\*\*|\*\*:|<t:\d+:R>/g, ""), /[@<>[\]`*#/]/)
})

test("all that an app can send still fits into an answer of /status", async () => {
  for (let i = 0; i < 10; i++)
    await sent(await linked(), { accounts: Array.from({ length: 40 }, () => ({ name: "Account with a name", doing: "w".repeat(300), won: 1e6, lost: 1e6, runs: 1e6, wave: 1e6 })) })
  const { embeds } = await types("status")
  assert.ok(embeds.length === 10 && embeds.every(embed => /Account with a name[^]+And \d+ more/.test(embed.description)))
  assert.ok(embeds.every(embed => embed.description.length <= 4096), "one of them is too long")
  assert.ok(embeds.reduce((sum, embed) => sum + embed.title.length + embed.description.length, 0) <= 6000, "together they are too long")
})

test("what isn't from the app is refused", async () => {
  const key = await linked(), headers = { authorization: `Bearer ${key}` }
  for (const body of [packed("{"), packed("null"), packed("{}"), packed({ accounts: [] }, Buffer.from("GIF89a")), "hello"])
    assert.equal((await send("/sent", { body, headers })).status, 400)
  assert.equal((await send("/sent", { body: packed({ accounts: [] }), headers: { ...headers, "content-length": "1000001" } })).status, 413)
  assert.equal((await send("/else")).status, 404)
  assert.equal((await send("/sent", { method: "GET" })).status, 405)
})

test("only Discord can send what somebody has typed", async () => {
  const it = { type: 1, application_id: "42" }
  assert.equal((await discordSends(it, { change: text => text.replace("42", "43") })).status, 401)
  assert.equal((await send("/discord", { body: JSON.stringify(it) })).status, 401)
  assert.equal((await send("/discord", { body: JSON.stringify(it), headers: { "x-signature-ed25519": "00".repeat(64), "x-signature-timestamp": "1" } })).status, 401)
  assert.equal(later.length, 0)
})

test("when Discord tries the address out it gets the commands", async () => {
  const answer = await discordSends({ type: 1, application_id: "42" })
  assert.deepEqual([answer.status, await answer.json()], [200, { type: 1 }])
  await Promise.all(later)
  const [{ method, path, said }] = asked
  assert.deepEqual([method, path, said.map(one => one.name)], ["PUT", "/applications/42/commands", ["link", "status", "unlink"]])
  for (const one of said.flatMap(command => [command, ...command.options ?? []])) assert.ok(one.description.length <= 100, one.description)
  for (const one of said) assert.deepEqual([one.contexts, one.integration_types], [[0, 1], [0]])
})

test("too many are too many", async () => {
  Object.assign(env, { CODES_MOST: 2, LIMIT_MOST: 3 })
  assert.deepEqual([await send("/begin"), await send("/begin"), await send("/begin")].map(one => one.status), [200, 200, 429])
  const statuses = []
  for (let i = 0; i < 4; i++) statuses.push((await sent("0".repeat(64))).status)
  assert.deepEqual(statuses, [410, 410, 410, 429])
  assert.ok(limits.every(([, key]) => key === "203.0.113.7"))
})

test("once a day it forgets what nobody uses any more", async () => {
  await linked(), await begin()
  older(16 * 60, "person IS NULL"), older(59 * 86400, "person IS NOT NULL")
  await worker.scheduled(null, env)
  assert.deepEqual(links().map(one => one.person), ["111"])
  older(2 * 86400)
  await worker.scheduled(null, env)
  assert.equal(links().length, 0)
})
