// The renderers, by the name an interface's `renderer` field gives
// (`types/interface/type.yaml`). The shell (J7) wires them through this map.

import { collection } from './collection'
import { fields } from './fields'
import { reader } from './reader'
import { session } from './session'
import type { Renderer } from './types'
import { writer } from './writer'

export const renderers: Record<string, Renderer> = {
  writer,
  reader,
  collection,
  fields,
  session,
}

/**
 * The renderer an interface's `renderer` field names. A path to the interface's
 * own code, or any name not built in, opens in `fields`, which shows the path
 * (dev plan Q13).
 */
export function resolveRenderer(name: string | undefined): Renderer {
  return (name && Object.hasOwn(renderers, name) ? renderers[name] : undefined) ?? renderers.fields
}

export type * from './types'
