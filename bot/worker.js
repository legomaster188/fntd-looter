// The Discord bot of FNTD Looter 2. The app sends how each match went to this, and the bot writes it to whoever has linked that app.
// It only tells. Nothing here can start, stop or change anything where the app runs: the app never asks it what to do.
// Of each link it keeps what bot.sql says: no names of accounts and no pictures.

const API = "https://discord.com/api/v10"
const AGENT = "DiscordBot (https://github.com/legomaster188/fntd-looter, 1)"                 // the form that Discord wants
const MOST = 1_000_000                                   // bytes, with the picture
const MINUTES = 15                                       // so long a code can be used
const DAYS = 60                                          // and so long a link is kept that nothing comes from
const LINKS = 10                                         // computers and phones of one person
const ROOM = 5000                                        // characters about all of them together. Discord takes 6000 with the rest
const LETTERS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"       // 32, without those that look like another one
const COLOURS = { won: 0x2e9e5b, lost: 0xdc3d43, run: 0x1677e6, alert: 0xffb224 }
const MANAGES = 0x18n                                    // what somebody may do who manages that channel, or the server
const CLOSED = new Set([50007, 50278, 10003, 50001, 50013])                // Discord's numbers for: the bot can't write there (any more)
const HIDDEN = 64                                        // only who typed the command sees the answer

const COMMANDS = [
  { name: "link", description: "I write to you how your macro is doing. FNTD Looter 2 shows the code under Settings", options: [
    { type: 3, name: "code", description: "The code that the app shows", required: true, max_length: 20 },
    { type: 5, name: "here", description: "In this channel instead of a direct message, if you manage it" }] },
  { name: "status", description: "Shows how your macro is doing", options: [
    { type: 5, name: "show", description: "Everybody here sees the answer, not only you" }] },
  { name: "unlink", description: "I stop writing to you and delete what I have kept about your macro" },
].map(command => ({ ...command, type: 1, contexts: [0, 1], integration_types: [0] }))          // in a server with the bot, and in a message to it

const say = (status, text) => new Response(text + "\n", { status })
const now = () => Math.floor(Date.now() / 1000)
const late = () => now() - 60 * MINUTES
/** Plain words: nothing that Discord would turn into a link or a mention. */
const line = (text, most) => String(text ?? "").replace(/[^\w .,:;'"!?()%$+&=-]+/g, " ").trim().slice(0, most)
const count = number => Math.min(1e6, Math.max(0, Math.floor(Number(number) || 0)))

export default {
  async fetch(request, env, ctx) {
    if (request.method !== "POST") return say(405, "The Discord bot of FNTD Looter 2. It tells you how your macro is doing.")
    if (!(Number(request.headers.get("content-length") ?? NaN) <= MOST)) return say(413, "too big")
    const { pathname } = new URL(request.url), from = request.headers.get("cf-connecting-ip") ?? ""
    try {
      if (pathname === "/discord") return await asked(request, env, ctx)
      const { success } = await (pathname === "/begin" ? env.CODES : env.LIMIT).limit({ key: from })
      if (!success) return say(429, "too many")
      if (pathname === "/begin") return await begin(env)
      if (pathname === "/sent") return await sent(request, env)
      if (pathname === "/end") return await end(request, env)
    } catch (error) {
      console.error(JSON.stringify({ error: String(error) }))
      return say(500, "that didn't work")
    }
    return say(404, "there is nothing here")
  },

  async scheduled(_, env) {                              // once a day
    await env.DB.prepare("DELETE FROM links WHERE at < ? OR person IS NULL AND at < ?").bind(now() - 86400 * DAYS, late()).run()
  },
}

// ---- what the app sends
/** A new code for somebody to type on Discord, and the key that the app shows from then on. */
async function begin(env) {
  const key = crypto.getRandomValues(new Uint8Array(32)).toHex()
  const code = Array.from(crypto.getRandomValues(new Uint8Array(8)), n => LETTERS[n % 32]).join("")
  await env.DB.batch([
    env.DB.prepare("DELETE FROM links WHERE person IS NULL AND at < ?").bind(late()),
    env.DB.prepare("INSERT INTO links (key, at, code) VALUES (?, ?, ?)").bind(await hash(key), now(), code)])
  return Response.json({ key, code: `${code.slice(0, 4)}-${code.slice(4)}`, minutes: MINUTES })
}

/** How a match went, or only how each account is doing. 202: nobody has typed the code yet. 410: there is no such link any more. */
async function sent(request, env) {
  const key = await hash(/^Bearer (\w{64})$/.exec(request.headers.get("authorization") ?? "")?.[1] ?? "")
  const link = await env.DB.prepare("SELECT at, person, channel FROM links WHERE key = ?").bind(key).first()
  if (!link || !link.person && link.at < late()) return say(410, "not linked")
  if (!link.person) return say(202, "nobody has typed the code yet")

  let post, accounts, picture
  try {
    const form = await request.formData()
    ;({ post, accounts } = JSON.parse(form.get("about")))
    picture = form.get("picture")
    if (!Array.isArray(accounts) || picture !== null && !await isJpeg(picture)) throw new Error("something else")
  } catch { return say(400, "I can't read that") }
  const state = accounts.slice(0, 26).map(one => ({ name: line(one?.name, 20), doing: line(one?.doing, 100), won: count(one?.won),
    lost: count(one?.lost), runs: count(one?.runs), wave: count(one?.wave) }))
  await env.DB.prepare("UPDATE links SET at = ?, state = ? WHERE key = ?").bind(now(), JSON.stringify(state), key).run()
  if (!post) return new Response(null, { status: 204 })

  const text = line(post.text, 1000), foot = line(post.foot, 200)
  const how = await write(env, link.channel, { author: { name: line(post.name, 20) || "FNTD Looter 2" }, title: line(post.title, 200),
    color: Object.hasOwn(COLOURS, post.how) ? COLOURS[post.how] : COLOURS.run, ...text && { description: text }, ...foot && { footer: { text: foot } } }, picture)
  if (how.ok) return new Response(null, { status: 204 })
  if (!CLOSED.has(how.code)) return new Response("later\n", { status: 503, headers: { "retry-after": String(Math.ceil(how.wait ?? 30)) } })
  await env.DB.prepare("DELETE FROM links WHERE key = ?").bind(key).run()                 // the bot is gone from there, or may not write any more
  return say(410, "I can't write there any more")
}

/** Somebody has pressed Unlink in the app. */
async function end(request, env) {
  const key = await hash(/^Bearer (\w{64})$/.exec(request.headers.get("authorization") ?? "")?.[1] ?? "")
  await env.DB.prepare("DELETE FROM links WHERE key = ?").bind(key).run()
  return new Response(null, { status: 204 })
}

const hash = async text => new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))).toHex()

