import { useState } from 'react'
import type { Player } from './types'
type Photo = {
  file: string
  source: string
  license: string
  licenseUrl: string
  author: string
  focus?: number
}
const files = import.meta.glob<Record<string, Photo>>('./photos.json', { eager: true, import: 'default' })
export const photos = files['./photos.json'] ?? {}
export function Portrait({ p }: { p: Player }) {
  const [failed, setFailed] = useState('')
  const photo = photos[p.id]
  const parts = p.name.trim().split(/\s+/)
  return (
    <span className="avatar" aria-hidden="true">
      {photo && failed !== p.id ? (
        <img
          alt=""
          src={photo.file}
          loading="lazy"
          decoding="async"
          onError={() => setFailed(p.id)}
          style={{ objectFit: 'cover', objectPosition: '50% ' + (photo.focus ?? 32) + '%' }}
        />
      ) : (
        parts[0][0] + (parts.length > 1 ? parts.at(-1)![0] : '')
      )}
    </span>
  )
}
export function Credit({ id }: { id: string }) {
  const p = photos[id]
  return p ? (
    <small className="credit">
      Wikimedia Commons thumbnail ·{' '}
      <a href={p.source} target="_blank" rel="noreferrer">
        {p.author}
      </a>{' '}
      ·{' '}
      <a href={p.licenseUrl} target="_blank" rel="noreferrer">
        {p.license}
      </a>
    </small>
  ) : null
}
