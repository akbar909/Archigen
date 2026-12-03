import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Building,
  Check,
  ChevronUp,
  Cpu,
  Monitor,
  Factory,
  Landmark,
  Leaf,
  Loader2,
  Minimize,
  Send,
  Sparkles,
  Waves,
  WandSparkles,
} from 'lucide-react'
import { improveDesignPrompt } from '../services/versionService'

const STYLE_CATEGORIES = [
  { id: 'modern', label: 'Modern', icon: Building },
  { id: 'minimal', label: 'Minimal', icon: Minimize },
  { id: 'classic', label: 'Classic', icon: Landmark },
  { id: 'industrial', label: 'Industrial', icon: Factory },
  { id: 'biophilic', label: 'Biophilic', icon: Leaf },
  { id: 'coastal', label: 'Coastal', icon: Waves },
]

const QUICK_PROMPTS = [
  'Cozy 2-bedroom loft with open living area',
  '5-bedroom coastal villa with breezeways',
  'Modern penthouse with rooftop terrace',
  'Compact smart home with modular rooms',
  'Mediterranean villa with inner courtyard',
]

const GENERATION_MODELS = [
  { id: 'gemini', label: 'Gemini', icon: Sparkles },
  { id: 'deepseek', label: 'DeepSeek', icon: Cpu },
  { id: 'ollama', label: 'Ollama Local', icon: Monitor },
]

