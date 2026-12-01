import { useEffect, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'

export default function EvidenceProbe({ state }) {
  const { gl, scene, camera } = useThree()
  const measurement = useRef(null)
  useEffect(() => {
    window.evidence3d = { setMode: state.handleModeChange, ready: state.isModelRendered,
      viewMode: state.viewMode, glbUrl: state.glbUrl, setCallouts: state.setShowCallouts }
    window.evidenceFps = (duration = 5000) => new Promise(resolve => {
      measurement.current = { start: performance.now(), last: null, deltas: [], duration, resolve }
    })
    const context = gl.getContext(), debug = context.getExtension('WEBGL_debug_renderer_info')
    window.evidenceRenderer = { vendor: debug ? context.getParameter(debug.UNMASKED_VENDOR_WEBGL) : context.getParameter(context.VENDOR),
      renderer: debug ? context.getParameter(debug.UNMASKED_RENDERER_WEBGL) : context.getParameter(context.RENDERER),
      version: context.getParameter(context.VERSION), width: gl.domElement.width, height: gl.domElement.height }
    window.evidenceFrameHouse = () => {
      const box = new THREE.Box3()
      scene.updateMatrixWorld(true)
      scene.traverse(object => {
        let visible=true
        for(let parent=object;parent;parent=parent.parent) if(!parent.visible) visible=false
        if (visible && object.isMesh && /^(Wall_|Roof_|Floor_)/.test(object.name)) box.expandByObject(object)
      })
      if (box.isEmpty()) return false
      const center = box.getCenter(new THREE.Vector3()), size = box.getSize(new THREE.Vector3())
      const distance = Math.max(size.x, size.z, size.y) * 1.85
      const angle=state.viewMode==='dollhouse' ? new THREE.Vector3(.65,1.45,.9) : new THREE.Vector3(.85,.7,1)
      camera.position.copy(center).add(angle.normalize().multiplyScalar(distance))
      camera.lookAt(center); camera.updateProjectionMatrix()
      state.controlsRef.current.target.copy(center)
      state.targetPos.current.copy(center); state.targetCamPos.current.copy(camera.position)
      return { center:center.toArray(),size:size.toArray(),position:camera.position.toArray() }
    }
  }, [state.handleModeChange, state.isModelRendered, state.viewMode, state.glbUrl, state.setShowCallouts, gl, scene, camera])
  useFrame(() => {
    const m = measurement.current
    if (!m) return
    const now = performance.now()
    if (m.last !== null) m.deltas.push(now - m.last)
    m.last = now
    if (now - m.start >= m.duration && m.deltas.length) {
      const values = [...m.deltas].sort((a,b) => a-b), seconds = m.deltas.reduce((a,b) => a+b,0) / 1000
      m.resolve({ frames: m.deltas.length, seconds, fps: m.deltas.length / seconds,
        frame_ms_p50: values[Math.floor(values.length * .5)], frame_ms_p95: values[Math.floor(values.length * .95)] })
      measurement.current = null
    }
  })
  return null
}
