import { Link } from 'react-router-dom'
import { deactivateSearch, reactivateSearch, deleteSearch } from '../api/searches'
import { useState } from 'react'

export default function SearchCard({ search, onRefresh }) {
  const [busy, setBusy] = useState(false)

  const toggle = async () => {
    setBusy(true)
    try {
      if (search.is_active) {
        await deactivateSearch(search.id)
      } else {
        await reactivateSearch(search.id)
      }
      onRefresh()
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (!confirm(`Supprimer la recherche "${search.name}" ?`)) return
    setBusy(true)
    try {
      await deleteSearch(search.id)
      onRefresh()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="bg-white border rounded-lg p-4 shadow-sm flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold text-base">{search.name}</h3>
          <p className="text-sm text-gray-500 mt-0.5">
            {search.brand} {search.model}
            {search.price_max_eur && ` · max ${search.price_max_eur.toLocaleString()} €`}
            {search.mileage_max_km && ` · max ${search.mileage_max_km.toLocaleString()} km`}
          </p>
        </div>
        <span
          className={`text-xs font-medium px-2 py-0.5 rounded-full shrink-0 ${
            search.is_active
              ? 'bg-green-100 text-green-700'
              : 'bg-gray-100 text-gray-500'
          }`}
        >
          {search.is_active ? 'Active' : 'Inactive'}
        </span>
      </div>
      <div className="flex gap-2 flex-wrap">
        <Link
          to={`/searches/${search.id}/results`}
          className="text-sm bg-blue-600 text-white px-3 py-1.5 rounded hover:bg-blue-700"
        >
          Résultats
        </Link>
        <Link
          to={`/searches/${search.id}/edit`}
          className="text-sm border px-3 py-1.5 rounded hover:bg-gray-50"
        >
          Modifier
        </Link>
        <button
          onClick={toggle}
          disabled={busy}
          className="text-sm border px-3 py-1.5 rounded hover:bg-gray-50 disabled:opacity-50"
        >
          {search.is_active ? 'Désactiver' : 'Réactiver'}
        </button>
        <button
          onClick={remove}
          disabled={busy}
          className="text-sm text-red-600 border border-red-200 px-3 py-1.5 rounded hover:bg-red-50 disabled:opacity-50 ml-auto"
        >
          Supprimer
        </button>
      </div>
    </div>
  )
}
