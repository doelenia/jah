import { describe, expect, it } from 'vitest'
import { movedIn } from './place'

const P = 'personal.main'

describe('placing a page: its `in` after the move', () => {
  it('a list: leaves the context it was dragged from, joins the other', () => {
    expect(movedIn(['project.a'], 'project.a', 'project.b', P)).toEqual(['project.b'])
    expect(movedIn(['project.a', 'project.c'], 'project.a', 'project.b', P)).toEqual(['project.c', 'project.b'])
    expect(movedIn(['project.b'], 'project.a', 'project.b', P)).toEqual(['project.b'])
    expect(movedIn('project.a', 'project.a', 'project.b', P)).toEqual(['project.b'])
  })

  it('no `in` is personal, both ways', () => {
    expect(movedIn(undefined, P, 'project.a', P)).toEqual(['project.a'])
    expect(movedIn(['project.a'], 'project.a', P, P)).toBeUndefined()
    expect(movedIn(['project.a', 'project.c'], 'project.a', P, P)).toEqual(['project.c', P])
  })

  it('a map: the whole page moves, blocks placed on their own stay', () => {
    expect(movedIn({ 'project.a': 'all', 'project.c': ['k3f9'] }, 'project.a', 'project.b', P)).toEqual({ 'project.b': 'all', 'project.c': ['k3f9'] })
    expect(movedIn({ 'project.a': ['k3f9'] }, 'project.a', 'project.b', P)).toEqual({ 'project.a': ['k3f9'], 'project.b': 'all' })
    expect(movedIn({ 'project.a': 'all' }, 'project.a', P, P)).toBeUndefined()
  })
})
