/* eslint-disable react/prop-types */
import { NavLink, useNavigate } from 'react-router-dom'
import { Activity, Folder, LayoutDashboard, LogOut, PanelLeft, Users, X } from 'lucide-react'
import { useAuthStore } from '../../store'

const navItems = [
  { path: '/admin', label: 'Dashboard', Icon: LayoutDashboard },
  { path: '/admin/users', label: 'Users', Icon: Users },
  { path: '/admin/projects', label: 'Projects', Icon: Folder },
  { path: '/admin/health', label: 'System Health', Icon: Activity },
]

export default function AdminSidebar({ collapsed, mobileOpen, onCollapse, onClose }) {
  const navigate = useNavigate()
  const clearSession = useAuthStore((state) => state.clearSession)

  function handleLogout() {
    clearSession()
    navigate('/auth', { replace: true })
  }

  return (
    <aside
      id="admin-sidebar"
      className={`sidebar admin-sidebar ${mobileOpen ? 'open' : ''} ${collapsed ? 'collapsed' : ''}`}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && mobileOpen) onClose()
      }}
    >
      <div className="sidebar-header">
        <div className="sidebar-logo">ArchiGen <span>Admin</span></div>
        <button type="button" className="menu-toggle desktop-only" aria-label="Collapse sidebar" aria-controls="admin-sidebar" onClick={onCollapse}>
          <PanelLeft size={16} />
        </button>
        <button type="button" className="menu-toggle mobile-only" aria-label="Close navigation" onClick={onClose}>
          <X size={18} />
        </button>
      </div>
      <nav className="sidebar-history" aria-label="Admin navigation">
        {navItems.map(({ path, label, Icon }) => (
          <NavLink key={path} to={path} end={path === '/admin'} className="admin-nav-link" onClick={onClose}>
            <Icon size={16} />
            {label}
          </NavLink>
        ))}
      </nav>
      <button type="button" className="sidebar-new-btn" onClick={handleLogout}>
        <LogOut size={16} /> Logout
      </button>
    </aside>
  )
}
