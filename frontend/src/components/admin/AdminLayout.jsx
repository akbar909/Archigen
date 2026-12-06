import { Suspense, useState } from 'react'
import { Outlet } from 'react-router-dom'
import { Menu, PanelLeft } from 'lucide-react'
import AdminSidebar from './AdminSidebar'
import AdminLoader from './AdminLoader'
import Seo from '../Seo'
import { ROUTE_SEO } from '../../seo/seoConfig'
import './admin.css'

export default function AdminLayout() {
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <div className="admin-layout">
      <Seo {...ROUTE_SEO.admin} />
      <div className={`sidebar-overlay ${mobileOpen ? 'active' : ''}`} onClick={() => setMobileOpen(false)} />
      <AdminSidebar
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onCollapse={() => setCollapsed(true)}
        onClose={() => setMobileOpen(false)}
      />
      <main className="admin-main">
        <header className="admin-header">
          {collapsed && (
            <button type="button" className="menu-toggle desktop-only" aria-label="Expand sidebar" aria-controls="admin-sidebar" onClick={() => setCollapsed(false)}>
              <PanelLeft size={16} />
            </button>
          )}
          <button type="button" className="menu-toggle mobile-only" aria-label="Open navigation" aria-controls="admin-sidebar" aria-expanded={mobileOpen} onClick={() => setMobileOpen(true)}>
            <Menu size={18} />
          </button>
          <span>Administration</span>
        </header>
        <div className="admin-content">
          <Suspense fallback={<div className="admin-fill-loader"><AdminLoader label="Loading page…" /></div>}>
            <Outlet />
          </Suspense>
        </div>
      </main>
    </div>
  )
}
