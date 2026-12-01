import { useEffect, useState } from 'react'
import {
  cacheModelFromUrl,
  getCachedModelUrl,
  getCachedModelUrlSync,
} from '../utils/modelCache'

/**
 * Resolves a GLB URL through the in-memory / IndexedDB model cache.
 * Returns `null` only while checking IndexedDB on an uncached session miss,
 * or the resolved `blob:` / remote URL once ready, and warms IndexedDB on miss.
 */
export function useCachedModelUrl(rawUrl) {
  const [resolved, setResolved] = useState(() => {
    if (!rawUrl) return { source: rawUrl, url: null }
    const syncUrl = getCachedModelUrlSync(rawUrl)
    return syncUrl ? { source: rawUrl, url: syncUrl } : { source: rawUrl, url: null }
  })

  useEffect(() => {
    let cancelled = false
    if (!rawUrl) {
      setResolved({ source: rawUrl, url: null })
      return undefined
    }

    const syncUrl = getCachedModelUrlSync(rawUrl)
    if (syncUrl) {
      setResolved({ source: rawUrl, url: syncUrl })
      return undefined
    }

    getCachedModelUrl(rawUrl)
      .then((cachedBlobUrl) => {
        if (cancelled) return
        if (cachedBlobUrl) {
          setResolved({ source: rawUrl, url: cachedBlobUrl })
        } else {
          setResolved({ source: rawUrl, url: rawUrl })
          cacheModelFromUrl(rawUrl)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setResolved({ source: rawUrl, url: rawUrl })
        }
      })

    return () => {
      cancelled = true
    }
  }, [rawUrl])

  if (!rawUrl) return null
  if (resolved.source === rawUrl && resolved.url) return resolved.url
  return getCachedModelUrlSync(rawUrl)
}
