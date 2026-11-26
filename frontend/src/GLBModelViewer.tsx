import { useEffect, useRef, useState, type KeyboardEvent, type MutableRefObject } from 'react'

type Primitive = {
  positions: Float32Array
  normals: Float32Array
  indices: Uint32Array
  color: [number, number, number, number]
}

type GltfNode = {
  matrix?: number[]
  translation?: number[]
  rotation?: number[]
  scale?: number[]
  mesh?: number
  children?: number[]
}

type GltfDocument = {
  scene?: number
  scenes?: Array<{ nodes?: number[] }>
  nodes?: GltfNode[]
  meshes?: Array<{ primitives?: Array<{ attributes?: Record<string, number>; indices?: number; material?: number; mode?: number }> }>
  accessors?: Array<{ bufferView?: number; byteOffset?: number; componentType: number; count: number; type: string; normalized?: boolean }>
  bufferViews?: Array<{ byteOffset?: number; byteLength: number; byteStride?: number }>
  materials?: Array<{ pbrMetallicRoughness?: { baseColorFactor?: number[] }; emissiveFactor?: number[] }>
}

type GpuPrimitive = {
  positions: WebGLBuffer
  normals: WebGLBuffer
  indices: WebGLBuffer
  count: number
  color: [number, number, number, number]
}

const identity = () => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1])

function multiply(a: Float32Array, b: Float32Array): Float32Array {
  const out = new Float32Array(16)
  for (let column = 0; column < 4; column += 1) {
    for (let row = 0; row < 4; row += 1) {
      out[column * 4 + row] = a[row] * b[column * 4] + a[4 + row] * b[column * 4 + 1] + a[8 + row] * b[column * 4 + 2] + a[12 + row] * b[column * 4 + 3]
    }
  }
  return out
}

