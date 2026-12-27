import { describe, expect, it } from 'vitest'
import { qs, safeUrl } from './api'

describe('safeUrl', () => {
  it('allows only http(s) links from untrusted job data', () => {
    expect(safeUrl('https://boards.greenhouse.io/acme/jobs/1')).toBe('https://boards.greenhouse.io/acme/jobs/1')
    expect(safeUrl('javascript:alert(1)')).toBeNull()
    expect(safeUrl('data:text/html,<script>')).toBeNull()
    expect(safeUrl('not a url')).toBeNull()
  })
})

describe('qs', () => {
  it('drops empty values', () => {
    expect(qs({ a: 1, b: '', c: null, d: false, e: 'x y' })).toBe('?a=1&e=x+y')
    expect(qs({})).toBe('')
  })
})
