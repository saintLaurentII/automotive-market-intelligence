import { useEffect, useState } from 'react'
import { getQueueStatus, getWorkers } from '../api/admin'

export default function AdminPage() {
  const [status, setStatus] = useState(null)
  const [workers, setWorkers] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = () => {
    setLoading(true)
    Promise.all([getQueueStatus(), getWorkers()])
      .then(([resStatus, resWorkers]) => {
        setStatus(resStatus.data)
        setWorkers(resWorkers.data)
      })
      .catch(() => setError('Impossible de charger les données admin'))
      .finally(() => setLoading(false))
  }

  useEffect(() => { load() }, [])

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Administration</h1>
        <button
          onClick={load}
          className="text-sm border px-3 py-1.5 rounded hover:bg-gray-50"
        >
          Actualiser
        </button>
      </div>

      {loading && <p className="text-gray-500">Chargement…</p>}
      {error && <p className="text-red-600">{error}</p>}

      {status && (
        <section>
          <h2 className="font-semibold text-gray-700 mb-3">Statut de la queue</h2>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <StatCard label="En attente" value={status.queue.pending ?? '—'} />
            <StatCard label="En cours" value={status.queue.running ?? '—'} />
            <StatCard label="Succès (24h)" value={status.performance_24h.completed ?? '—'} />
            <StatCard
              label="Taux de succès"
              value={status.performance_24h.success_rate != null ? `${Math.round(status.performance_24h.success_rate * 100)}%` : '—'}
            />
          </div>
        </section>
      )}

      {workers && (
        <section>
          <h2 className="font-semibold text-gray-700 mb-3">
            Workers actifs ({Object.keys(workers.workers).length})
          </h2>
          {Object.keys(workers.workers).length === 0 ? (
            <p className="text-gray-400 text-sm">Aucun worker actif.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm border rounded-lg overflow-hidden">
                <thead className="bg-gray-50 text-gray-600 text-left">
                  <tr>
                    <th className="px-4 py-2">Worker ID</th>
                    <th className="px-4 py-2">Job ID</th>
                    <th className="px-4 py-2">Statut</th>
                    <th className="px-4 py-2">Démarré</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {Object.entries(workers.workers).flatMap(([workerId, jobs]) => jobs.map((w) => (
                    <tr key={w.job_id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs">{workerId}</td>
                      <td className="px-4 py-2 font-mono text-xs">{w.job_id ?? '—'}</td>
                      <td className="px-4 py-2">En cours</td>
                      <td className="px-4 py-2 text-gray-500">{w.started_at ?? '—'}</td>
                    </tr>
                  )))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  )
}

function StatCard({ label, value }) {
  return (
    <div className="bg-white border rounded-lg p-4 text-center shadow-sm">
      <p className="text-2xl font-bold">{value}</p>
      <p className="text-sm text-gray-500 mt-1">{label}</p>
    </div>
  )
}
