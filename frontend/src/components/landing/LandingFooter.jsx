import { Link } from 'react-router-dom'

export default function LandingFooter() {
  return (
    <footer className="landing-footer">
      <div className="landing-container landing-footer-content">
        <span>ArchiGen</span>
        <p>AI-assisted residential design</p>
        <nav className="landing-footer-links" aria-label="Footer navigation">
          <a href="#workflow">How it works</a>
          <a href="#walkthrough-guide">Walkthrough</a>
          <Link to="/models">3D asset gallery</Link>
          <Link to="/auth">Sign in</Link>
          <a href="#top">Back to top</a>
        </nav>
      </div>
    </footer>
  )
}