async function isJpeg(file) {
  const bytes = new Uint8Array(file instanceof Blob ? await file.slice(0, 3).arrayBuffer() : 0)
  return bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff
}

// ---- what somebody types on Discord
async function asked(request, env, ctx) {
  const body = await request.text()
  if (!await isDiscord(request, body, env.PUBLIC_KEY)) return say(401, "that didn't come from Discord")
  const it = JSON.parse(body)
  if (it.type === 1) {                                   // Discord tries the address out, as it does when that is entered: now it can have the commands
    ctx.waitUntil(discord(env, "PUT", `/applications/${it.application_id}/commands`, COMMANDS))
    return Response.json({ type: 1 })
  }
  const person = (it.member?.user ?? it.user)?.id, chosen = Object.fromEntries((it.data?.options ?? []).map(one => [one.name, one.value]))
  if (it.type !== 2 || !person) return say(400, "I don't know that")
  if (it.data.name === "link") {                         // Discord wants an answer within 3 seconds, and the bot has to write to you first
    ctx.waitUntil(link(env, it, person, chosen).catch(error => (console.error(JSON.stringify({ error: String(error) })), "That didn't work. Try it again."))
      .then(content => discord(env, "PATCH", `/webhooks/${it.application_id}/${it.token}/messages/@original`, { content })))
    return Response.json({ type: 5, data: { flags: HIDDEN } })
  }
  const data = it.data.name === "status" ? await status(env, person) : { content: await unlink(env, person) }
  return Response.json({ type: 4, data: { ...data, flags: chosen.show && data.embeds ? 0 : HIDDEN, allowed_mentions: { parse: [] } } })
}

async function isDiscord(request, body, key) {
  const signature = request.headers.get("x-signature-ed25519") ?? "", time = request.headers.get("x-signature-timestamp") ?? ""
  if (!/^[0-9a-f]{128}$/i.test(signature)) return false
  const its = await crypto.subtle.importKey("raw", Uint8Array.fromHex(key), { name: "Ed25519" }, false, ["verify"])
  return crypto.subtle.verify({ name: "Ed25519" }, its, Uint8Array.fromHex(signature), new TextEncoder().encode(time + body))
}

