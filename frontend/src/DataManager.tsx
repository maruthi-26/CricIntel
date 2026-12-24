import { useState, useEffect } from 'react'
import { Upload, Database, AlertTriangle } from 'lucide-react'
import { api, date, stamp, type Plan } from './domain'
import type { ManagerData } from './planTypes'
import { Assistant, AIStatusPill, useAIStatus } from './Assistant'

export function DataManager({
  plan,
  onImported,
  onLoaded,
}: {
  plan: Plan
  onImported: () => void
  onLoaded?: (info: ManagerData) => void
}) {
  const { status, error: serviceError } = useAIStatus()
  const [info, setInfo] = useState<ManagerData>()
  const [kind, setKind] = useState('news')
  const [rows, setRows] = useState<unknown[]>()
  const [filename, setFilename] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    let active = true
    api<ManagerData>('manager?' + new URLSearchParams({ version: plan.version }))
      .then((v) => {
        if (active) {
          setInfo(v)
          onLoaded?.(v)
        }
      })
      .catch((e) => {
        if (active) setError(e.message)
      })
    return () => {
      active = false
    }
  }, [plan.version, revision])

  async function stage(file?: File) {
    setError('')
    setRows(undefined)
    setMessage('')
    setFilename(file?.name ?? '')
    if (!file) return
    try {
      const content = JSON.parse(await file.text())
      const records = Array.isArray(content) ? content : content.rows
      if (!Array.isArray(records) || !records.length) {
        throw new Error('Provide a JSON array of reviewed rows or an object containing rows.')
      }
      setRows(records)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function importPack(packKind: string, title: string) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const updated = await api<ManagerData>('manager/import-pack', {
        kind: packKind,
        version: plan.version,
      })
      setInfo(updated)
      onLoaded?.(updated)
      setMessage(title + ' imported into reviewed coverage.')
      onImported()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function commit() {
    setBusy(true)
    setError('')
    try {
      await api('manager/import', { kind, version: plan.version, rows })
      setMessage(filename + ' imported.')
      setRows(undefined)
      setRevision((v) => v + 1)
      onImported()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const comps = info?.available_competitions ?? []
  const hasU19 = comps.some((c) => /u-?19/i.test(c))
  const hasVH = comps.some((c) => /vh|vijay/i.test(c))
  const alreadyShowsMissingNotice =
    info?.coverage?.some((r) => /u-19.*vijay hazare.*not imported/i.test(r.detail)) ||
    /u-19.*vijay hazare.*not imported/i.test(info?.missing_notice ?? '')

  return (
    <section className="panel data-manager" aria-labelledby="data-manager-heading">
      <div className="spread">
        <div>
          <h2 id="data-manager-heading">
            <Database size={18} aria-hidden="true" /> Data manager &amp; reviewed imports
          </h2>
          <small>Read-only evidence cutoff · {date(info?.cutoff ?? plan.version)}</small>
        </div>
        <AIStatusPill status={status} />
      </div>

      {(!hasU19 || !hasVH) && (
        <div className="caution" role="status">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>
            {info?.missing_notice && alreadyShowsMissingNotice
              ? info.missing_notice
              : 'U-19 and Vijay Hazare data not imported. Coverage incomplete.'}
          </span>
        </div>
      )}

      <div className="data-manager-grid">
        <div>
          <h3>Evidence coverage</h3>
          {info ? (
            <div className="coverage-list">
              {info.coverage.map((row) => (
                <div key={row.kind} className="coverage-record">
                  <div className="spread">
                    <b>{row.kind}</b>
                    <span>{row.rows} rows</span>
                  </div>
                  <small>{row.detail}</small>
                </div>
              ))}
            </div>
          ) : (
            <p className="muted">Loading coverage report…</p>
          )}
        </div>

        <div>
          <h3>Assistant &amp; rules status</h3>
          {status ? (
            <>
              <p>
                <b>{status.keys === 0 || status.mode === 'local' ? 'AI assistant off · Local mode' : 'Gemini configured'}</b>{' '}
                · {status.model}
              </p>
              <dl className="career-figures">
                <div>
                  <dt>Keys present</dt>
                  <dd>{status.keys}</dd>
                </div>
                <div>
                  <dt>Calls today</dt>
                  <dd>
                    {status.today} / {status.cap}
                  </dd>
                </div>
                <div>
                  <dt>Failures</dt>
                  <dd>{status.failures}</dd>
                </div>
              </dl>
              <small>{status.last_call ? 'Last call · ' + stamp(status.last_call) : 'No calls recorded'}</small>
            </>
          ) : (
            <p className="muted">{serviceError || 'Checking status…'}</p>
          )}
          <Assistant plan={plan} topic="rules" label="Explain auction rules" />
        </div>
      </div>

      {!!info?.packs?.length && (
        <div className="pack-section">
          <div className="spread">
            <div>
              <h3>Reviewed domestic &amp; youth packs (pre-cutoff)</h3>
              <small className="muted">
                Load curated State T20 (DPL, UP T20, Andhra, Maharaja, MP, Pondicherry, Kerala), Vijay Hazare,
                U-19, or First-Class evidence without inventing unreviewed records.
              </small>
            </div>
          </div>
          <div className="pack-grid">
            {info.packs.map((pack) => {
              const imported = info.imports.some((i) => i.kind === pack.kind)
              return (
                <div key={pack.kind} className="pack-card">
                  <div className="spread">
                    <b>{pack.title}</b>
                    <span className="pill">{pack.format}</span>
                  </div>
                  <small className="muted">
                    {pack.rows} reviewed records
                    {Array.isArray(pack.players) && pack.players.length
                      ? ` · ${pack.players.filter(Boolean).join(', ')}${pack.rows > pack.players.length ? ', …' : ''}`
                      : ` · ${pack.players} shortlisted players`}
                  </small>
                  <button
                    type="button"
                    className={imported ? 'compact-btn' : 'compact-btn primary'}
                    disabled={busy}
                    onClick={() => void importPack(pack.kind, pack.title)}
                  >
                    <Upload size={14} aria-hidden="true" />
                    {imported ? 'Re-import reviewed pack' : 'Import reviewed pack'}
                  </button>
                </div>
              )
            })}
          </div>
        </div>
      )}

      <details>
        <summary>Import reviewed records (JSON)</summary>
        <div className="row manager-inputs">
          <label>
            Dataset
            <select
              value={kind}
              onChange={(e) => {
                setKind(e.target.value)
                setRows(undefined)
                setMessage('')
              }}
            >
              {Object.keys(info?.sample_formats ?? { news: null }).map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            Reviewed JSON file
            <input
              type="file"
              key={kind + revision}
              accept="application/json,.json"
              onChange={(e) => void stage(e.target.files?.[0])}
            />
          </label>
        </div>
        {info?.sample_formats[kind] != null && (
          <details>
            <summary>Expected row format</summary>
            <pre>{JSON.stringify(info.sample_formats[kind], null, 2)}</pre>
          </details>
        )}
        {rows && (
          <div className="staged-import">
            <p>
              {filename} · {rows.length} records staged for validation
            </p>
            <pre>{JSON.stringify(rows.slice(0, 2), null, 2)}</pre>
            <button type="button" className="primary" disabled={busy} onClick={commit}>
              <Upload size={16} aria-hidden="true" /> {busy ? 'Importing…' : 'Import reviewed rows'}
            </button>
          </div>
        )}
      </details>

      {message && (
        <p className="form-note" role="status">
          {message}
        </p>
      )}
      {error && (
        <p className="caution" role="alert">
          {error}
        </p>
      )}

      {(info?.imports.length ?? 0) > 0 && (
        <details>
          <summary>Reviewed imports ({info!.imports.length})</summary>
          {info!.imports.map((i) => (
            <p key={i.digest}>
              {i.kind} · {i.count} records · {stamp(i.at)}
            </p>
          ))}
        </details>
      )}
    </section>
  )
}
