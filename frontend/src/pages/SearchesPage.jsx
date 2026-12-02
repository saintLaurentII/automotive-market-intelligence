import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getSearches } from '../api/searches'
import SearchCard from '../components/SearchCard'
import Spinner from '../components/Spinner'

export default function SearchesPage() {
  const [searches, setSearches] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = () => {
    setLoading(true)
    getSearches()
      .then((res) => setSearches(res.data))
      .catch(() => setError('Impossible de charger les recherches'))
      .finally(() => setLoading(false))
  }

  useEffect(() => { load() }, [])

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Mes recherches</h1>
        <Link
          to="/searches/new"
          className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700 text-sm"
        >
          + Nouvelle recherche
        </Link>
      </div>

      {loading && <div className="flex justify-center py-10"><Spinner className="text-blue-600" /></div>}
      {error && <p className="text-red-600">{error}</p>}

      {!loading && searches.length === 0 && (
        <div className="text-center py-16 text-gray-400">
          <p className="text-lg">Aucune recherche pour l'instant.</p>
          <Link to="/searches/new" className="mt-3 inline-block text-blue-600 hover:underline">
            Créer votre première recherche
          </Link>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {searches.map((s) => (
          <SearchCard key={s.id} search={s} onRefresh={load} />
        ))}
      </div>
    </div>
  )
}