async function link(env, it, person, { code = "", here = false }) {
  const typed = String(code).toUpperCase().replace(/[^0-9A-Z]/g, "")
  const found = await env.DB.prepare("SELECT key FROM links WHERE code = ? AND person IS NULL AND at >= ?").bind(typed, late()).first()
  if (!found) return `I don't know that code. Each one can be used once, within ${MINUTES} minutes: press Link in FNTD Looter 2 to get a new one.`
  let channel = it.channel_id
  const inChannel = here && it.member
  if (inChannel) {
    if (!(BigInt(it.member.permissions ?? 0) & MANAGES)) return "Only somebody who manages this channel can have it posted here. Leave out \"here\", then I write to you alone."
  } else {
    channel = (await discord(env, "POST", "/users/@me/channels", { recipient_id: person })).id
  }
  const hello = { title: "FNTD Looter 2 is linked", color: COLOURS.won,
    description: "From now on I write here how it goes. /status shows how every account is doing, and /unlink ends this." }
  if (!channel || !(await write(env, channel, hello)).ok)
    return inChannel ? "I can't write in this channel. I need to be allowed to send messages, embed links and attach files here."
      : "I can't write to you. Allow direct messages from this server in its privacy settings, then type this again."
  await env.DB.batch([
    env.DB.prepare("UPDATE links SET at = ?, code = NULL, person = ?, channel = ? WHERE key = ? AND person IS NULL").bind(now(), person, channel, found.key),
    env.DB.prepare("DELETE FROM links WHERE person = ? AND key NOT IN (SELECT key FROM links WHERE person = ? ORDER BY at DESC LIMIT ?)")
      .bind(person, person, LINKS)])
  return inChannel ? "Done. It posts in this channel now." : "Done. I have just written to you."
}

async function status(env, person) {
  const { results } = await env.DB.prepare("SELECT at, state FROM links WHERE person = ? ORDER BY at DESC").bind(person).all()
  if (!results.length) return { content: "There is no macro linked to you. In FNTD Looter 2 open Settings, press Link, and type the code after /link." }
  return { embeds: results.map(({ at, state }, i) => {
    const parts = JSON.parse(state ?? "[]").map(({ name, doing, won, lost, runs, wave }) => {
      const ended = [won || lost ? `${won} won, ${lost} lost` : "", runs ? `${runs} run${runs === 1 ? "" : "s"}, best wave ${wave}` : ""].filter(Boolean).join(". ")
      return `**${name}**: ${doing || "nothing yet"}${ended && `\n${ended}`}`
    })
    let long = 0
    const fits = parts.filter(part => (long += part.length + 2) <= ROOM / results.length)
    if (fits.length < parts.length) fits.push(`And ${parts.length - fits.length} more.`)
    return { title: results.length > 1 ? `Your macro, number ${i + 1}` : "Your macro", color: COLOURS.run,
      description: [...fits, `I last heard from it <t:${at}:R>.`].join("\n\n") }
  }) }
}

async function unlink(env, person) {
  const { meta } = await env.DB.prepare("DELETE FROM links WHERE person = ?").bind(person).run()
  return meta.changes ? "Done. I don't write to you any more, and I have deleted what I had kept." : "There is no macro linked to you."
}

// ---- what the bot does on Discord
function write(env, channel, embed, picture) {
  const message = { embeds: [embed], allowed_mentions: { parse: [] } }
  if (!picture) return discord(env, "POST", `/channels/${channel}/messages`, message)
  const form = new FormData()
  embed.image = { url: "attachment://game.jpg" }
  form.append("payload_json", JSON.stringify(message))
  form.append("files[0]", picture, "game.jpg")
  return discord(env, "POST", `/channels/${channel}/messages`, form)
}

/** ok: whether it worked. Else code is Discord's number for why not, and wait how many seconds it wants to be left alone. */
async function discord(env, method, path, what) {
  const form = what instanceof FormData
  const answer = await fetch((env.API ?? API) + path, { method, body: form ? what : JSON.stringify(what),
    headers: { authorization: `Bot ${env.TOKEN}`, "user-agent": AGENT, ...!form && { "content-type": "application/json" } } })
  const said = await answer.json().catch(() => null)
  if (!answer.ok) console.error(JSON.stringify({ discord: answer.status, code: said?.code, asked: path.split("/")[1] }))
  return { ok: answer.ok, id: said?.id, code: said?.code, wait: said?.retry_after }
}
