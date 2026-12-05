/**
 * modelCache.js
 * =============
 * High-performance IndexedDB cache for 3D GLB models.
 * 
 * - Caches fetched GLB blobs directly in the browser's IndexedDB.
 * - On repeat views or version revisits, loads instantly from local storage (0 network latency).
 * - Transparent fallback to standard network fetch when offline or on first load.
 */

const DB_NAME = 'archigen_3d_cache'
const DB_VERSION = 1
const STORE_NAME = 'glb_models'
const MAX_CACHE_ENTRIES = 150

let dbPromise = null
const memoryBlobUrls = new Map()
const inFlightCacheWrites = new Map()

function getDB() {
  if (dbPromise) return dbPromise

  dbPromise = new Promise((resolve, reject) => {
    if (typeof window === 'undefined' || !window.indexedDB) {
      resolve(null)
      return
    }

    const request = window.indexedDB.open(DB_NAME, DB_VERSION)

    request.onupgradeneeded = (event) => {
      const db = event.target.result
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        const store = db.createObjectStore(STORE_NAME, { keyPath: 'url' })
        store.createIndex('timestamp', 'timestamp', { unique: false })
      }
    }

    request.onsuccess = () => resolve(request.result)
    request.onerror = () => {
      console.warn('[ModelCache] IndexedDB open error:', request.error)
      resolve(null)
    }
  })

  return dbPromise
}

/**
 * Normalizes URL keys by removing dynamic auth query parameters (e.g. AWS presigned signatures)
 * so caching works reliably across sessions while keeping unique model keys.
 */
function normalizeCacheKey(url) {
  if (!url) return ''
  try {
    const parsed = new URL(url, window.location.href)
    if (parsed.pathname.includes('/guest-projects/')) return ''
    // Keep pathname as the canonical key for the model
    return parsed.origin + parsed.pathname
  } catch {
    return url.split('?')[0]
  }
}

/**
 * Synchronously returns an in-memory blob URL if this model was already
 * loaded or warmed during the current session.
 */
export function getCachedModelUrlSync(url) {
  if (!url) return null
  if (url.startsWith('blob:')) return url
  return memoryBlobUrls.get(normalizeCacheKey(url)) || null
}

/**
 * Retrieves a cached GLB Blob URL from IndexedDB.
 * Returns null if not cached.
 */
export async function getCachedModelUrl(url) {
  if (!url) return null
  if (url.startsWith('blob:')) return url

  const key = normalizeCacheKey(url)
  if (!key) return null
  const inMemory = memoryBlobUrls.get(key)
  if (inMemory) return inMemory

  const db = await getDB()
  if (!db) return null

  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readonly')
      const store = tx.objectStore(STORE_NAME)
      const request = store.get(key)

      request.onsuccess = () => {
        const record = request.result
        if (record && record.blob) {
          const blobUrl = URL.createObjectURL(record.blob)
          memoryBlobUrls.set(key, blobUrl)
          resolve(blobUrl)
        } else {
          resolve(null)
        }
      }

      request.onerror = () => resolve(null)
    } catch (e) {
      console.warn('[ModelCache] Read exception:', e)
      resolve(null)
    }
  })
}

/**
 * Checks whether a model URL is already stored in IndexedDB without creating a blob URL.
 */
export async function hasCachedModel(url) {
  if (!url) return false
  if (url.startsWith('blob:')) return true

  const key = normalizeCacheKey(url)
  if (!key) return false
  if (memoryBlobUrls.has(key)) return true

  const db = await getDB()
  if (!db) return false

  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readonly')
      const store = tx.objectStore(STORE_NAME)
      const request = store.getKey(key)
      request.onsuccess = () => resolve(Boolean(request.result))
      request.onerror = () => resolve(false)
    } catch {
      resolve(false)
    }
  })
}

/**
 * Saves a downloaded GLB ArrayBuffer/Blob to IndexedDB for instant future loads.
 */
export async function saveModelToCache(url, blobOrBuffer) {
  if (!url || !blobOrBuffer || url.startsWith('blob:')) return

  const key = normalizeCacheKey(url)
  if (!key) return
  const blob = blobOrBuffer instanceof Blob
    ? blobOrBuffer
    : new Blob([blobOrBuffer], { type: 'model/gltf-binary' })

  if (!memoryBlobUrls.has(key) && typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
    memoryBlobUrls.set(key, URL.createObjectURL(blob))
  }

  const db = await getDB()
  if (!db) return

  try {
    const tx = db.transaction(STORE_NAME, 'readwrite')
    const store = tx.objectStore(STORE_NAME)

    store.put({
      url: key,
      blob,
      size: blob.size,
      timestamp: Date.now(),
    })

    // Prune oldest entries if cache grows past limit
    const countRequest = store.count()
    countRequest.onsuccess = () => {
      if (countRequest.result > MAX_CACHE_ENTRIES) {
        const index = store.index('timestamp')
        const openCursor = index.openCursor()
        openCursor.onsuccess = (e) => {
          const cursor = e.target.result
          if (cursor) {
            store.delete(cursor.primaryKey)
          }
        }
      }
    }
  } catch (e) {
    console.warn('[ModelCache] Save exception:', e)
  }
}

/**
 * Fetches a model URL (if not already cached) and saves it to IndexedDB.
 * Deduplicates concurrent requests for the same normalized key.
 */
export function cacheModelFromUrl(url) {
  if (!url || url.startsWith('blob:') || typeof fetch !== 'function') {
    return Promise.resolve(false)
  }
  const key = normalizeCacheKey(url)
  if (!key) return Promise.resolve(false)
  if (memoryBlobUrls.has(key)) return Promise.resolve(true)

  const existing = inFlightCacheWrites.get(key)
  if (existing) return existing

  const task = (async () => {
    try {
      if (await hasCachedModel(url)) return true
      const res = await fetch(url)
      if (!res.ok) return false
      const blob = await res.blob()
      await saveModelToCache(url, blob)
      return true
    } catch {
      return false
    } finally {
      inFlightCacheWrites.delete(key)
    }
  })()

  inFlightCacheWrites.set(key, task)
  return task
}

/**
 * Pre-warms IndexedDB in the background for a list of GLB URLs using bounded concurrency.
 */
export async function warmModelCache(urls = [], { concurrency = 2 } = {}) {
  if (typeof window === 'undefined' || !window.indexedDB) return
  const seen = new Set()
  const queue = []
  for (const url of urls) {
    if (!url || typeof url !== 'string' || url.startsWith('blob:')) continue
    const key = normalizeCacheKey(url)
    if (!key || seen.has(key)) continue
    seen.add(key)
    queue.push(url)
  }
  if (!queue.length) return

  const workers = Array.from({ length: Math.min(concurrency, queue.length) }, async () => {
    while (queue.length > 0) {
      const nextUrl = queue.shift()
      if (!nextUrl) break
      await cacheModelFromUrl(nextUrl)
    }
  })
  await Promise.all(workers)
}
