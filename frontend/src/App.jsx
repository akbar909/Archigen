import { lazy, Suspense, useEffect } from 'react'
import { Toaster } from 'react-hot-toast'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuthStore } from './store'
import AuthPage from './pages/AuthPage'
import LandingPage from './pages/LandingPage'
import AdminLoader from './components/admin/AdminLoader'

const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const ModelGalleryPage = lazy(() => import('./pages/ModelGalleryPage'))

const AdminLayout = lazy(() => import('./components/admin/AdminLayout'))
const AdminDashboard = lazy(() => import('./pages/admin/AdminDashboard'))
const AdminUsers = lazy(() => import('./pages/admin/AdminUsers'))
const AdminProjects = lazy(() => import('./pages/admin/AdminProjects'))
const AdminProjectDetails = lazy(() => import('./pages/admin/AdminProjectDetails'))
const AdminHealth = lazy(() => import('./pages/admin/AdminHealth'))

// eslint-disable-next-line react/prop-types
function ProtectedRoute({ children, adminOnly = false }) {
  const isAuthed = useAuthStore((state) => state.isAuthed)
  const isAdmin = useAuthStore((state) => state.isAdmin())
  const location = useLocation()

  if (!isAuthed) {
    const returnPath = location.pathname + location.search
    return <Navigate to={`/auth?redirect=${encodeURIComponent(returnPath)}`} replace />
  }

  if (adminOnly && !isAdmin) {
    return <Navigate to="/app" replace />
  }
  return children
}

// eslint-disable-next-line react/prop-types
function App({ modelsElement = null }) {
  const guestExpires = useAuthStore(state => state.user?.role === 'guest' ? state.user.expires_at : null)
  useEffect(() => {
    if (!guestExpires) return undefined
    const expiresAt = Date.parse(guestExpires)
    if (!Number.isFinite(expiresAt)) return undefined
    let timer
    const check = () => {
      const remaining = expiresAt - Date.now()
      if (remaining <= 0) useAuthStore.getState().logout({ expired: true })
      else timer = window.setTimeout(check, Math.min(remaining, 2_147_483_647))
    }
    check()
    return () => window.clearTimeout(timer)
  }, [guestExpires])
  return (
    <>
      <Toaster
        position="top-right"
        toastOptions={{
          style: {
            background: 'var(--bg-secondary)',
            color: 'var(--text-primary)',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius-sm)',
            fontSize: '0.875rem',
            fontFamily: 'Inter, sans-serif',
            boxShadow: '0 8px 24px rgba(0,0,0,0.4)',
          },
          success: { iconTheme: { primary: 'var(--accent)', secondary: 'var(--accent-ink)' } },
          error: { iconTheme: { primary: '#ef4444', secondary: 'white' } },
        }}
      />

      <Routes>
        {/* Landing page — accessible to everyone */}
        <Route path="/" element={<LandingPage />} />

        {/* 3D Model gallery inspection */}
        <Route
          path="/models"
          element={
            modelsElement || (
              <Suspense fallback={<p className="grid min-h-screen place-items-center" role="status">Loading models…</p>}>
                <ModelGalleryPage />
              </Suspense>
            )
          }
        />

        {/* Auth page */}
        <Route path="/auth" element={<AuthPage />} />

        {/* Main application workspace — requires authentication */}
        <Route
          path="/app"
          element={
            <ProtectedRoute>
              <DashboardPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/app/projects/:projectId"
          element={
            <ProtectedRoute>
              <DashboardPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/app/projects/:projectId/versions/:versionId"
          element={
            <ProtectedRoute>
              <DashboardPage />
            </ProtectedRoute>
          }
        />

        {/* Direct project URL aliases */}
        <Route
          path="/projects/:projectId"
          element={
            <ProtectedRoute>
              <DashboardPage />
            </ProtectedRoute>
          }
        />

        <Route path="/admin" element={
          <ProtectedRoute adminOnly>
            <Suspense fallback={<div className="admin-route-loading"><AdminLoader label="Loading administration…" /></div>}>
              <AdminLayout />
            </Suspense>
          </ProtectedRoute>
        }>
          <Route index element={<AdminDashboard />} />
          <Route path="users" element={<AdminUsers />} />
          <Route path="projects" element={<AdminProjects />} />
          <Route path="projects/:projectId" element={<AdminProjectDetails />} />
          <Route path="health" element={<AdminHealth />} />
        </Route>
      </Routes>
    </>
  )
}

export default App
