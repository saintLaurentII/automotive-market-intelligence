import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { getSearchResults, getSearch } from '../api/searches'
import ListingCard from '../components/ListingCard'
import Spinner from '../components/Spinner'

export default function ResultsPage() {
  const { id } = useParams()
  const [data, setData] = useState(null)
  const [search, setSearch] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([getSearchResults(id), getSearch(id)])
      .then(([resData, resSearch]) => {
        setData(resData.data)
        setSearch(resSearch.data)
      })
      .catch((err) => {
        const detail = err.response?.data?.detail
        if (err.response?.status === 202) {
          setError(detail || 'Recherche en cours, revenez dans quelques instants.')
        } else {
          setError(detail || 'Impossible de charger les résultats')
        }
      })
      .finally(() => setLoading(false))
  }, [id])

  // Sort by score descending
  const sorted = data?.results
    ? [...data.results].sort((a, b) => (b.match_report?.score ?? 0) - (a.match_report?.score ?? 0))
    : []

  const PAGE_SIZE = 25
  const [page, setPage] = useState(1)
  const totalPages = Math.ceil(sorted.length / PAGE_SIZE)
  const paginated = sorted.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div>
      <div className="flex items-center gap-3 mb-6">
        <Link to="/searches" className="text-sm text-gray-500 hover:text-blue-600">← Retour</Link>
        <h1 className="text-2xl font-bold">
          {search ? `Résultats — ${search.name}` : 'Résultats'}
        </h1>
        {data && (
          <span className="ml-auto text-sm text-gray-500">
            {data.total_listings} annonce{data.total_listings !== 1 ? 's' : ''}
          </span>
        )}
      </div>

      {data?.market_tension && (
        <div className="mb-5 flex items-start gap-2 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          <span className="shrink-0 text-base">📈</span>
          <span>{data.market_tension}</span>
        </div>
      )}

      {loading && <div className="flex justify-center py-10"><Spinner className="text-blue-600" /></div>}
      {error && (
        <div className="bg-yellow-50 border border-yellow-200 text-yellow-800 rounded p-4 text-sm">
          {error}
        </div>
      )}

      {!loading && !error && sorted.length === 0 && (
        <div className="text-center py-16 text-gray-400">
          <p>Aucune annonce trouvée pour cette recherche.</p>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {paginated.map((item) => (
          <ListingCard key={item.listing.ad_id} listing={item} />
        ))}
      </div>

      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-2 mt-8">
          <button
            onClick={() => { setPage(1); window.scrollTo(0, 0) }}
            disabled={page === 1}
            className="px-2 py-1 text-sm border rounded disabled:opacity-30 hover:bg-gray-50"
          >
            «
          </button>
          <button
            onClick={() => { setPage(p => p - 1); window.scrollTo(0, 0) }}
            disabled={page === 1}
            className="px-3 py-1 text-sm border rounded disabled:opacity-30 hover:bg-gray-50"
          >
            ‹ Préc.
          </button>

          <span className="px-3 py-1 text-sm text-gray-600">
            Page {page} / {totalPages}
          </span>

          <button
            onClick={() => { setPage(p => p + 1); window.scrollTo(0, 0) }}
            disabled={page === totalPages}
            className="px-3 py-1 text-sm border rounded disabled:opacity-30 hover:bg-gray-50"
          >
            Suiv. ›
          </button>
          <button
            onClick={() => { setPage(totalPages); window.scrollTo(0, 0) }}
            disabled={page === totalPages}
            className="px-2 py-1 text-sm border rounded disabled:opacity-30 hover:bg-gray-50"
          >
            »
          </button>
        </div>
      )}
    </div>
  )
}