export default function ChatInput({ onSend, onOpenWizard, loading, disabled, showQuickPrompts = true }) {
  const [prompt, setPrompt] = useState('')
  const [style, setStyle] = useState('modern')
  const [provider, setProvider] = useState('gemini')
  const [improving, setImproving] = useState(false)
  const [improveError, setImproveError] = useState('')
  const [dropup, setDropup] = useState(null)
  const textareaRef = useRef(null)
  const dropupRef = useRef(null)
  const selectedStyle = STYLE_CATEGORIES.find(category => category.id === style)
  const StyleIcon = selectedStyle.icon
  const modelLabel = GENERATION_MODELS.find(model => model.id === provider).label

  useEffect(() => {
    if (!dropup) return
    dropupRef.current?.querySelector('button:not(:disabled)')?.focus()
    const closeOutside = event => {
      if (!dropupRef.current?.contains(event.target) && !dropup.trigger.contains(event.target)) setDropup(null)
    }
    const closeOnEscape = event => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setDropup(null)
      dropup.trigger.focus()
    }
    const close = () => setDropup(null)
    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('keydown', closeOnEscape)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('keydown', closeOnEscape)
      window.removeEventListener('resize', close)
    }
  }, [dropup])

  const toggleDropup = (event, kind) => {
    const trigger = event.currentTarget
    const rect = trigger.getBoundingClientRect()
    const left = kind === 'model' ? rect.right - 224 : rect.left
    setDropup(current => current?.kind === kind ? null : {
      kind, trigger,
      left: Math.max(8, Math.min(left, window.innerWidth - 232)),
      bottom: window.innerHeight - rect.top + 8,
      maxHeight: Math.max(70, rect.top - 16),
    })
  }

  const selectStyle = id => {
    setStyle(id)
    setDropup(null)
    dropup.trigger.focus()
  }

  // Auto-resize textarea
  useEffect(() => {
    const ta = textareaRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight, 120) + 'px'
  }, [prompt])

  const handleSubmit = async () => {
    const draft = prompt
    if (!draft.trim() || loading || disabled || improving) return
    const result = await onSend({ prompt: draft.trim(), style, provider, timeout: 120 })
    if (result?.versionId) setPrompt(current => current === draft ? '' : current)
  }

  const handleImprove = async () => {
    const draft = prompt
    if (!draft.trim() || improving || loading || disabled) return
    setImproving(true)
    setImproveError('')
    try {
      const revised = await improveDesignPrompt(draft.trim())
      if (!revised?.trim()) throw new Error('Empty revised prompt')
      setPrompt(current => current === draft ? revised : current)
    } catch (error) {
      setImproveError(error.response?.data?.error || 'Could not improve the prompt. Try again.')
    } finally {
      setImproving(false)
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit()
    }
  }

  return (
    <div className="input-wrapper">
      {/* Quick prompt suggestions */}
      {showQuickPrompts && (
        <div className="quick-prompts">
          {QUICK_PROMPTS.map((qp) => (
            <button
              key={qp}
              type="button"
              className="quick-prompt-btn"
              onClick={() => setPrompt(qp)}
            >
              {qp}
            </button>
          ))}
        </div>
      )}

      {/* Main input container */}
      <div className="input-container">
        <textarea
          ref={textareaRef}
          id="design-prompt-input"
          aria-label="Describe your design or changes"
          className="input-textarea"
          rows={1}
          placeholder='Describe your dream space... e.g. "A modern 3-bedroom house with open kitchen and garden view"'
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled || loading}
        />

        <div className="input-bottom-row">
          <button type="button" className="style-pill active"
            aria-label={`Design style, ${selectedStyle.label}`} aria-expanded={dropup?.kind === 'style'}
            onClick={event => toggleDropup(event, 'style')}>
            <StyleIcon size={14} />
            {selectedStyle.label}
            <ChevronUp size={12} />
          </button>

          {/* Action buttons */}
          <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginLeft: 'auto' }}>
            {onOpenWizard && (
              <button
                type="button"
                onClick={onOpenWizard}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 hover:bg-emerald-500/25 hover:border-emerald-500/50 transition-all cursor-pointer"
                title="Open interactive multi-step design wizard"
              >
                <Sparkles size={13} />
                <span className="hidden sm:inline">Design</span> Wizard
              </button>
            )}

            <button
              type="button"
              onClick={handleImprove}
              disabled={!prompt.trim() || improving || loading || disabled}
              aria-label={improving ? 'Improving prompt' : 'Improve prompt'}
              title="Improve prompt"
              className="style-pill"
            >
              {improving ? <Loader2 size={14} className="animate-spin" /> : <WandSparkles size={14} />}
              <span className="hidden sm:inline">Improve prompt</span>
            </button>

            <button type="button" className="style-pill"
              aria-label={`Model, ${modelLabel}`} aria-expanded={dropup?.kind === 'model'}
              onClick={event => toggleDropup(event, 'model')}>
              <Cpu size={14} />
              {modelLabel}
              <ChevronUp size={12} />
            </button>

            {/* Send button */}
            <button
              id="send-design-btn"
              className="send-btn"
              onClick={handleSubmit}
              disabled={!prompt.trim() || loading || disabled || improving}
              title={loading ? 'Generating…' : 'Generate (Enter)'}
              type="button"
            >
            {loading ? (
              <Loader2 size={16} style={{ animation: 'spin 1s linear infinite' }} />
            ) : (
              <Send size={15} />
            )}
          </button>
        </div>
      </div>
      {improveError && <p role="alert" className="mt-2 text-xs text-red-400">{improveError}</p>}
      {dropup && createPortal(
        <div ref={dropupRef} className="composer-dropup" role="group"
          aria-label={dropup.kind === 'style' ? 'Design styles' : 'Generation models'}
          style={{ left: dropup.left, bottom: dropup.bottom, maxHeight: dropup.maxHeight }}
          onBlur={event => {
            if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)
              && event.relatedTarget !== dropup.trigger) setDropup(null)
          }}>
          {dropup.kind === 'style' ? STYLE_CATEGORIES.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" aria-pressed={style === id} onClick={() => selectStyle(id)}>
              <Icon size={16} /> <span>{label}</span> {style === id && <Check size={15} />}
            </button>
          )) : <>
            {GENERATION_MODELS.map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" aria-pressed={provider === id} onClick={() => {
                setProvider(id)
                setDropup(null)
                dropup.trigger.focus()
              }}>
                <Icon size={16} /> <span>{label}</span> {provider === id && <Check size={15} />}
              </button>
            ))}
          </>}
        </div>,
        document.body,
      )}
    </div>
    </div>
  )
}
