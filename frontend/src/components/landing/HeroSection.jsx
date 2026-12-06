import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Armchair, House, PanelsTopLeft } from 'lucide-react'
import exterior from '../../assets/landing/exterior.webp'
import groundFloor from '../../assets/landing/ground-floor.webp'
import interior from '../../assets/landing/interior.webp'

const PROJECT_VIEWS = [
  {
    id: 'exterior',
    label: 'Exterior',
    icon: House,
    src: exterior,
    alt: 'Two-storey home with timber facade accents, a furnished front terrace and planted urns.',
  },
  {
    id: 'interior',
    label: 'Interior',
    icon: Armchair,
    src: interior,
    alt: 'Furnished living room with a sofa, armchair, rug, lighting, wall art and greenery.',
  },
  {
    id: 'plan',
    label: '2D plan',
    icon: PanelsTopLeft,
    src: groundFloor,
    alt: 'Dimensioned ground-floor plan showing the living room, dining room, kitchen, bedroom and staircase.',
  },
]

export default function HeroSection() {
  const [view, setView] = useState(PROJECT_VIEWS[0])

  const animatePreview = (event) => {
    if (window.matchMedia('(prefers-reduced-motion: no-preference)').matches) {
      event.currentTarget.animate([{ opacity: 0.45 }, { opacity: 1 }], { duration: 280, easing: 'ease-out' })
    }
  }

  return (
    <section className="landing-hero" aria-labelledby="landing-title">
      <div className="landing-container landing-hero-layout">
        <div className="landing-hero-copy">
          <p className="landing-kicker">AI-assisted home design</p>
          <h1 id="landing-title">
            From floor plan<br className="landing-hero-break" /> to <span>3D home.</span>
          </h1>
          <p className="landing-hero-description">
            Describe your home or start with the Design Wizard. Edit the generated floor plan,
            then build a furnished 3D model you can walk through.
          </p>
          <div className="landing-hero-cta">
            <Link className="landing-button landing-button-primary" to="/app">Open design studio</Link>
            <a className="landing-button landing-button-secondary" href="#walkthrough-guide">Walkthrough controls</a>
          </div>
        </div>

        <figure className="landing-project" id="project-preview" aria-labelledby="landing-project-title">
          <div className="landing-project-heading">
            <div>
              <p className="landing-project-label">ArchiGen example project</p>
              <h2 id="landing-project-title">Modern two-storey home</h2>
            </div>
            <span className="landing-project-size">40 × 60 ft plot</span>
          </div>

          <img
            className="landing-project-image"
            src={view.src}
            alt={view.alt}
            width={1360}
            height={944}
            onLoad={animatePreview}
          />

          <div className="landing-project-views" role="group" aria-label="Example project views">
            {PROJECT_VIEWS.map((option) => {
              const { id, label, icon: Icon } = option
              return (
                <button key={id} type="button" aria-pressed={view.id === id} onClick={() => setView(option)}>
                  <Icon size={17} aria-hidden="true" />
                  <span>{label}</span>
                </button>
              )
            })}
          </div>

          <figcaption className="landing-project-credit">
            3D views styled in Blender with ArchiGen catalog assets.
          </figcaption>
        </figure>
      </div>
    </section>
  )
}
