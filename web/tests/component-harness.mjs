import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { jsx, jsxs } from 'react/jsx-runtime'
import { transformWithOxc } from 'vite'

// Execute the component's own handlers and effects with deterministic hook scheduling.
export async function componentHarness(path, name, globals = {}) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8')
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
    .replace(/^import ['"][^'"]+['"]\n/gm, '')
    .replace(/export default /g, '').replace(/export function /g, 'function ')
  const compiled = await transformWithOxc(source, 'Component.tsx')
  const slots = [], effects = []
  let index = 0, output
  const Component = runInNewContext(compiled.code.replace(/^import .*?;\n/gm, '') + `\n${name}`, {
    require: () => ({ jsx, jsxs }), ...globals,
    useRef(initial) {
      const slot = index++
      if (!(slot in slots)) slots[slot] = { current: initial }
      return slots[slot]
    },
    useState(initial) {
      const slot = index++
      if (!(slot in slots)) slots[slot] = typeof initial === 'function' ? initial() : initial
      return [slots[slot], value => { slots[slot] = typeof value === 'function' ? value(slots[slot]) : value }]
    },
    useEffect(effect, dependencies) {
      const slot = index++
      const previous = slots[slot]
      if (!previous || dependencies.some((value, i) => value !== previous.dependencies[i])) {
        previous?.cleanup?.()
        const next = { dependencies }
        slots[slot] = next
        effects.push(() => { next.cleanup = effect() })
      }
    },
  })
  return {
    render(props) {
      index = 0
      output = Component(props)
      while (effects.length) effects.shift()()
      return output
    },
    unmount() { for (const slot of slots) slot?.cleanup?.() },
  }
}

export function elements(node, predicate) {
  if (!node || typeof node !== 'object') return []
  if (Array.isArray(node)) return node.flatMap(child => elements(child, predicate))
  return [...(predicate(node) ? [node] : []), ...elements(node.props?.children, predicate)]
}
export const byText = (node, text) => elements(node, element => element.props?.children === text)[0]
export const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done }); return { promise, resolve } }
export const settle = () => new Promise(resolve => setImmediate(resolve))
