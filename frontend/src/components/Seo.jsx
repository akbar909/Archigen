/* eslint-disable react/prop-types */
import { createContext, useContext, useEffect } from 'react'
import {
  DEFAULT_OG_ALT,
  DEFAULT_OG_IMAGE,
  SITE_NAME,
  SITE_URL,
} from '../seo/seoConfig'

const SeoContext = createContext(null)

export function SeoProvider({ collector, children }) {
  return <SeoContext.Provider value={collector}>{children}</SeoContext.Provider>
}

function upsertMeta(attrName, attrValue, content) {
  if (!content) return
  let tag = document.head.querySelector(`meta[${attrName}="${attrValue}"]`)
  if (!tag) {
    tag = document.createElement('meta')
    tag.setAttribute(attrName, attrValue)
    document.head.appendChild(tag)
  }
  tag.setAttribute('content', content)
}

function removeMeta(attrName, attrValue) {
  const tag = document.head.querySelector(`meta[${attrName}="${attrValue}"]`)
  if (tag) tag.remove()
}

function upsertCanonical(href) {
  let link = document.head.querySelector('link[rel="canonical"]')
  if (!href) {
    if (link) link.remove()
    return
  }
  if (!link) {
    link = document.createElement('link')
    link.setAttribute('rel', 'canonical')
    document.head.appendChild(link)
  }
  link.setAttribute('href', href)
}

function syncJsonLd(jsonLd) {
  document.head
    .querySelectorAll('script[type="application/ld+json"][data-seo-jsonld="true"]')
    .forEach((node) => node.remove())

  if (!jsonLd) return
  const entries = Array.isArray(jsonLd) ? jsonLd : [jsonLd]
  for (const entry of entries) {
    const script = document.createElement('script')
    script.type = 'application/ld+json'
    script.dataset.seoJsonld = 'true'
    script.textContent = JSON.stringify(entry)
    document.head.appendChild(script)
  }
}

export default function Seo({
  title,
  description,
  canonicalPath,
  robots,
  noindex = false,
  ogType = 'website',
  ogImage = DEFAULT_OG_IMAGE,
  ogAlt = DEFAULT_OG_ALT,
  jsonLd = null,
}) {
  const ssrCollector = useContext(SeoContext)
  const resolvedRobots = robots || (noindex ? 'noindex, nofollow' : 'index, follow')
  const isNoindex = resolvedRobots.startsWith('noindex')
  const canonicalUrl =
    !isNoindex && canonicalPath
      ? `${SITE_URL}${canonicalPath === '/' ? '/' : canonicalPath}`
      : null

  const payload = {
    title,
    description,
    canonicalUrl,
    robots: resolvedRobots,
    ogType,
    ogImage,
    ogAlt,
    jsonLd,
    isPrivateNoindex: isNoindex,
  }

  // Record head metadata synchronously during SSR / static prerender
  if (ssrCollector) {
    ssrCollector.head = payload
  }

  useEffect(() => {
    if (title) document.title = title
    upsertMeta('name', 'description', description)
    upsertMeta('name', 'robots', resolvedRobots)

    if (isNoindex) {
      upsertCanonical(null)
      removeMeta('property', 'og:title')
      removeMeta('property', 'og:description')
      removeMeta('property', 'og:url')
      removeMeta('property', 'og:type')
      removeMeta('property', 'og:image')
      removeMeta('property', 'og:image:alt')
      removeMeta('name', 'twitter:card')
      removeMeta('name', 'twitter:title')
      removeMeta('name', 'twitter:description')
      removeMeta('name', 'twitter:image')
      syncJsonLd(null)
      return
    }

    upsertCanonical(canonicalUrl)
    upsertMeta('property', 'og:site_name', SITE_NAME)
    upsertMeta('property', 'og:type', ogType)
    upsertMeta('property', 'og:title', title)
    upsertMeta('property', 'og:description', description)
    if (canonicalUrl) upsertMeta('property', 'og:url', canonicalUrl)
    if (ogImage) {
      upsertMeta('property', 'og:image', ogImage)
      upsertMeta('property', 'og:image:alt', ogAlt)
    }
    upsertMeta('name', 'twitter:card', 'summary_large_image')
    upsertMeta('name', 'twitter:title', title)
    upsertMeta('name', 'twitter:description', description)
    if (ogImage) {
      upsertMeta('name', 'twitter:image', ogImage)
      upsertMeta('name', 'twitter:image:alt', ogAlt)
    }

    syncJsonLd(jsonLd)
  }, [
    title,
    description,
    canonicalUrl,
    resolvedRobots,
    isNoindex,
    ogType,
    ogImage,
    ogAlt,
    jsonLd,
  ])

  return null
}
