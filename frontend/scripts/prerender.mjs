import fs from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT_DIR = path.resolve(__dirname, '..')
const DIST_DIR = path.join(ROOT_DIR, 'dist')
const SSR_DIR = path.join(ROOT_DIR, '.ssr-temp')

const PRERENDER_ROUTES = [
  { url: '/', outFile: path.join(DIST_DIR, 'index.html') },
  { url: '/models', outFile: path.join(DIST_DIR, 'models', 'index.html') },
  { url: '/auth', outFile: path.join(DIST_DIR, 'auth', 'index.html') },
]

function escapeAttr(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
}

function buildHeadTags(head) {
  if (!head) return ''
  const lines = []
  if (head.title) lines.push(`    <title>${escapeHtml(head.title)}</title>`)
  if (head.description) lines.push(`    <meta name="description" content="${escapeAttr(head.description)}" />`)
  if (head.robots) lines.push(`    <meta name="robots" content="${escapeAttr(head.robots)}" />`)

  if (!head.isPrivateNoindex) {
    if (head.canonicalUrl) lines.push(`    <link rel="canonical" href="${escapeAttr(head.canonicalUrl)}" />`)
    lines.push('    <meta property="og:site_name" content="ArchiGen" />')
    lines.push(`    <meta property="og:type" content="${escapeAttr(head.ogType || 'website')}" />`)
    if (head.title) lines.push(`    <meta property="og:title" content="${escapeAttr(head.title)}" />`)
    if (head.description) lines.push(`    <meta property="og:description" content="${escapeAttr(head.description)}" />`)
    if (head.canonicalUrl) lines.push(`    <meta property="og:url" content="${escapeAttr(head.canonicalUrl)}" />`)
    if (head.ogImage) {
      lines.push(`    <meta property="og:image" content="${escapeAttr(head.ogImage)}" />`)
      lines.push('    <meta property="og:image:width" content="1200" />')
      lines.push('    <meta property="og:image:height" content="630" />')
      if (head.ogAlt) lines.push(`    <meta property="og:image:alt" content="${escapeAttr(head.ogAlt)}" />`)
    }
    lines.push('    <meta name="twitter:card" content="summary_large_image" />')
    if (head.title) lines.push(`    <meta name="twitter:title" content="${escapeAttr(head.title)}" />`)
    if (head.description) lines.push(`    <meta name="twitter:description" content="${escapeAttr(head.description)}" />`)
    if (head.ogImage) {
      lines.push(`    <meta name="twitter:image" content="${escapeAttr(head.ogImage)}" />`)
      if (head.ogAlt) lines.push(`    <meta name="twitter:image:alt" content="${escapeAttr(head.ogAlt)}" />`)
    }
    if (head.jsonLd) {
      const entries = Array.isArray(head.jsonLd) ? head.jsonLd : [head.jsonLd]
      for (const entry of entries) {
        const json = JSON.stringify(entry).replaceAll('</script>', '<\\/script>')
        lines.push(`    <script type="application/ld+json" data-seo-jsonld="true">${json}</script>`)
      }
    }
  }

  return lines.join('\n')
}

function stripDefaultSeoTags(html) {
  return html
    .replace(/\s*<title>[\s\S]*?<\/title>/gi, '')
    .replace(/\s*<meta\s+name="(?:description|robots|twitter:[^"]+)"[^>]*>/gi, '')
    .replace(/\s*<meta\s+property="og:[^"]+"[^>]*>/gi, '')
    .replace(/\s*<link\s+rel="canonical"[^>]*>/gi, '')
}

async function run() {
  const templatePath = path.join(DIST_DIR, 'index.html')
  const baseTemplate = stripDefaultSeoTags(await fs.readFile(templatePath, 'utf-8'))

  const serverEntries = await fs.readdir(SSR_DIR)
  const entryFile = serverEntries.find((f) => f.startsWith('entry-server'))
  if (!entryFile) {
    throw new Error(`Could not find built entry-server bundle in ${SSR_DIR}`)
  }

  const { render } = await import(pathToFileURL(path.join(SSR_DIR, entryFile)).href)

  for (const route of PRERENDER_ROUTES) {
    const { html, head } = render(route.url)
    const headTags = buildHeadTags(head)

    let pageHtml = baseTemplate.replace('</head>', `${headTags}\n  </head>`)
    pageHtml = pageHtml.replace(
      '<div id="root"></div>',
      `<div id="root" data-prerender-route="${escapeAttr(route.url)}">${html}</div>`
    )

    await fs.mkdir(path.dirname(route.outFile), { recursive: true })
    await fs.writeFile(route.outFile, pageHtml, 'utf-8')
    console.log(`[prerender] Wrote ${path.relative(ROOT_DIR, route.outFile)} (${route.url})`)
  }
}

try {
  await run()
} finally {
  await fs.rm(SSR_DIR, { recursive: true, force: true })
}