function nodeTransform(node: GltfNode): Float32Array {
  if (node.matrix?.length === 16) return new Float32Array(node.matrix)
  const [x, y, z, w] = node.rotation || [0, 0, 0, 1]
  const [sx, sy, sz] = node.scale || [1, 1, 1]
  const [tx, ty, tz] = node.translation || [0, 0, 0]
  const x2 = x + x, y2 = y + y, z2 = z + z
  const xx = x * x2, xy = x * y2, xz = x * z2
  const yy = y * y2, yz = y * z2, zz = z * z2
  const wx = w * x2, wy = w * y2, wz = w * z2
  return new Float32Array([
    (1 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0,
    (xy - wz) * sy, (1 - (xx + zz)) * sy, (yz + wx) * sy, 0,
    (xz + wy) * sz, (yz - wx) * sz, (1 - (xx + yy)) * sz, 0,
    tx, ty, tz, 1,
  ])
}

function transformPoint(matrix: Float32Array, x: number, y: number, z: number): [number, number, number] {
  const w = matrix[3] * x + matrix[7] * y + matrix[11] * z + matrix[15]
  const divisor = w && w !== 1 ? w : 1
  return [
    (matrix[0] * x + matrix[4] * y + matrix[8] * z + matrix[12]) / divisor,
    (matrix[1] * x + matrix[5] * y + matrix[9] * z + matrix[13]) / divisor,
    (matrix[2] * x + matrix[6] * y + matrix[10] * z + matrix[14]) / divisor,
  ]
}

function transformDirection(matrix: Float32Array, x: number, y: number, z: number): [number, number, number] {
  const tx = matrix[0] * x + matrix[4] * y + matrix[8] * z
  const ty = matrix[1] * x + matrix[5] * y + matrix[9] * z
  const tz = matrix[2] * x + matrix[6] * y + matrix[10] * z
  const length = Math.hypot(tx, ty, tz) || 1
  return [tx / length, ty / length, tz / length]
}

function parseGlb(buffer: ArrayBuffer): { document: GltfDocument; binary: Uint8Array } {
  const view = new DataView(buffer)
  if (view.byteLength < 20 || view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2) {
    throw new Error('This file is not a binary glTF 2.0 model.')
  }
  let offset = 12
  let document: GltfDocument | null = null
  let binary = new Uint8Array()
  while (offset + 8 <= view.byteLength) {
    const length = view.getUint32(offset, true)
    const kind = view.getUint32(offset + 4, true)
    const start = offset + 8
    if (length < 0 || start + length > view.byteLength) throw new Error('The 3D model file is incomplete.')
    if (kind === 0x4e4f534a) {
      const json = new TextDecoder().decode(new Uint8Array(buffer, start, length)).replace(/[\u0000\s]+$/g, '')
      document = JSON.parse(json) as GltfDocument
    } else if (kind === 0x004e4942) {
      binary = new Uint8Array(buffer, start, length)
    }
    offset = start + length
  }
  if (!document || !binary.length) throw new Error('The 3D model has no embedded geometry data.')
  return { document, binary }
}

function accessorValues(document: GltfDocument, binary: Uint8Array, index: number): number[] {
  const accessor = document.accessors?.[index]
  if (!accessor || accessor.bufferView === undefined) throw new Error('The 3D model contains an unsupported accessor.')
  const bufferView = document.bufferViews?.[accessor.bufferView]
  if (!bufferView) throw new Error('The 3D model contains an invalid geometry buffer.')
  const components = accessor.type === 'SCALAR' ? 1 : accessor.type === 'VEC2' ? 2 : accessor.type === 'VEC3' ? 3 : accessor.type === 'VEC4' ? 4 : 0
  if (!components) throw new Error(`Unsupported 3D attribute type: ${accessor.type}`)
  const bytesPerComponent = accessor.componentType === 5126 || accessor.componentType === 5125 ? 4 : accessor.componentType === 5123 ? 2 : accessor.componentType === 5121 ? 1 : 0
  if (!bytesPerComponent) throw new Error('The 3D model uses an unsupported numeric format.')
  const stride = bufferView.byteStride || components * bytesPerComponent
  const start = (bufferView.byteOffset || 0) + (accessor.byteOffset || 0)
  const data = new DataView(binary.buffer, binary.byteOffset, binary.byteLength)
  const values = new Array<number>(accessor.count * components)
  let output = 0
  for (let item = 0; item < accessor.count; item += 1) {
    for (let component = 0; component < components; component += 1) {
      const at = start + item * stride + component * bytesPerComponent
      let value: number
      if (accessor.componentType === 5126) value = data.getFloat32(at, true)
      else if (accessor.componentType === 5125) value = data.getUint32(at, true)
      else if (accessor.componentType === 5123) value = data.getUint16(at, true)
      else value = data.getUint8(at)
      if (accessor.normalized && accessor.componentType === 5121) value /= 255
      else if (accessor.normalized && accessor.componentType === 5123) value /= 65535
      values[output] = value
      output += 1
    }
  }
  return values
}

function readPrimitives(document: GltfDocument, binary: Uint8Array): Primitive[] {
  const primitives: Primitive[] = []
  const meshes = document.meshes || []
  const nodes = document.nodes || []
  const scenes = document.scenes || []
  const scene = scenes[document.scene || 0]
  const roots = scene?.nodes || nodes.map((_, index) => index).filter((index) => !nodes.some((node) => node.children?.includes(index)))
  const visited = new Set<number>()

  const visit = (nodeIndex: number, parent: Float32Array) => {
    if (visited.has(nodeIndex)) return
    visited.add(nodeIndex)
    const node = nodes[nodeIndex]
    if (!node) return
    const transform = multiply(parent, nodeTransform(node))
    if (node.mesh !== undefined) {
      for (const primitive of meshes[node.mesh]?.primitives || []) {
        if ((primitive.mode ?? 4) !== 4 || primitive.attributes?.POSITION === undefined) continue
        const sourcePositions = accessorValues(document, binary, primitive.attributes.POSITION)
        const sourceNormals = primitive.attributes.NORMAL === undefined ? [] : accessorValues(document, binary, primitive.attributes.NORMAL)
        const positions = new Float32Array(sourcePositions.length)
        const normals = new Float32Array(sourcePositions.length)
        for (let i = 0; i < sourcePositions.length; i += 3) {
          positions.set(transformPoint(transform, sourcePositions[i], sourcePositions[i + 1], sourcePositions[i + 2]), i)
          if (sourceNormals.length) normals.set(transformDirection(transform, sourceNormals[i], sourceNormals[i + 1], sourceNormals[i + 2]), i)
        }
        let indices = primitive.indices === undefined
          ? Uint32Array.from({ length: sourcePositions.length / 3 }, (_, index) => index)
          : Uint32Array.from(accessorValues(document, binary, primitive.indices))
        if (!sourceNormals.length) {
          for (let i = 0; i + 2 < indices.length; i += 3) {
            const a = indices[i] * 3, b = indices[i + 1] * 3, c = indices[i + 2] * 3
            const ux = positions[b] - positions[a], uy = positions[b + 1] - positions[a + 1], uz = positions[b + 2] - positions[a + 2]
            const vx = positions[c] - positions[a], vy = positions[c + 1] - positions[a + 1], vz = positions[c + 2] - positions[a + 2]
            const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx
            for (const point of [a, b, c]) { normals[point] += nx; normals[point + 1] += ny; normals[point + 2] += nz }
          }
          for (let i = 0; i < normals.length; i += 3) {
            const length = Math.hypot(normals[i], normals[i + 1], normals[i + 2]) || 1
            normals[i] /= length; normals[i + 1] /= length; normals[i + 2] /= length
          }
        }
        const material = document.materials?.[primitive.material ?? -1]
        const base = material?.pbrMetallicRoughness?.baseColorFactor || [0.68, 0.78, 0.9, 1]
        const glow = material?.emissiveFactor || [0, 0, 0]
        const color: [number, number, number, number] = [
          Math.min(1, base[0] + glow[0] * 0.3), Math.min(1, base[1] + glow[1] * 0.3),
          Math.min(1, base[2] + glow[2] * 0.3), base[3] ?? 1,
        ]
        primitives.push({ positions, normals, indices, color })
      }
    }
    for (const child of node.children || []) visit(child, transform)
  }

  roots.forEach((index) => visit(index, identity()))
  if (!primitives.length) throw new Error('This model has no triangle meshes to display.')
  let minX = Infinity, minY = Infinity, minZ = Infinity, maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity
  for (const primitive of primitives) {
    for (let i = 0; i < primitive.positions.length; i += 3) {
      minX = Math.min(minX, primitive.positions[i]); maxX = Math.max(maxX, primitive.positions[i])
      minY = Math.min(minY, primitive.positions[i + 1]); maxY = Math.max(maxY, primitive.positions[i + 1])
      minZ = Math.min(minZ, primitive.positions[i + 2]); maxZ = Math.max(maxZ, primitive.positions[i + 2])
    }
  }
  const center: [number, number, number] = [(minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2]
  let radius = 0
  for (const primitive of primitives) {
    for (let i = 0; i < primitive.positions.length; i += 3) {
      primitive.positions[i] -= center[0]; primitive.positions[i + 1] -= center[1]; primitive.positions[i + 2] -= center[2]
      radius = Math.max(radius, Math.hypot(primitive.positions[i], primitive.positions[i + 1], primitive.positions[i + 2]))
    }
  }
  const scale = radius > 0 ? 2.25 / radius : 1
  primitives.forEach((primitive) => { for (let i = 0; i < primitive.positions.length; i += 1) primitive.positions[i] *= scale })
  return primitives
}

function compileShader(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type)
  if (!shader) throw new Error('WebGL could not create a shader.')
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const message = gl.getShaderInfoLog(shader) || 'Unknown shader error'
    gl.deleteShader(shader)
    throw new Error(`WebGL shader error: ${message}`)
  }
  return shader
}

