export const SITE_URL = 'https://archigen-fyp.vercel.app'
export const SITE_NAME = 'ArchiGen'
export const DEFAULT_OG_IMAGE = `${SITE_URL}/og-image.jpg`
export const DEFAULT_OG_ALT = 'Modern two-storey residence rendered in ArchiGen with timber facade accents and terrace.'

export const HOME_JSON_LD = [
  {
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    name: SITE_NAME,
    alternateName: 'ArchGen',
    url: `${SITE_URL}/`,
  },
  {
    '@context': 'https://schema.org',
    '@type': 'SoftwareApplication',
    name: SITE_NAME,
    alternateName: 'ArchGen',
    applicationCategory: 'DesignApplication',
    operatingSystem: 'Web',
    url: `${SITE_URL}/`,
    image: DEFAULT_OG_IMAGE,
    description:
      'Design residential floor plans from a text brief or Design Wizard, refine layouts in 2D, and explore furnished 3D home models in your browser.',
    featureList: [
      'AI-assisted residential floor plan generation',
      'Step-by-step home Design Wizard',
      'Interactive 2D floor plan layout editor',
      'Browser-based 3D home viewer with Orbit and Walkthrough controls',
      'Browser-ready GLB furniture and architectural asset library',
    ],
    offers: {
      '@type': 'Offer',
      price: '0',
      priceCurrency: 'USD',
    },
  },
]

export const MODELS_JSON_LD = {
  '@context': 'https://schema.org',
  '@type': 'CollectionPage',
  name: '3D Furniture & Architectural Asset Gallery | ArchiGen',
  url: `${SITE_URL}/models`,
  description:
    'Inspect browser-ready 3D furniture, kitchen, bathroom, bedroom, and architectural GLB assets used in ArchiGen home models.',
  isPartOf: {
    '@type': 'WebSite',
    name: SITE_NAME,
    url: `${SITE_URL}/`,
  },
}

export const ROUTE_SEO = {
  home: {
    title: 'ArchiGen | AI-Assisted 2D Floor Plans & 3D Home Design',
    description:
      'Design a residential floor plan, refine the 2D layout, and explore a furnished 3D home model with walkthrough controls in ArchiGen.',
    canonicalPath: '/',
    robots: 'index, follow',
    ogType: 'website',
    jsonLd: HOME_JSON_LD,
  },
  models: {
    title: '3D Asset Gallery — Browser-Ready GLB Models | ArchiGen',
    description:
      'Explore browser-ready 3D furniture, kitchen, bathroom, dining, and architectural GLB models used in ArchiGen residential scenes.',
    canonicalPath: '/models',
    robots: 'index, follow',
    ogType: 'website',
    jsonLd: MODELS_JSON_LD,
  },
  auth: {
    title: 'Sign In or Create Account | ArchiGen',
    description:
      'Sign in or create an ArchiGen account to manage residential floor plans, saved versions, and 3D home models.',
    canonicalPath: '/auth',
    robots: 'noindex, follow',
    ogType: 'website',
  },
  workspace: {
    title: 'Design Studio Workspace | ArchiGen',
    description: 'Private ArchiGen residential design workspace and 3D editor.',
    robots: 'noindex, nofollow',
    noindex: true,
  },
  admin: {
    title: 'Administration | ArchiGen',
    description: 'Private ArchiGen administration console.',
    robots: 'noindex, nofollow',
    noindex: true,
  },
}
