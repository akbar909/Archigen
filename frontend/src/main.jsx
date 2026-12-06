import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './index.css'

const rootEl = document.getElementById('root')
const prerenderedRoute = rootEl?.dataset?.prerenderRoute
const currentPath = window.location.pathname
const canHydrate =
  Boolean(prerenderedRoute) &&
  prerenderedRoute === currentPath &&
  (prerenderedRoute === '/' || prerenderedRoute === '/auth')

const appTree = (
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
)

if (canHydrate) {
  ReactDOM.hydrateRoot(rootEl, appTree)
} else {
  if (rootEl && prerenderedRoute) {
    rootEl.removeAttribute('data-prerender-route')
    rootEl.innerHTML = ''
  }
  ReactDOM.createRoot(rootEl).render(appTree)
}
