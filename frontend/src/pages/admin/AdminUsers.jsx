/* eslint-disable react/prop-types */
import { useState } from 'react'
import { useAuthStore } from '../../store'
import {
  fetchAdminUsers,
  updateAdminUserRole,
  deleteAdminUser,
  getApiErrorMessage,
} from '../../services'
import { toast } from 'react-hot-toast'
import AdminLoader from '../../components/admin/AdminLoader'
import AdminPagination from '../../components/admin/AdminPagination'
import useAdminPage from '../../components/admin/useAdminPage'

export default function AdminUsers() {
  const { user } = useAuthStore()
  const { rows: users, total, page, totalPages, loading, error, goToPage, refresh } = useAdminPage(fetchAdminUsers, 'users')
  const [saving, setSaving] = useState(new Set())

  const handleRoleChange = async (userId, currentRole, newRole) => {
    if (currentRole === newRole) return
    if (user?.id === userId && newRole !== 'admin') {
      toast.error('Cannot demote yourself')
      return
    }
    setSaving((prev) => new Set([...prev, userId]))
    try {
      await updateAdminUserRole(userId, newRole)
      refresh()
      toast.success(`Role updated to ${newRole}`)
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to update role'))
    } finally {
      setSaving((prev) => {
        const next = new Set(prev)
        next.delete(userId)
        return next
      })
    }
  }

  const handleDelete = async (userId) => {
    if (!window.confirm('Are you sure you want to delete this user?')) return
    if (user?.id === userId) {
      toast.error('Cannot delete yourself')
      return
    }
    setSaving((prev) => new Set([...prev, userId]))
    try {
      await deleteAdminUser(userId)
      refresh()
      toast.success('User deleted')
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to delete user'))
    } finally {
      setSaving((prev) => {
        const next = new Set(prev)
        next.delete(userId)
        return next
      })
    }
  }

  return (
    <div style={{ padding: '24px', overflowY: 'auto', height: '100%', boxSizing: 'border-box' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '20px' }}>
        <h1 style={{ fontSize: '1.5rem', fontWeight: 700, color: 'var(--text-primary)' }}>User Management</h1>
        <span style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>
          {total != null && `${total} total users`}
        </span>
      </div>

      <div className="admin-table-panel">
        <div className="admin-table-scroll">
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.875rem' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Avatar</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Name</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Email</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Role</th>
                <th style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.7rem', textTransform: 'uppercase' }}>Actions</th>
              </tr>
            </thead>
            <tbody aria-busy={loading} inert={loading ? '' : undefined}>
              {!error && users.map((u) => (
                <tr
                  key={u.id}
                  style={{ borderBottom: '1px solid var(--border)', transition: 'background 0.12s' }}
                >
                  <td style={{ padding: '12px 16px' }}>
                    <div
                      style={{
                        width: 32,
                        height: 32,
                        borderRadius: '50%',
                        background: 'var(--bg-tertiary)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: 'var(--text-secondary)',
                        fontWeight: 600,
                        fontSize: '0.85rem',
                      }}
                    >
                      {(u.name || u.email).charAt(0).toUpperCase()}
                    </div>
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-primary)', fontWeight: 500 }}>
                    {u.name || 'Unnamed'}
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>
                    {u.email}
                  </td>
                  <td style={{ padding: '12px 16px' }}>
                    <select
                      value={u.role}
                      onChange={(e) => handleRoleChange(u.id, u.role, e.target.value)}
                      disabled={saving.has(u.id)}
                      style={{
                        padding: '4px 8px',
                        borderRadius: 'var(--radius-sm)',
                        border: '1px solid var(--border)',
                        background: 'var(--bg-tertiary)',
                        color: 'var(--text-primary)',
                        fontSize: '0.75rem',
                        cursor: saving.has(u.id) ? 'not-allowed' : 'pointer',
                      }}
                    >
                      <option value="user">User</option>
                      <option value="admin">Admin</option>
                    </select>
                  </td>
                  <td style={{ padding: '12px 16px' }}>
                    <button
                      type="button"
                      onClick={() => handleDelete(u.id)}
                      disabled={saving.has(u.id) || u.id === user?.id}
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
                        cursor: saving.has(u.id) || u.id === user?.id ? 'not-allowed' : 'pointer',
                      }}
                    >
                      {saving.has(u.id) ? <span style={{ fontSize: '0.65rem' }}>…</span> : 'Delete'}
                    </button>
                  </td>
                </tr>
              ))}
              {error && (
                <tr><td colSpan={5} className="admin-table-message"><p role="alert">{error}</p></td></tr>
              )}
              {!loading && !error && users.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ padding: '32px', textAlign: 'center', color: 'var(--text-muted)' }}>
                    No users found
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {loading && <div className="admin-table-loader"><AdminLoader label="Loading users…" /></div>}
      </div>

      <AdminPagination page={page} totalPages={totalPages} goToPage={goToPage} loading={loading} />
    </div>
  )
}
