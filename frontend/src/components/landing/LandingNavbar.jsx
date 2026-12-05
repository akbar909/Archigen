import { Link } from 'react-router-dom'
import { Box } from 'lucide-react'
import { useAuthStore } from '../../store'

export default function LandingNavbar() {
  const isAuthed = useAuthStore((state) => state.isAuthed)

  return (
    <header className="landing-header">
      <nav className="landing-container landing-nav" aria-label="Main navigation">
        <a className="landing-brand" href="#top">
          <span className="landing-brand-icon"><Box size={19} aria-hidden="true" /></span>
          <span>Archi<span>Gen</span></span>
        </a>

        {isAuthed
          ? <Link className="landing-button landing-button-secondary" to="/app">My workspace</Link>
          : <Link className="landing-button landing-button-secondary" to="/auth">Sign in</Link>}
      </nav>
    </header>
  )
}
