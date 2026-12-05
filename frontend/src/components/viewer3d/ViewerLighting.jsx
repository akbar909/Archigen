/* eslint-disable react/prop-types, react/no-unknown-property */

export default function ViewerLighting({ isNightMode = false }) {
  return (
    <>
      <color attach="background" args={[isNightMode ? '#060911' : '#0a0e17']} />
      <ambientLight intensity={isNightMode ? 0.35 : 0.75} color={isNightMode ? '#1e293b' : '#f8fafc'} />
      <hemisphereLight
        intensity={isNightMode ? 0.3 : 0.6}
        groundColor="#090d16"
        color={isNightMode ? '#334155' : '#e0f2fe'}
      />
      <directionalLight
        position={[28, 42, 24]}
        intensity={isNightMode ? 0.5 : 2.0}
        color={isNightMode ? '#93c5fd' : '#fffbeb'}
        castShadow
        shadow-mapSize-width={1024}
        shadow-mapSize-height={1024}
        shadow-camera-left={-45}
        shadow-camera-right={45}
        shadow-camera-top={45}
        shadow-camera-bottom={-45}
        shadow-bias={-0.00005}
        shadow-normalBias={0.03}
      />
    </>
  )
}
