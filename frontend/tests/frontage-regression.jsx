import React, { useState } from 'react'
import { createRoot } from 'react-dom/client'
import ExtraFeaturesStep from '../src/components/home-wizard/ExtraFeaturesStep'
import { buildPromptFromWizard } from '../src/components/home-wizard/wizard-utils'
import { DEFAULT_WIZARD_STATE } from '../src/components/home-wizard/wizard-constants'
import FloorPlanEditorContainer from '../src/components/floorplan/FloorPlanEditorContainer'
import { apiClient } from '../src/services/apiClient'
import '../src/index.css'

const fixture = await fetch('/test-frontage').then(r => r.json())
apiClient.post = async (url, body) => {
  if (url !== '/layout/frontage') throw Error(url)
  const response = await fetch('/test-frontage', { method: 'POST', body: JSON.stringify(body) })
  return { data: await response.json() }
}

function Probe() {
  const [design, setDesign] = useState(fixture.design)
  const [settings, update] = useState({features:{}, featureConfigs:{}, specialRequirements:''})
  const [editing, setEditing] = useState(false)
  if (editing) return <div style={{ height:'100vh' }}><FloorPlanEditorContainer design={design} onDesignChange={setDesign}/></div>
  const prompt = buildPromptFromWizard({ ...DEFAULT_WIZARD_STATE, ...settings,
    plot:{...DEFAULT_WIZARD_STATE.plot, width:'30', length:'50'}, rooms:[{type:'living_room', count:1, floor:0}] })
  return <main className="bg-slate-950 text-white p-3 min-h-screen">
    <ExtraFeaturesStep {...settings} onChange={update}/>
    <button id="edit" data-prompt={prompt} onClick={() => setEditing(true)}>Edit</button>
  </main>
}

createRoot(document.querySelector('#root')).render(<Probe/>)
