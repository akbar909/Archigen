/* eslint-disable react/prop-types */

export default function AdminPagination({ page, totalPages, goToPage, loading }) {
  if (totalPages < 2) return null

  return (
    <nav className="admin-pagination" aria-label="Pagination">
      <button type="button" aria-disabled={loading || page <= 1} onClick={() => {
        if (!loading && page > 1) goToPage(page - 1)
      }}>Previous</button>
      <span aria-live="polite">Page {Math.min(page, totalPages)} of {totalPages}</span>
      <button type="button" aria-disabled={loading || page >= totalPages} onClick={() => {
        if (!loading && page < totalPages) goToPage(page + 1)
      }}>Next</button>
    </nav>
  )
}
