/* eslint-disable react/prop-types */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  fetchAdminProjects,
  deleteAdminProject,
  getApiErrorMessage,
} from '../../services'
import { toast } from 'react-hot-toast'
import AdminLoader from '../../components/admin/AdminLoader'
import AdminPagination from '../../components/admin/AdminPagination'
import useAdminPage from '../../components/admin/useAdminPage'

export default function AdminProjects() {
  const { rows: projects, page, totalPages, loading, error, goToPage, refresh } = useAdminPage(fetchAdminProjects, 'projects')
  const [deleting, setDeleting] = useState(new Set())

  const handleDelete = async (projectId) => {
    if (!window.confirm('Are you sure you want to delete this project?')) return
    setDeleting((prev) => new Set([...prev, projectId]))
    try {
      await deleteAdminProject(projectId)
      refresh()
      toast.success('Project deleted')
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to delete project'))
    } finally {
      setDeleting((prev) => {
        const next = new Set(prev)
        next.delete(projectId)
        return next
      })
    }
  }

  return (
    <div style={{ padding: '24px', overflowY: 'auto', height: '100%', boxSizing: 'border-box' }}>
      <h1 style={{ fontSize: '1.5rem', fontWeight: 700, color: 'var(--text-primary)', marginBottom: '20px' }}>
        Project Management
      </h1>

      <div className="admin-table-panel">
        <div className="admin-table-scroll">
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.875rem' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Project</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Owner</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Style</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Versions</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Updated</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Actions</th>
              </tr>
            </thead>
            <tbody aria-busy={loading} inert={loading ? '' : undefined}>
              {!error && projects.map((p) => (
                <tr
                  key={p.id}
                  style={{ borderBottom: '1px solid var(--border)', transition: 'background 0.12s' }}
                >
                  <td style={{ padding: '12px 16px', color: 'var(--text-primary)', fontWeight: 500 }}>
                    {p.name || 'Untitled Project'}
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>
                    {p.user_id ? `User ${p.user_id.slice(-6)}` : 'Unknown'}
                  </td>
                  <td style={{ padding: '12px 16px' }}>
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                        padding: '2px 8px',
                        borderRadius: 'var(--radius-sm)',
                        background: 'var(--bg-tertiary)',
                        color: 'var(--accent)',
                        fontSize: '0.7rem',
                        fontWeight: 500,
                      }}
                    >
                      {p.style || 'modern'}
                    </span>
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>
                    {p.version_count ?? 0}
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>
                    {p.updated_at ? new Date(p.updated_at).toLocaleDateString() : '—'}
                  </td>
                  <td style={{ padding: '12px 16px' }}>
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <Link
                        to={`/admin/projects/${encodeURIComponent(p.id)}${page > 1 ? `?fromPage=${page}` : ''}`}
                        aria-label={`View ${p.name || 'Untitled Project'}`}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          padding: '6px 10px',
                          borderRadius: 'var(--radius-sm)',
                          border: '1px solid var(--border)',
                          background: 'var(--bg-tertiary)',
                          color: 'var(--text-primary)',
                          fontSize: '0.75rem',
                          fontWeight: 500,
                          cursor: 'pointer',
                          textDecoration: 'none',
                        }}
                      >
                        View
                      </Link>
                      <button
                        type="button"
                        onClick={() => handleDelete(p.id)}
                        disabled={deleting.has(p.id)}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          padding: '6px 10px',
                          borderRadius: 'var(--radius-sm)',
                          border: 'none',
                          background: 'rgba(239, 68, 68, 0.1)',
                          color: 'var(--danger)',
                          fontSize: '0.75rem',
                          fontWeight: 500,
                          cursor: deleting.has(p.id) ? 'not-allowed' : 'pointer',
                        }}
                      >
                        {deleting.has(p.id) ? <span style={{ fontSize: '0.65rem' }}>…</span> : 'Delete'}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {error && (
                <tr><td colSpan={6} className="admin-table-message"><p role="alert">{error}</p></td></tr>
              )}
              {!loading && !error && projects.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ padding: '32px', textAlign: 'center', color: 'var(--text-muted)' }}>
                    No projects found
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {loading && <div className="admin-table-loader"><AdminLoader label="Loading projects…" /></div>}
      </div>
      <AdminPagination page={page} totalPages={totalPages} goToPage={goToPage} loading={loading} />
    </div>
  )
}
