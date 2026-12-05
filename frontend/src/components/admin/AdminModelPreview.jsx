/* eslint-disable react/prop-types, react/no-unknown-property */
import { Component, Suspense, useCallback, useRef, useState } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Environment, OrbitControls } from '@react-three/drei'
import { Box3, MathUtils, Sphere, Vector3 } from 'three'
import { BlenderHouseModel } from '../viewer3d/BlenderModel'
import ViewerLighting from '../viewer3d/ViewerLighting'
import { viewerRendererOptions } from '../viewer3d/viewerUtils'
import useViewerAssets from '../viewer3d/useViewerAssets'
import AdminLoader from './AdminLoader'

class ModelErrorBoundary extends Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

function ModelScene({ url, design, assets, onReady }) {
  const model = useRef(null)
  const controls = useRef(null)
  const waitingForFrame = useRef(false)
  const camera = useThree((state) => state.camera)
  const invalidate = useThree((state) => state.invalidate)

  const frameHouse = useCallback(() => {
    const houseBounds = new Box3()
    const sceneBounds = new Box3()
    const meshBounds = new Box3()
    model.current.updateWorldMatrix(true, true)
    model.current.traverseVisible((object) => {
      if (!object.isMesh) return
      if (!object.geometry.boundingBox) object.geometry.computeBoundingBox()
      meshBounds.copy(object.geometry.boundingBox).applyMatrix4(object.matrixWorld)
      sceneBounds.union(meshBounds)
      if (/^(wall_|floor_|architectural_foundation)/i.test(object.name)) {
        houseBounds.union(meshBounds)
      }
    })

    const bounds = houseBounds.isEmpty() ? sceneBounds : houseBounds
    if (!bounds.isEmpty()) {
      const { center, radius } = bounds.getBoundingSphere(new Sphere())
      const verticalFov = MathUtils.degToRad(camera.fov / 2)
      const horizontalFov = Math.atan(Math.tan(verticalFov) * camera.aspect)
      const distance = Math.max(1, radius * 1.1 / Math.sin(Math.min(verticalFov, horizontalFov)))
      const direction = new Vector3(1, 0.85, 1.2).normalize()
      camera.position.copy(center).addScaledVector(direction, distance)
      camera.far = Math.max(350, distance * 8)
      camera.updateProjectionMatrix()
      controls.current.target.copy(center)
      controls.current.update()
    }

    waitingForFrame.current = true
    invalidate()
  }, [camera, invalidate])

  useFrame(() => {
    if (!waitingForFrame.current) return
    waitingForFrame.current = false
    onReady(true)
  })

  return (
    <>
      <ViewerLighting />
      <OrbitControls ref={controls} />
      <group ref={model}>
        <Suspense fallback={null}>
          <BlenderHouseModel
            url={url}
            onLoaded={frameHouse}
            design={design}
            rooms={design?.rooms}
            uploadedAssets={assets.uploadedAssets}
            assetCatalogReady={assets.assetCatalogReady}
            furnitureItems={assets.editableFurniture}
            hiddenFurnitureIds={assets.hiddenBlenderFurnitureIds}
            preserveExportedFurniture={!design}
          />
        </Suspense>
      </group>
      <ModelErrorBoundary fallback={null}>
        <Suspense fallback={null}>
          <Environment preset="city" />
        </Suspense>
      </ModelErrorBoundary>
    </>
  )
}

export default function AdminModelPreview({ url, design }) {
  const [ready, setReady] = useState(false)
  const assets = useViewerAssets(design)

  return (
    <ModelErrorBoundary fallback={<p className="admin-model-message" role="alert">The 3D model could not be loaded.</p>}>
      <div className="admin-model">
        <Canvas
          aria-busy={!ready}
          frameloop="demand"
          shadows
          camera={{ position: [22, 22, 28], fov: 44, near: 0.05, far: 350 }}
          dpr={[1, 1.25]}
          gl={viewerRendererOptions}
          fallback={<p className="admin-model-message">WebGL is unavailable.</p>}
        >
          <ModelScene url={url} design={design} assets={assets} onReady={setReady} />
        </Canvas>
        {!ready && (
          <div className="admin-model-loader">
            <AdminLoader label="Loading 3D model…" />
          </div>
        )}
      </div>
    </ModelErrorBoundary>
  )
}
