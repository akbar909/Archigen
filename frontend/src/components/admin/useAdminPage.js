import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { getApiErrorMessage } from '../../services'

const PAGE_SIZE = 10

export default function useAdminPage(fetchPage, resource) {
  const [params, setParams] = useSearchParams()
  const requestedPage = Number(params.get('page'))
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState(null)

  useEffect(() => {
    const controller = new AbortController()

    fetchPage(page, PAGE_SIZE, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return
        const totalPages = Math.max(1, Math.ceil(data.total / PAGE_SIZE))
        if (page > totalPages) {
          setParams(totalPages === 1 ? {} : { page: totalPages }, { replace: true })
          return
        }
        setResult({ page, revision, rows: data[resource], total: data.total, totalPages })
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setResult((previous) => ({
            ...previous,
            page,
            revision,
            error: getApiErrorMessage(error, `Failed to load ${resource}`),
          }))
        }
      })

    return () => controller.abort()
  }, [fetchPage, resource, page, revision, setParams])

  const current = result?.page === page && result.revision === revision ? result : null

  return {
    rows: result?.rows ?? [],
    total: result?.total,
    totalPages: result?.totalPages ?? 1,
    page,
    loading: !current,
    error: current?.error,
    goToPage: (nextPage) => setParams(nextPage === 1 ? {} : { page: nextPage }),
    refresh: () => setRevision((value) => value + 1),
  }
}