function perspective(fov: number, aspect: number, near: number, far: number): Float32Array {
  const f = 1 / Math.tan(fov / 2), out = new Float32Array(16)
  out[0] = f / aspect; out[5] = f; out[10] = (far + near) / (near - far); out[11] = -1
  out[14] = (2 * far * near) / (near - far)
  return out
}

function lookAt(eye: [number, number, number], target: [number, number, number]): Float32Array {
  const normalize = (v: [number, number, number]): [number, number, number] => { const length = Math.hypot(...v) || 1; return [v[0] / length, v[1] / length, v[2] / length] }
  const cross = (a: [number, number, number], b: [number, number, number]): [number, number, number] => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
  const dot = (a: [number, number, number], b: [number, number, number]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
  const z = normalize([eye[0] - target[0], eye[1] - target[1], eye[2] - target[2]])
  const x = normalize(cross([0, 1, 0], z)), y = cross(z, x)
  return new Float32Array([
    x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0,
    -dot(x, eye), -dot(y, eye), -dot(z, eye), 1,
  ])
}

function startRenderer(canvas: HTMLCanvasElement, primitives: Primitive[], angle: MutableRefObject<number>, distance: MutableRefObject<number>): () => void {
  const gl = canvas.getContext('webgl2', { antialias: true, alpha: false, powerPreference: 'low-power' })
  if (!gl) throw new Error('This browser does not support WebGL 2.')
  const vertex = compileShader(gl, gl.VERTEX_SHADER, `#version 300 es
    in vec3 aPosition; in vec3 aNormal; uniform mat4 uViewProjection; out vec3 vNormal;
    void main() { gl_Position = uViewProjection * vec4(aPosition, 1.0); vNormal = aNormal; }
  `)
  const fragment = compileShader(gl, gl.FRAGMENT_SHADER, `#version 300 es
    precision highp float; in vec3 vNormal; uniform vec4 uColor; out vec4 outColor;
    void main() { vec3 n = normalize(vNormal); vec3 l = normalize(vec3(-0.42, 0.78, 0.46)); float d = max(dot(n, l), 0.0); vec3 rgb = pow(max(uColor.rgb * (0.48 + d * 0.72), vec3(0.0)), vec3(1.0 / 2.2)); outColor = vec4(rgb, uColor.a); }
  `)
  const program = gl.createProgram()
  if (!program) throw new Error('WebGL could not create a rendering program.')
  gl.attachShader(program, vertex); gl.attachShader(program, fragment); gl.linkProgram(program)
  gl.deleteShader(vertex); gl.deleteShader(fragment)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || 'WebGL could not link its rendering program.')
  const positionLocation = gl.getAttribLocation(program, 'aPosition')
  const normalLocation = gl.getAttribLocation(program, 'aNormal')
  const matrixLocation = gl.getUniformLocation(program, 'uViewProjection')
  const colorLocation = gl.getUniformLocation(program, 'uColor')
  const gpu: GpuPrimitive[] = []
  const allocate = (data: Float32Array | Uint32Array): WebGLBuffer => {
    const buffer = gl.createBuffer()
    if (!buffer) throw new Error('WebGL could not allocate model geometry.')
    gl.bindBuffer(data instanceof Uint32Array ? gl.ELEMENT_ARRAY_BUFFER : gl.ARRAY_BUFFER, buffer)
    gl.bufferData(data instanceof Uint32Array ? gl.ELEMENT_ARRAY_BUFFER : gl.ARRAY_BUFFER, data as ArrayBufferView<ArrayBuffer>, gl.STATIC_DRAW)
    return buffer
  }
  primitives.forEach((item) => gpu.push({
    positions: allocate(item.positions), normals: allocate(item.normals), indices: allocate(item.indices),
    count: item.indices.length, color: item.color,
  }))
  gl.enable(gl.DEPTH_TEST)
  gl.enable(gl.CULL_FACE)
  gl.cullFace(gl.BACK)
  gl.clearColor(0.035, 0.055, 0.09, 1)
  let frame = 0
  let lastTime = 0
  const draw = (now: number) => {
    if (now - lastTime > 16) {
      lastTime = now
      const pixelRatio = Math.min(window.devicePixelRatio || 1, 2)
      const width = Math.max(1, Math.round(canvas.clientWidth * pixelRatio))
      const height = Math.max(1, Math.round(canvas.clientHeight * pixelRatio))
      if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height }
      gl.viewport(0, 0, width, height)
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
      gl.useProgram(program)
      const eye: [number, number, number] = [Math.sin(angle.current) * distance.current, distance.current * 0.3, Math.cos(angle.current) * distance.current]
      const viewProjection = multiply(perspective(Math.PI / 4, width / height, 0.05, 30), lookAt(eye, [0, 0, 0]))
      gl.uniformMatrix4fv(matrixLocation, false, viewProjection)
      for (const item of gpu) {
        gl.bindBuffer(gl.ARRAY_BUFFER, item.positions); gl.enableVertexAttribArray(positionLocation); gl.vertexAttribPointer(positionLocation, 3, gl.FLOAT, false, 0, 0)
        gl.bindBuffer(gl.ARRAY_BUFFER, item.normals); gl.enableVertexAttribArray(normalLocation); gl.vertexAttribPointer(normalLocation, 3, gl.FLOAT, false, 0, 0)
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, item.indices)
        gl.uniform4fv(colorLocation, item.color)
        gl.drawElements(gl.TRIANGLES, item.count, gl.UNSIGNED_INT, 0)
      }
      angle.current += 0.004
    }
    frame = window.requestAnimationFrame(draw)
  }
  frame = window.requestAnimationFrame(draw)
  return () => {
    window.cancelAnimationFrame(frame)
    gpu.forEach((item) => { gl.deleteBuffer(item.positions); gl.deleteBuffer(item.normals); gl.deleteBuffer(item.indices) })
    gl.deleteProgram(program)
  }
}

