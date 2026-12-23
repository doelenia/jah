// The one markdown-it configuration for pages.
//
// Links are kept exactly as written: no URL normalization (it would turn the
// `^` of `jah:<id>#^<block>` into `%5E`) and no validation here. Renderers that
// draw HTML from it (the reader) decide which links are safe to follow.

import MarkdownItCtor, { type MarkdownIt } from 'markdown-it'

export function createMarkdownIt(): MarkdownIt {
  const md = new MarkdownItCtor('default', { html: false, linkify: true, typographer: false, breaks: false })
  md.linkify.set({ fuzzyLink: false, fuzzyEmail: false, fuzzyIP: false })
  md.normalizeLink = (url: string) => url
  md.normalizeLinkText = (url: string) => url
  md.validateLink = () => true
  return md
}

export const md = createMarkdownIt()
