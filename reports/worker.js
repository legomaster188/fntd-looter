// Takes the problem reports of FNTD Looter 2 and keeps them for 30 days. Nobody can read them here, and where one came from
// isn't kept. Only whoever runs this gets at them:
// npx wrangler d1 execute fntd-looter-reports --remote --command "SELECT id, at, what, about FROM reports"

const MOST = 1_000_000                                   // bytes, everything together
const KEEP = 350                                         // reports, so that nobody can fill it up: the database takes 500 MB
const DAY = 300                                          // reports, whoever sends them. LIMIT lets more through than it says
const COPY = 12                                          // of them from one copy of the app, besides those sent by hand

const no = (status, why) => new Response(why + "\n", { status })
const line = text => String(text ?? "").replace(/[^!-~]+/g, " ").trim().slice(0, 300)

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return no(405, "FNTD Looter 2 sends its problem reports here.")
    const size = Number(request.headers.get("content-length"))
    if (!(size > 0 && size <= MOST)) return no(413, "too big")
    const { success } = await env.LIMIT.limit({ key: request.headers.get("cf-connecting-ip") ?? "" })
    if (!success) return no(429, "too many")

    let form
    try { form = await request.formData() } catch { return no(400, "not a report") }
    const log = form.get("log")
    if (!(log instanceof Blob) || !log.size) return no(400, "no log")
    const what = line(form.get("what")), about = line(form.get("about"))
    const copy = what === "sent by hand" ? undefined : /, copy ([0-9a-f]{4}),/.exec(about)?.[1]
    const picture = await jpeg(form.get("picture")), before = await jpeg(form.get("before"))
    if (picture === undefined || before === undefined) return no(400, "not a picture")

    try {
      const [added] = await env.DB.batch([
        env.DB.prepare(`INSERT INTO reports (what, about, log, picture, before) SELECT ?, ?, ?, ?, ? WHERE
            coalesce((SELECT at FROM reports WHERE id = (SELECT max(id) FROM reports) + 1 - ?), '') < datetime('now', '-1 day') AND
            (SELECT count(*) FROM reports WHERE about LIKE ? AND at >= datetime('now', '-1 day') AND what <> 'sent by hand') < ?`)
          .bind(what, about, await log.text(), picture, before, DAY, copy ? `%, copy ${copy},%` : null, COPY),
        env.DB.prepare("DELETE FROM reports WHERE id <= (SELECT max(id) FROM reports) - ?").bind(KEEP)])
      if (!added.meta.changes) return no(429, "too many today")
    } catch (error) {
      console.error(JSON.stringify({ error: String(error) }))
      return no(500, "it couldn't be kept")
    }
    return new Response(null, { status: 204 })
  },

  async scheduled(_, env) {                              // once a day
    await env.DB.prepare("DELETE FROM reports WHERE at < datetime('now', '-30 days')").run()
  },
}

/** A picture in base64, null if there is none, undefined if it is something else. */
async function jpeg(file) {
  if (file === null) return null
  const bytes = new Uint8Array(file instanceof Blob ? await file.arrayBuffer() : 0)
  return bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff ? bytes.toBase64() : undefined
}