export function GLBModelViewer({ url, name, compact = false }: { url: string; name: string; compact?: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const angleRef = useRef(0.5)
  const distanceRef = useRef(4.4)
  const dragRef = useRef({ active: false, x: 0 })
  const [status, setStatus] = useState('Loading 3D character…')
  const [problem, setProblem] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    let disposed = false
    let stopRenderer: (() => void) | undefined
    setStatus('Loading 3D character…')
    setProblem('')
    fetch(url, { signal: controller.signal })
      .then((response) => { if (!response.ok) throw new Error(`Model download returned ${response.status}.`); return response.arrayBuffer() })
      .then((buffer) => {
        if (disposed || !canvasRef.current) return
        const { document, binary } = parseGlb(buffer)
        const primitives = readPrimitives(document, binary)
        stopRenderer = startRenderer(canvasRef.current, primitives, angleRef, distanceRef)
        setStatus('')
      })
      .catch((error: unknown) => { if (!controller.signal.aborted) { setStatus(''); setProblem(error instanceof Error ? error.message : 'The 3D model could not be loaded.') } })
    return () => { disposed = true; controller.abort(); stopRenderer?.() }
  }, [url])

  const rotateWithKey = (event: KeyboardEvent<HTMLCanvasElement>) => {
    if (event.key === 'ArrowLeft') { angleRef.current -= 0.18; event.preventDefault() }
    if (event.key === 'ArrowRight') { angleRef.current += 0.18; event.preventDefault() }
  }

  return <div className={`glb-viewer-frame ${compact ? 'glb-viewer-compact' : ''}`}>
    <canvas
      ref={canvasRef}
      className="glb-viewer-canvas"
      role="img"
      aria-label={`Interactive 3D preview of ${name}`}
      tabIndex={0}
      onKeyDown={rotateWithKey}
      onPointerDown={(event) => { dragRef.current = { active: true, x: event.clientX }; event.currentTarget.setPointerCapture(event.pointerId) }}
      onPointerMove={(event) => { if (dragRef.current.active) { angleRef.current -= (event.clientX - dragRef.current.x) * 0.012; dragRef.current.x = event.clientX } }}
      onPointerUp={() => { dragRef.current.active = false }}
      onPointerCancel={() => { dragRef.current.active = false }}
      onWheel={(event) => { distanceRef.current = Math.max(2.8, Math.min(7.5, distanceRef.current + Math.sign(event.deltaY) * 0.25)) }}
    />
    {status && <div className="glb-viewer-status" role="status">{status}</div>}
    {problem && <div className="glb-viewer-error" role="alert">{problem}</div>}
    {!problem && !compact && <span className="glb-viewer-hint">Drag to rotate · scroll to zoom · use ← → keys</span>}
  </div>
}
