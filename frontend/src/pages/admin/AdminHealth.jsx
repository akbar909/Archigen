import AdminLoader from '../../components/admin/AdminLoader'
/* eslint-disable react/prop-types */
import { useEffect, useState } from 'react'
import { useAuthStore } from '../../store'
import {
  fetchAdminHealth,
  getApiErrorMessage,
} from '../../services'
import { toast } from 'react-hot-toast'

const StatusBadge = ({ status }) => {
  const isHealthy = status === 'healthy'
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        padding: '4px 10px',
        borderRadius: 'var(--radius-sm)',
        background: isHealthy ? 'rgba(16, 163, 127, 0.1)' : 'rgba(239, 68, 68, 0.1)',
        border: `1px solid ${isHealthy ? 'var(--accent)' : 'var(--danger)'}`,
        color: isHealthy ? 'var(--accent)' : 'var(--danger)',
        fontSize: '0.75rem',
        fontWeight: 600,
      }}
    >
      <span
        style={{
          width: 6,
          height: 6,
          borderRadius: '50%',
          background: isHealthy ? 'var(--accent)' : 'var(--danger)',
          animation: isHealthy ? 'pulse 2s infinite' : 'none',
        }}
      />
      {status.charAt(0).toUpperCase() + status.slice(1)}
    </span>
  )
}

export default function AdminHealth() {
  const { user } = useAuthStore()
  const [health, setHealth] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const data = await fetchAdminHealth()
        if (!cancelled) setHealth(data)
      } catch (err) {
        toast.error(getApiErrorMessage(err, 'Failed to load health status'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    return () => { cancelled = true }
  }, [])

  if (loading) return <div className="admin-fill-loader"><AdminLoader label="Loading system health…" /></div>

  const overallStatus = health?.status || 'unknown'
  const checks = health?.checks || {}

  return (
    <div style={{ padding: '24px', overflowY: 'auto', height: '100%', boxSizing: 'border-box' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px' }}>
        <div>
          <h1 style={{ fontSize: '1.5rem', fontWeight: 700, color: 'var(--text-primary)' }}>System Health</h1>
          <p style={{ fontSize: '0.875rem', color: 'var(--text-secondary)' }}>
            Monitor database and service connectivity.
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <span
            style={{
              fontSize: '0.875rem',
              fontWeight: 600,
              color: overallStatus === 'healthy' ? 'var(--accent)' : 'var(--danger)',
            }}
          >
            {overallStatus.charAt(0).toUpperCase() + overallStatus.slice(1)}
          </span>
        </div>
      </div>

      <div style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: '24px' }}>
        <h2 style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Service Checks</h2>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {Object.entries(checks).map(([key, check]) => (
            <div
              key={key}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '14px 0',
                borderBottom: '1px solid var(--border)',
              }}
            >
              <div>
                <div style={{ fontSize: '0.875rem', fontWeight: 500, color: 'var(--text-primary)' }}>
                  {key.charAt(0).toUpperCase() + key.slice(1)}
                </div>
                {check.error && (
                  <div style={{ fontSize: '0.75rem', color: 'var(--danger)', marginTop: '4px' }}>
                    {check.error}
                  </div>
                )}
              </div>
              <StatusBadge status={check.status || 'unknown'} />
            </div>
          ))}
          {Object.keys(checks).length === 0 && (
            <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-muted)' }}>
              No health check data available
            </div>
          )}
        </div>
      </div>

      <div style={{ marginTop: '24px', background: 'var(--bg-secondary)', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: '24px' }}>
        <h2 style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Admin Account</h2>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div
            style={{
              width: 36,
              height: 36,
              borderRadius: '50%',
              background: 'var(--bg-tertiary)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--text-secondary)',
              fontWeight: 600,
            }}
          >
            {(user?.name || user?.email || 'A').charAt(0).toUpperCase()}
          </div>
          <div>
            <div style={{ fontSize: '0.875rem', fontWeight: 500, color: 'var(--text-primary)' }}>
              {user?.name || 'Admin User'}
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
              {user?.email || 'admin@archigen.local'}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}