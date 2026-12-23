// Takes the problem reports of FNTD Looter 2 and puts each one into a Discord channel. It keeps nothing, and it doesn't pass
// on where one came from. The address of the channel is a secret: npx wrangler secret put DISCORD
const MOST = 1_000_000                                   // bytes, everything together

const no = (status, why) => new Response(why + "\n", { status })
const line = (text, most) => String(text ?? "").replace(/[`\s]+/g, " ").trim().slice(0, most)

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return no(405, "FNTD Looter 2 sends its problem reports here.")
    if (!env.DISCORD) return no(503, "it doesn't know the channel yet")
    const size = Number(request.headers.get("content-length"))
    if (!(size > 0 && size <= MOST)) return no(413, "too big")
    const one = await env.LIMIT.limit({ key: request.headers.get("cf-connecting-ip") ?? "" })
    if (!one.success || !(await env.ALL.limit({ key: "all" })).success) return no(429, "too many")

    let form
    try { form = await request.formData() } catch { return no(400, "not a report") }
    const log = form.get("log"), files = [[log, "log.txt"]]
    if (!(log instanceof Blob) || !log.size) return no(400, "no log")
    for (const [name, as] of [["picture", "game.jpg"], ["before", "before.jpg"]]) {
      const picture = form.get(name)
      if (picture === null) continue
      if (!(picture instanceof Blob && await isJpeg(picture))) return no(400, "not a picture")
      files.push([picture, as])
    }

    const out = new FormData()
    out.append("payload_json", JSON.stringify({
      content: `**${line(form.get("what"), 300)}**\n${line(form.get("about"), 300)}`, allowed_mentions: { parse: [] } }))
    files.forEach(([file, as], i) => out.append(`files[${i}]`, file, as))
    const took = await fetch(env.DISCORD, { method: "POST", body: out })
    if (took.ok) return new Response(null, { status: 204 })
    console.error(JSON.stringify({ discord: took.status }))
    return no(502, "Discord didn't take it")
  },
}

async function isJpeg(blob) {
  const [a, b, c] = new Uint8Array(await blob.slice(0, 3).arrayBuffer())
  return a === 0xff && b === 0xd8 && c === 0xff
}
