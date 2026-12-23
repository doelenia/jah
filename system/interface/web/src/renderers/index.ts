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

export type * from './types'
