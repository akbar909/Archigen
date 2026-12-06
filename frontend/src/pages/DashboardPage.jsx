import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import Sidebar from '../components/Sidebar'
import TopBar from '../components/TopBar'
import Viewer3D from '../components/Viewer3D'
import ChatInput from '../components/ChatInput'
import StatsRow from '../components/StatsRow'
import JsonViewer from '../components/JsonViewer'
import HomeWizard from '../components/home-wizard/HomeWizard'
import SaveVersionModal from '../components/SaveVersionModal'
import { DEFAULT_WIZARD_STATE } from '../components/home-wizard/wizard-constants'
import { useAuthStore, useProjectStore } from '../store'
import { MessageCircle, Sparkles, X } from 'lucide-react'
import { toast } from 'react-hot-toast'
import { openGuestSample, previewGuestSample } from '../services/authService'
import { getApiErrorMessage } from '../services'

export default function DashboardPage() {
  const { projectId, versionId } = useParams()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { isAuthed, user } = useAuthStore()
  const isGuest = user?.role === 'guest'
  const {
    projects,
    activeProjectId,
    activeVersionId,
    design,
    loading,
    isVersionLoading,
    activeTab,
    loadProjectsList,
    selectProject,
    selectVersion,
    generate,
    isDirty,
    isSavingVersion,
    saveLayoutChanges,
  } = useProjectStore()

  // Track mode when no design is loaded (wizard vs prompt box)
  const [wizardActive, setWizardActive] = useState(false)
  // Track modal wizard when viewing an existing 3D design
  const [showWizardModal, setShowWizardModal] = useState(false)
  const [showSaveModal, setShowSaveModal] = useState(false)
  const [chatOpen, setChatOpen] = useState(false)
  const [sample, setSample] = useState(null)
  const [loadingSample, setLoadingSample] = useState(false)
  const sampleSlug = isGuest && !projectId ? searchParams.get('sample') : null

  useEffect(() => {
    setSample(null)
    if (!['single-storey', 'double-storey'].includes(sampleSlug)) {
      setLoadingSample(false)
      return undefined
    }
    let current = true
    setLoadingSample(true)
    previewGuestSample(sampleSlug).then(result => {
      if (current) setSample({ ...result, slug: sampleSlug })
    }).catch(error => {
      if (current) toast.error(getApiErrorMessage(error, 'Could not open the sample'))
    }).finally(() => {
      if (current) setLoadingSample(false)
    })
    return () => { current = false }
  }, [sampleSlug, user?.id])

  const exploreSample = (slug) => {
    if (isDirty && !window.confirm('Discard unsaved changes and open the sample?')) return
    useProjectStore.getState().setSidebarOpen(false)
    navigate(`/app?sample=${slug}`)
  }

  const editSample = async () => {
    setLoadingSample(true)
    try {
      const result = await openGuestSample(sample.slug)
      setSample(null)
      navigate(`/app/projects/${result.project_id}/versions/${result.version_id}`)
      loadProjectsList({ showLoader: false })
    } catch (error) {
      toast.error(getApiErrorMessage(error, 'Could not create a copy of the sample'))
    } finally {
      setLoadingSample(false)
    }
  }
  useEffect(() => {
    const viewport = window.visualViewport
    const update = () => {
      document.documentElement.style.setProperty('--app-height', `${viewport?.height || window.innerHeight}px`)
      document.documentElement.style.setProperty('--viewport-top', `${viewport?.offsetTop || 0}px`)
      if (!window.matchMedia('(max-width: 768px), (max-height: 500px) and (pointer: coarse)').matches) setChatOpen(false)
    }
    update()
    viewport?.addEventListener('resize', update)
    viewport?.addEventListener('scroll', update)
    window.addEventListener('resize', update)
    return () => {
      viewport?.removeEventListener('resize', update)
      viewport?.removeEventListener('scroll', update)
      window.removeEventListener('resize', update)
      document.documentElement.style.removeProperty('--app-height')
      document.documentElement.style.removeProperty('--viewport-top')
    }
  }, [])
  useEffect(() => {
    if (!chatOpen) return undefined
    const close = (event) => { if (event.key === 'Escape') setChatOpen(false) }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [chatOpen])
  // Keep wizard entries for this page session. They reset only when the page
  // itself is refreshed, not when generation fails or the wizard is closed.
  const [wizardDraft, setWizardDraft] = useState(() =>
    structuredClone(DEFAULT_WIZARD_STATE)
  )

  useEffect(() => {
    if (isAuthed) {
      loadProjectsList()
    }
  }, [isAuthed, loadProjectsList])

  // Sync route parameters with project store
  useEffect(() => {
    if (!isAuthed) return

    const { projectAction, activeProjectId, activeVersionId } = useProjectStore.getState()
    if (projectAction?.type === 'deleting') return

    if (projectId && versionId) {
      if (activeProjectId !== projectId || activeVersionId !== versionId) {
        selectVersion(projectId, versionId).then((res) => {
          if (!res) {
            navigate(projectId ? `/app/projects/${projectId}` : '/app', { replace: true })
          }
        })
      }
    } else if (projectId) {
      if (activeProjectId !== projectId) {
        selectProject(projectId).then((res) => {
          if (res?.version?.id) {
            navigate(`/app/projects/${projectId}/versions/${res.version.id}`, { replace: true })
          } else if (!res?.project) {
            navigate('/app', { replace: true })
          }
        })
      }
    } else if (!projectId && !versionId && activeProjectId) {
      // User navigated to /app root
      useProjectStore.setState({
        activeProjectId: null,
        activeVersionId: null,
        design: null,
        persistedDesign: null,
        isDirty: false,
      })
    }
  }, [projectId, versionId, isAuthed, selectProject, selectVersion, navigate])

  const activeProject = useMemo(() => {
    return projects.find((p) => p.id === activeProjectId)
  }, [projects, activeProjectId])
  const activeVersion = activeProject?.versions?.find((version) => version.id === activeVersionId)
  const activeVersionNum = Number(activeVersion?.version_num) || 1

  useEffect(() => {
    if (!isDirty) return undefined
    const warnBeforeUnload = (event) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', warnBeforeUnload)
    return () => window.removeEventListener('beforeunload', warnBeforeUnload)
  }, [isDirty])

  const hasGeneratedAnyDesign = useMemo(() => {
    if (design) return true
    return projects.some((project) => Array.isArray(project.versions) && project.versions.length > 0)
  }, [design, projects])

  const handleGenerate = async (params) => {
    const result = await generate({ ...params, isGuest })
    if (result?.projectId && result?.versionId) {
      setChatOpen(false)
      setShowWizardModal(false)
      navigate(`/app/projects/${result.projectId}/versions/${result.versionId}`)
    } else if (result?.projectId) {
      navigate(`/app/projects/${result.projectId}`, { replace: true })
    }
    return result
  }

  const handleOpenWizard = () => {
    setChatOpen(false)
    if (!design) {
      setWizardActive(true)
    } else {
      setShowWizardModal(true)
    }
  }

  const handleSave = async ({ mode, note }) => {
    const result = await saveLayoutChanges({ mode, note })
    if (!result) return
    setShowSaveModal(false)
    if (mode === 'new_version' && result.versionId) {
      navigate(`/app/projects/${activeProjectId}/versions/${result.versionId}`)
    }
  }

  const samplePreview = sample?.slug === sampleSlug ? sample : null

  return (
    <div className={`app-shell ${design || samplePreview ? 'has-design' : ''} ${chatOpen ? 'chat-open' : ''}`}>
      {/* Sidebar */}
      <Sidebar onOpenSample={isGuest ? exploreSample : undefined} activeSample={sampleSlug} loadingSample={loadingSample}
        onNewVersion={async (targetProjectId) => {
        if(targetProjectId===activeProjectId && design){setShowSaveModal(true);return}
        if(isDirty){toast('Save current changes before switching projects.');return}
        const result=await selectProject(targetProjectId)
        if(result?.version?.id){navigate(`/app/projects/${targetProjectId}/versions/${result.version.id}`);setShowSaveModal(true)}
      }} />

      {/* Main area */}
      <div className="main-area">
        {/* TopBar */}
        <TopBar
          onOpenWizard={!design && !samplePreview && !wizardActive ? handleOpenWizard : undefined}
          onSwitchToPrompt={!design && !samplePreview && wizardActive ? () => setWizardActive(false) : undefined}
          onOpenSave={() => setShowSaveModal(true)}
        />
        {isGuest && (
          <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-2 text-sm" style={{ borderColor: 'var(--border)' }}>
            <strong>Guest Mode</strong>
            {user.expires_at && <span className="text-slate-400">Expires {new Date(user.expires_at).toLocaleString()}</span>}
            <Link className="text-accent" to="/auth?mode=signup">Sign up</Link>
            <Link className="text-accent" to="/auth">Log in</Link>
          </div>
        )}

        {/* Content Area */}
        <div className="content-area" style={{ position: 'relative' }}>
          {samplePreview && (
            <div className="viewer-stage-container flex min-h-0 flex-1 flex-col">
              <div className="flex shrink-0 flex-wrap items-center gap-2 px-3 py-2">
                <strong>{samplePreview.name}</strong>
                <span className="text-sm text-slate-400">Read-only sample</span>
                <button type="button" className="btn btn-primary btn-sm" disabled={loadingSample} onClick={editSample}>Edit a copy</button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={loadingSample} onClick={() => navigate('/app')}>Close sample</button>
              </div>
              <div className="viewer-stage relative min-h-0 flex-1">
                <Viewer3D key={samplePreview.slug} design={samplePreview.design} readOnly />
              </div>
            </div>
          )}
          {/* Loading State when switching versions or generating */}
          {(isVersionLoading || (loading && (!wizardActive || design))) && (
            <div className="empty-state">
              <div style={{ fontSize: '2.5rem', animation: 'pulse-dot 1.5s ease-in-out infinite' }}>⚡</div>
              <div className="empty-state-title">
                {isVersionLoading ? 'Loading design layout…' : 'Generating your architectural layout…'}
              </div>
              <div className="empty-state-sub">
                {isVersionLoading
                  ? 'Retrieving 3D geometry and room specifications.'
                  : 'Calculating room geometry, openings, and furniture placement.'}
              </div>
              {/* Loading skeleton */}
              <div style={{ width: '100%', maxWidth: 600, marginTop: 24, display: 'flex', flexDirection: 'column', gap: 10 }}>
                {[100, 80, 65].map((w) => (
                  <div
                    key={w}
                    style={{
                      height: 14,
                      borderRadius: 7,
                      width: `${w}%`,
                      background: 'var(--bg-secondary)',
                      animation: 'pulse-dot 1.5s ease-in-out infinite',
                    }}
                  />
                ))}
              </div>
            </div>
          )}

          {/* No Design loaded & not loading anything */}
          {!samplePreview && !design && (wizardActive || !loading) && !isVersionLoading && !activeVersionId && (
            <>
              {wizardActive ? (
                <div className="flex flex-col flex-1 h-full min-h-0 w-full overflow-hidden">
                  <div className="flex-1 min-h-0 overflow-hidden">
                    <HomeWizard
                      onGenerate={handleGenerate}
                      loading={loading}
                      initialState={wizardDraft}
                      onStateChange={setWizardDraft}
                      onSwitchToPrompt={() => setWizardActive(false)}
                    />
                  </div>
                </div>
              ) : (
                <div className="empty-state">
                  <div className="empty-state-icon">🏗️</div>
                  <div className="empty-state-title">
                    {activeProject ? `Project: ${activeProject.name}` : 'Design your dream space'}
                  </div>
                  <div className="empty-state-sub">
                    {activeProject
                      ? 'Ready to generate Version 1. Describe your space below or launch our guided wizard.'
                      : 'Describe your plot and the rooms you want to generate a floor plan.'}
                  </div>

                  <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
                    <button
                      type="button"
                      onClick={handleOpenWizard}
                      className="flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-accent text-accent-ink hover:bg-accent-hover transition-colors cursor-pointer"
                    >
                      <Sparkles size={16} />
                      <span>Start Guided Design Wizard</span>
                    </button>
                  </div>

                  {/* Stats summary */}
                  {!activeProject && projects.length > 0 && (
                    <div style={{ display: 'flex', gap: 12, marginTop: 24, flexWrap: 'wrap', justifyContent: 'center' }}>
                      <div className="stat-card" style={{ minWidth: 'unset', padding: '10px 16px', textAlign: 'center' }}>
                        <div className="stat-value stat-accent">{projects.length}</div>
                        <div className="stat-label">Projects Managed</div>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {/* Loaded Design (3D Viewer / JSON) */}
          {design && !loading && !isVersionLoading && (
            <div className="viewer-stage-container fade-up" style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0, height: '100%', overflow: 'hidden' }}>
              {activeTab === 'json' && (
                <div style={{ marginBottom: 6, flexShrink: 0 }}>
                  <StatsRow design={design} />
                </div>
              )}

              {/* Tab content */}
              {activeTab === 'viewer' && (
                <div className="viewer-stage" style={{ flex: 1, minHeight: 0, height: '100%', width: '100%', position: 'relative', overflow: 'hidden' }}>
                  <Viewer3D design={design} interactionBlocked={chatOpen || showWizardModal || showSaveModal} onRequestSave={() => setShowSaveModal(true)} />
                </div>
              )}

              {activeTab === 'json' && <JsonViewer design={design} />}
            </div>
          )}
        </div>

        {/* Fixed Bottom Input: Only shown when a design is loaded OR when in quick prompt mode */}
        {!samplePreview && !design && !wizardActive && (
          <>
          <button type="button" className="mobile-chat-launcher mobile-only" aria-label="Open AI chat"
            aria-expanded={chatOpen} aria-controls="design-chat" onClick={() => setChatOpen(true)}>
            <MessageCircle size={20} /><span>Describe your design</span>
          </button>
          <section id="design-chat" className={`design-chat ${chatOpen ? 'open' : ''}`} aria-label="AI design chat">
          <div className="mobile-chat-header mobile-only">
            <div><strong>ArchiGen AI</strong><p>Describe your next design or refinement</p></div>
            <button type="button" aria-label="Minimize chat" onClick={() => setChatOpen(false)}><X size={20} /></button>
          </div>
          <div className="mobile-chat-context mobile-only" role="status">
            {loading ? 'Generating your design… You can minimize this panel.' : 'Describe a change, choose a style, or open the Design Wizard.'}
          </div>
          <ChatInput
            onSend={handleGenerate}
            onOpenWizard={handleOpenWizard}
            loading={loading}
            disabled={false}
            showQuickPrompts={!hasGeneratedAnyDesign}
          />
          </section>
          </>
        )}
      </div>

      {/* Modal Wizard for generating a new design while viewing an existing 3D model */}
      {showWizardModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-md p-2 sm:p-6 animate-fadeIn">
          <div className="relative w-full max-w-5xl h-full max-h-[92vh] bg-surface border border-white/10 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
            <HomeWizard
              onGenerate={handleGenerate}
              loading={loading}
              initialState={wizardDraft}
              onStateChange={setWizardDraft}
              onClose={() => setShowWizardModal(false)}
            />
          </div>
        </div>
      )}

      <SaveVersionModal
        open={showSaveModal}
        currentVersion={activeVersionNum}
        isSaving={isSavingVersion}
        onClose={() => {
          if (!isSavingVersion) setShowSaveModal(false)
        }}
        onSave={handleSave}
      />
    </div>
  )
}
