import { LoadingManager } from 'three'
import { KTX2Loader } from 'three/examples/jsm/loaders/KTX2Loader.js'
import basisJsUrl from 'three/examples/jsm/libs/basis/basis_transcoder.js?url'
import basisWasmUrl from 'three/examples/jsm/libs/basis/basis_transcoder.wasm?url'

const ktx2Loaders = new WeakMap()

export function configureGltfLoader(loader, renderer) {
  let ktx2Loader = ktx2Loaders.get(renderer)
  if (!ktx2Loader) {
    const manager = new LoadingManager()
    const decoderFiles = new Map([
      ['basis_transcoder.js', basisJsUrl],
      ['basis_transcoder.wasm', basisWasmUrl],
    ])
    manager.setURLModifier((url) => decoderFiles.get(url) ?? url)
    const hasTouchPointer = typeof window !== 'undefined'
      && window.matchMedia('(pointer: coarse)').matches
    ktx2Loader = new KTX2Loader(manager)
      .setWorkerLimit(hasTouchPointer ? 1 : 2)
      .detectSupport(renderer)
    ktx2Loaders.set(renderer, ktx2Loader)
  }
  loader.setKTX2Loader(ktx2Loader)
}
