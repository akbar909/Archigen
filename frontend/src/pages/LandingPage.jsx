import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { Monitor, Smartphone } from 'lucide-react'
import HeroSection from '../components/landing/HeroSection'
import LandingFooter from '../components/landing/LandingFooter'
import LandingNavbar from '../components/landing/LandingNavbar'
import WorkflowTimeline from '../components/landing/WorkflowTimeline'
import Seo from '../components/Seo'
import { ROUTE_SEO } from '../seo/seoConfig'
import './landing.css'

export default function LandingPage() {
  useEffect(() => {
    const { body } = document
    body.classList.add('landing-active')
    return () => body.classList.remove('landing-active')
  }, [])

  return (
    <div className="landing" id="top">
      <Seo {...ROUTE_SEO.home} />
      <LandingNavbar />

      <main>
        <HeroSection />
        <WorkflowTimeline />

        <section className="landing-container landing-walkthrough" id="walkthrough-guide" aria-labelledby="walkthrough-guide-title">
          <h2 id="walkthrough-guide-title">Explore a home in Walkthrough</h2>
          <p>Open a 3D model and choose <strong>Walkthrough</strong> from the view menu.</p>
          <div className="landing-walkthrough-controls">
            <div>
              <h3><Monitor size={20} aria-hidden="true" /> Desktop</h3>
              <ul>
                <li>Press <kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd> to walk.</li>
                <li>Click and drag to look around. Press <kbd>Ctrl</kbd> to turn on Mouse Look and <kbd>Esc</kbd> to release the pointer.</li>
                <li>Scroll the mouse wheel to zoom.</li>
              </ul>
            </div>
            <div>
              <h3><Smartphone size={20} aria-hidden="true" /> Phone or tablet</h3>
              <ul>
                <li>Drag the on-screen joystick to walk.</li>
                <li>Drag on the model with one finger to look around.</li>
                <li>Pinch with two fingers to zoom.</li>
              </ul>
            </div>
          </div>
        </section>

        <div className="landing-container">
          <section className="landing-cta" aria-labelledby="landing-cta-title">
            <div>
              <h2 id="landing-cta-title">Start with your plot.</h2>
              <p>Bring your dimensions and room requirements into the design studio.</p>
            </div>
            <Link className="landing-button landing-button-primary" to="/app">Open design studio</Link>
          </section>
        </div>
      </main>

      <LandingFooter />
    </div>
  )
}
