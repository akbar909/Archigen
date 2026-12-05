import { lazy, Suspense } from 'react'
import { Toaster } from 'react-hot-toast'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuthStore } from './store'
import AuthPage from './pages/AuthPage'
import LandingPage from './pages/LandingPage'

const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const ModelGalleryPage = lazy(() => import('./pages/ModelGalleryPage'))

function ProtectedRoute({ children }) {
  const isAuthed = useAuthStore((state) => state.isAuthed)
  const location = useLocation()

  if (!isAuthed) {
    const returnPath = location.pathname + location.search
    return <Navigate to={`/auth?redirect=${encodeURIComponent(returnPath)}`} replace />
  }

  return (
    <Suspense fallback={<p className="grid min-h-screen place-items-center" role="status">Loading workspace…</p>}>
      {children}
    </Suspense>
  )
}

function App() {
  const isAuthed = useAuthStore((state) => state.isAuthed)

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
          success: { iconTheme: { primary: '#10a37f', secondary: 'white' } },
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
            <Suspense fallback={<p className="grid min-h-screen place-items-center" role="status">Loading models…</p>}>
              <ModelGalleryPage />
            </Suspense>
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
        <Route
          path="/projects/:projectId/versions/:versionId"
          element={
            <ProtectedRoute>
              <DashboardPage />
            </ProtectedRoute>
          }
        />

        {/* Catch-all fallback */}
        <Route path="*" element={<Navigate to={isAuthed ? '/app' : '/'} replace />} />
      </Routes>
    </>
  )
}

export default App
