import React from 'react'
import { renderToString } from 'react-dom/server'
import { StaticRouter } from 'react-router-dom'
import App from './App.jsx'
import { SeoProvider } from './components/Seo'
import ModelGalleryPage from './pages/ModelGalleryPage'

export function render(url) {
  const collector = { head: null }

  const html = renderToString(
    <React.StrictMode>
      <SeoProvider collector={collector}>
        <StaticRouter location={url}>
          <App modelsElement={<ModelGalleryPage />} />
        </StaticRouter>
      </SeoProvider>
    </React.StrictMode>
  )

  return { html, head: collector.head }
}
