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
    const { success } = await env.LIMIT.limit({ key: request.headers.get("cf-connecting-ip") ?? "" })
    if (!success) return no(429, "too many")

    let form
    try { form = await request.formData() } catch { return no(400, "not a report") }
    const log = form.get("log"), picture = form.get("picture")
    if (!(log instanceof Blob) || !log.size) return no(400, "no log")
    if (picture !== null && !(picture instanceof Blob && await isJpeg(picture))) return no(400, "not a picture")

    const out = new FormData()
    out.append("payload_json", JSON.stringify({
      content: `**${line(form.get("what"), 300)}**\n${line(form.get("about"), 300)}`, allowed_mentions: { parse: [] } }))
    out.append("files[0]", log, "log.txt")
    if (picture) out.append("files[1]", picture, "game.jpg")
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
