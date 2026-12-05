import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import HeroSection from '../components/landing/HeroSection'
import LandingFooter from '../components/landing/LandingFooter'
import LandingNavbar from '../components/landing/LandingNavbar'
import WorkflowTimeline from '../components/landing/WorkflowTimeline'
import './landing.css'

export default function LandingPage() {
  useEffect(() => {
    const { body } = document
    body.classList.add('landing-active')
    return () => body.classList.remove('landing-active')
  }, [])

  return (
    <div className="landing" id="top">
      <LandingNavbar />

      <main>
        <HeroSection />
        <WorkflowTimeline />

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
