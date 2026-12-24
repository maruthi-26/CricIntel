import { useEffect, useState, useCallback } from 'react'
import { MessageSquareText, ExternalLink, RefreshCw } from 'lucide-react'
import { api, stamp, type Plan } from './domain'

export interface AIStatus {
  keys: number
  model: string
  last_call: string | null
  today: number
  failures: number
  cap: number
  mode: string
}

export function useAIStatus() {
  const [status, setStatus] = useState<AIStatus>()
  const [error, setError] = useState('')
  const refresh = useCallback(() => {
    let active = true
    api<AIStatus>('assistant/status')
      .then((v) => {
        if (active) {
          setStatus(v)
          setError('')
        }
      })
      .catch(() => {
        if (active) setError('Assistant status unavailable')
      })
    return () => {
      active = false
    }
  }, [])
  useEffect(() => refresh(), [refresh])
  return { status, error, refresh }
}

export function AIStatusPill({ status }: { status?: AIStatus }) {
  if (!status) return null
  const isLocal = status.keys === 0 || status.mode === 'local'
  return (
    <span
      className={'ai-status-pill ' + (isLocal ? 'is-local' : 'is-ready')}
      title={
        isLocal
          ? 'No active Gemini API key configured; deterministic local explanations active'
          : `Gemini grounded mode (${status.model})`
      }
    >
      <span className="ai-dot" aria-hidden="true" />
      {isLocal ? 'AI assistant off · Local mode' : `Gemini ready · ${status.today}/${status.cap}`}
    </span>
  )
}

interface Explanation {
  text: string
  sources: { title: string; url: string; date: string }[]
  mode: string
  updated: string | null
  sentiment?: string
}

type Topic = 'need' | 'rules' | 'news' | 'pitch'

export function Assistant({
  plan,
  topic,
  subject,
  label,
}: {
  plan: Plan
  topic: Topic
  subject?: string
  label: string
}) {
  const [busy, setBusy] = useState(false)
  const [answer, setAnswer] = useState<Explanation>()
  const [error, setError] = useState('')

  useEffect(() => {
    setAnswer(undefined)
    setError('')
  }, [plan.team, plan.version, topic, subject])

  async function request() {
    setBusy(true)
    setError('')
    try {
      setAnswer(await api('assistant', { plan, topic, ...(subject ? { subject } : {}) }))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="assistant-view">
      {!answer ? (
        <button type="button" className="link assistant-trigger" onClick={request} disabled={busy}>
          <MessageSquareText size={16} />
          {busy ? 'Preparing explanation…' : label}
        </button>
      ) : (
        <div className="assistant-card" role="region" aria-label={label}>
          <div className="spread">
            <small className="assistant-meta">
              {/local|off/i.test(answer.mode)
                ? 'AI assistant off · Local explanation'
                : topic === 'rules'
                  ? 'AI-generated · AI-summarized, verify against official source'
                  : 'AI-generated'}
              {answer.updated ? ' · ' + stamp(answer.updated) : ''}
            </small>
            <button type="button" className="link" onClick={request} disabled={busy} aria-label={'Refresh ' + label}>
              <RefreshCw size={13} />
              {busy ? 'Updating…' : 'Refresh'}
            </button>
          </div>
          <p className="pretty-copy">{answer.text}</p>
          {answer.sentiment && <small className="assistant-sentiment">Expert view · {answer.sentiment}</small>}
          {answer.sources.length > 0 ? (
            <div className="assistant-sources">
              <small className="muted">Sources:</small>
              {answer.sources.map((s) => (
                <a key={s.url + s.title} href={s.url} target="_blank" rel="noreferrer">
                  {s.title} · {s.date} <ExternalLink size={12} />
                </a>
              ))}
            </div>
          ) : (
            <small className="muted">Sources: Reviewed pre-cutoff archive &amp; snapshot records</small>
          )}
        </div>
      )}
      {error && (
        <p className="caution" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
