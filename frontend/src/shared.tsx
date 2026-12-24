import { Portrait } from './Portrait'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { X, ArrowRight } from 'lucide-react'
import {
  fmt,
  labels,
  roleTitle,
  ruleLabel,
  teamColors,
  money,
  date,
  type Work,
  type Plan,
  type Season,
  type Page,
  type AuctionReview,
} from './domain'
import type { Player } from './types'

export interface WorkspaceProps {
  plan: Plan
  work: Work
  season: Season
  members: Player[]
  update: (delta: Partial<Plan>) => void
  go: (page: Page) => void
  profile: (id: string) => void
  find: (department: string, id?: string, review?: AuctionReview) => void
}

export function ScoreboardNumber({
  value,
  formatted,
  className = '',
}: {
  value: number | string
  formatted: string
  className?: string
}) {
  const prev = useRef(value)
  const [flipKey, setFlipKey] = useState(0)
  useEffect(() => {
    if (prev.current !== value) {
      prev.current = value
      setFlipKey((k) => k + 1)
    }
  }, [value])
  return (
    <span
      key={flipKey}
      className={'scoreboard-num' + (flipKey > 0 ? ' flip' : '') + (className ? ' ' + className : '')}
    >
      {formatted}
    </span>
  )
}

export function StumpsIcon({ size = 18 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 17V4.5M10 17V4.5M15 17V4.5" />
      <path d="M4.2 3.2h4.4M11.4 3.2h4.4" />
    </svg>
  )
}

export function BatIcon({ size = 17 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M3.5 13.5 10.5 6.5l3 3-7 7-3-3Z" />
      <path d="m12 8 4.5-4.5" />
    </svg>
  )
}

export function BallIcon({ size = 16 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <circle cx="10" cy="10" r="7" />
      <path d="M6.2 4.8c2.6 2.8 2.6 7.6 0 10.4" />
      <path d="M13.8 4.8c-2.6 2.8-2.6 7.6 0 10.4" strokeDasharray="1.8 1.8" />
    </svg>
  )
}

export function GlovesIcon({ size = 17 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 16.5v-4.2l-1.8-2.3a1.2 1.2 0 0 1 1.9-1.5l1 1.2V4.8a1 1 0 0 1 2 0v3.5m0-3.5a1 1 0 0 1 2 0v3.7m0-3.1a1 1 0 0 1 2 0v4.1m0-3.1a1 1 0 0 1 2 0v5.1c0 2.1-1.3 3.7-3 4.8H6Z" />
    </svg>
  )
}

export function Badge({ code }: { code: string }) {
  const color = teamColors[code]?.primary ?? '#086648'
  return (
    <span className="club" style={{ color, backgroundColor: color + '14' }}>
      {code}
    </span>
  )
}

export function Modal({ name, close, children }: { name: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={name}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div className="dialog-body">
        <button className="close" aria-label="Close dialog" onClick={close}>
          <X size={19} />
        </button>
        {children}
      </div>
    </dialog>
  )
}

export const Initials = Portrait

export function Identity({
  p,
  profile,
  detail,
}: {
  p: Player
  profile: (id: string) => void
  detail?: string
}) {
  return (
    <button type="button" className="link person" onClick={() => profile(p.id)}>
      <Initials p={p} />
      <span>
        {p.name}
        <small>{detail ?? [labels[p.role] ?? roleTitle(p.role), p.country].filter(Boolean).join(' · ')}</small>
      </span>
    </button>
  )
}

export function Brief({ ctx, title, actions }: { ctx: WorkspaceProps; title: string; actions?: ReactNode }) {
  const { plan, season, work } = ctx
  const team = season.teams.find((t) => t.code === plan.team)!
  return (
    <>
      <div className="spread page-title">
        <h1>{title}</h1>
        <div className="row">{actions}</div>
      </div>
      <div className="brief">
        <div>
          <div className="row">
            <Badge code={plan.team} />
            <strong>{team.name}</strong>
          </div>
          <small>
            {date(work.report?.cutoff ?? season.effective)} · {season.phase}
            {plan.bids.length ? ' + simulation' : ''}
          </small>
        </div>
        <div>
          <small>Remaining purse</small>
          <strong>
            <ScoreboardNumber value={work.purse} formatted={money(work.purse)} />
          </strong>
        </div>
        <div>
          <small>Squad slots</small>
          <strong>
            <ScoreboardNumber value={work.slots} formatted={work.slots + ' open'} />
          </strong>
        </div>
        <div>
          <small>Overseas slots</small>
          <strong>
            <ScoreboardNumber value={work.overseas} formatted={work.overseas + ' open'} />
          </strong>
        </div>
        <div>
          <small>Squad score</small>
          <strong>
            <ScoreboardNumber value={work.after.score ?? '—'} formatted={fmt(work.after.score)} />{' '}
            <small>/ 100</small>
          </strong>
        </div>
      </div>
    </>
  )
}

export function Gaps({ ctx }: { ctx: WorkspaceProps }) {
  const { work, find } = ctx
  const needs = work.report?.needs ?? []
  if (needs.length > 0) {
    return (
      <div className="row gaps" aria-label="Squad gaps from team plan">
        <b>Priority needs</b>
        {needs.map((n) => (
          <button
            key={n.id}
            type="button"
            onClick={() => find(n.role, n.candidates[0] ?? '')}
            title={n.reason}
          >
            {roleTitle(n.role)} · {ruleLabel(n.rule)} <ArrowRight size={14} />
          </button>
        ))}
      </div>
    )
  }
  return (
    <div className="row gaps">
      <b>Squad coverage</b>
      {work.after.gaps.length > 0 ? (
        work.after.gaps.map((g) => (
          <button key={g.key} type="button" onClick={() => find(g.key)}>
            {labels[g.key] ?? roleTitle(g.key)} · {fmt(g.strength)} <ArrowRight size={14} />
          </button>
        ))
      ) : (
        <span className="pill">No unresolved squad gaps</span>
      )}
    </div>
  )
}

export function removeBids(plan: Plan, ids: string[]) {
  return {
    bids: plan.bids.filter((b) => !ids.includes(b.id)),
    locked: plan.locked.filter((id) => !ids.includes(id)),
    excluded: plan.excluded.filter((id) => !ids.includes(id)),
  }
}
