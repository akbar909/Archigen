import AdminLoader from '../../components/admin/AdminLoader'
/* eslint-disable react/prop-types */
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '../../store'
import {
  fetchAdminStats,
  fetchAdminHealth,
  getApiErrorMessage,
} from '../../services'
import { toast } from 'react-hot-toast'

const StatCard = ({ title, value, subtitle, accent }) => (
  <div
    style={{
      background: 'var(--bg-secondary)',
      border: '1px solid var(--border)',
      borderRadius: 'var(--radius-md)',
      padding: '16px 20px',
      display: 'flex',
      flexDirection: 'column',
      gap: '6px',
    }}
  >
    <div
      style={{
        fontSize: '0.75rem',
        fontWeight: 600,
        textTransform: 'uppercase',
        letterSpacing: '0.05em',
        color: accent ? accent : 'var(--text-secondary)',
      }}
    >
      {title}
    </div>
    <div style={{ fontSize: '1.75rem', fontWeight: 700, color: 'var(--text-primary)' }}>{value}</div>
    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{subtitle}</div>
  </div>
)

const HealthBadge = ({ status }) => {
  const isHealthy = status === 'healthy'
  return (
    <div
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
      {status}
    </div>
  )
}

export default function AdminDashboard() {
  const { user } = useAuthStore()
  const navigate = useNavigate()
  const [stats, setStats] = useState(null)
  const [health, setHealth] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const [statsData, healthData] = await Promise.all([
          fetchAdminStats(),
          fetchAdminHealth(),
        ])
        if (!cancelled) {
          setStats(statsData.stats)
          setHealth(healthData)
        }
      } catch (err) {
        toast.error(getApiErrorMessage(err, 'Failed to load admin data'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    return () => { cancelled = true }
  }, [])

  if (loading) return <div className="admin-fill-loader"><AdminLoader label="Loading admin dashboard…" /></div>

  return (
    <div style={{ padding: '24px', overflowY: 'auto', height: '100%', boxSizing: 'border-box' }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px' }}>
        <div>
          <h1 style={{ fontSize: '1.5rem', fontWeight: 700, color: 'var(--text-primary)', marginBottom: '4px' }}>
            Admin Dashboard
          </h1>
          <p style={{ fontSize: '0.875rem', color: 'var(--text-secondary)' }}>
            Welcome back, {user?.name || 'Admin'}. Manage users, projects, and system health.
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <HealthBadge status={health?.status || 'checking'} />
          <span style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>
            {new Date().toLocaleDateString()}
          </span>
        </div>
      </div>

      {/* Stat Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '16px', marginBottom: '24px' }}>
        <StatCard
          title="Total Users"
          value={stats?.users ?? 0}
          subtitle="Registered accounts"
          accent="var(--blue)"
        />
        <StatCard
          title="Admins"
          value={stats?.admins ?? 0}
          subtitle="Administrator accounts"
          accent="var(--accent)"
        />
        <StatCard
          title="Projects"
          value={stats?.projects ?? 0}
          subtitle="Total design projects"
          accent="var(--blue)"
        />
        <StatCard
          title="Designs"
          value={stats?.designs ?? 0}
          subtitle="Generated designs"
          accent="var(--accent)"
        />
        <StatCard
          title="Versions"
          value={stats?.versions ?? 0}
          subtitle="Design versions saved"
          accent="var(--blue)"
        />
      </div>

      {/* Quick Actions */}
      <div style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: '20px', marginBottom: '24px' }}>
        <h2 style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Quick Actions</h2>
        <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => navigate('/admin/users')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              padding: '10px 16px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--border)',
              background: 'var(--bg-tertiary)',
              color: 'var(--text-primary)',
              fontSize: '0.875rem',
              fontWeight: 500,
              cursor: 'pointer',
              transition: 'all 0.12s ease',
            }}
          >
            View All Users
          </button>
          <button
            type="button"
            onClick={() => navigate('/admin/projects')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              padding: '10px 16px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--border)',
              background: 'var(--bg-tertiary)',
              color: 'var(--text-primary)',
              fontSize: '0.875rem',
              fontWeight: 500,
              cursor: 'pointer',
              transition: 'all 0.12s ease',
            }}
          >
            View All Projects
          </button>
          <button
            type="button"
            onClick={() => navigate('/admin/health')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              padding: '10px 16px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--border)',
              background: 'var(--bg-tertiary)',
              color: 'var(--text-primary)',
              fontSize: '0.875rem',
              fontWeight: 500,
              cursor: 'pointer',
              transition: 'all 0.12s ease',
            }}
          >
            System Health
          </button>
        </div>
      </div>

      {/* System Status */}
      <div style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: '20px' }}>
        <h2 style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>System Status</h2>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {Object.entries(health?.checks || {}).map(([key, check]) => (
            <div
              key={key}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '10px 0',
                borderBottom: '1px solid var(--border)',
              }}
            >
              <span style={{ fontSize: '0.875rem', color: 'var(--text-secondary)' }}>{key}</span>
              <HealthBadge status={check.status} />
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}