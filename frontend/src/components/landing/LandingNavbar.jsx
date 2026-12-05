import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Box } from 'lucide-react'
import { useAuthStore } from '../../store'

export default function LandingNavbar() {
  const isAuthed = useAuthStore((state) => state.isAuthed)
  const continueAsGuest = useAuthStore((state) => state.continueAsGuest)
  const navigate = useNavigate()
  const [starting, setStarting] = useState(false)

  const enter = async () => {
    setStarting(true)
    try {
      if (await continueAsGuest()) navigate('/app')
    } finally {
      setStarting(false)
    }
  }

  return (
    <header className="landing-header">
      <nav className="landing-container landing-nav" aria-label="Main navigation">
        <a className="landing-brand" href="#top">
          <span className="landing-brand-icon"><Box size={19} aria-hidden="true" /></span>
          <span>Archi<span>Gen</span></span>
        </a>

        {isAuthed
          ? <Link className="landing-button landing-button-secondary" to="/app">My workspace</Link>
          : <div className="flex flex-wrap items-center justify-end gap-2">
              <Link className="landing-button landing-button-secondary" to="/auth">Sign in</Link>
              <button className="landing-button landing-button-primary" type="button" onClick={enter} disabled={starting}>
                {starting ? 'Opening workspace…' : 'Continue as Guest'}
              </button>
            </div>}
      </nav>
    </header>
  )
}
