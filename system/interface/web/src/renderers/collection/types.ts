// What the collection renderer reads beyond `InstanceView`. All of it is optional
// and additive (dev plan §0.3: anything new is optional): a directory's
// `InstanceView` may carry its items and its content type's field declarations.
// Until the daemon gives `items`, a collection draws "items not given".

import type { InstanceView } from '../types'

/** A field as a type declares it (`types/<type>/type.yaml` → `fields.<name>`). */
export type FieldDecl = {
  type?: string
  cardinality?: 'one' | 'many' | string
  optional?: boolean
  allowed_values?: unknown[]
  description?: string
  /** Set on fields kept in their own file or folder (`description.md`, `tasks/`). */
  storage?: string
  [key: string]: unknown
}

/** One item of a directory. */
export type CollectionItem = {
  /** What `jah:open` gets: the instance id, or the path from the principal root. */
  address: string
  id?: string | null
  title?: string
  /** The type id (`type.task`). */
  type?: string
  path?: string
  /** A page's frontmatter, otherwise its `instance.yaml` fields. */
  fields?: Record<string, unknown>
}

/** A directory's `InstanceView`, with the optional parts the collection draws. */
export type CollectionView = InstanceView & {
  /** The directory's items, in the order to show them. */
  items?: CollectionItem[]
  /** The content type's fields (`types/<content_type>/type.yaml`), for the table's columns. */
  item_fields?: Record<string, FieldDecl>
}

/** `interface.options` the collection understands. */
export type CollectionOptions = {
  /** Default: a list for pages, documents and sessions; a table otherwise. */
  layout?: 'list' | 'table' | 'board'
  /** Table columns, by field name (the title column always comes first). */
  columns?: string[]
  /** Board lanes: the field to group by (default `status`). */
  group_by?: string
  /** A field to sort by; `-field` for descending. */
  sort?: string
  /** Show the first N items, with a control to show the rest. */
  limit?: number
}
