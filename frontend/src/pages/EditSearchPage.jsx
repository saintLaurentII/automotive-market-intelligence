import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { getSearch, updateSearch } from '../api/searches'
import SearchForm from '../components/SearchForm'

export default function EditSearchPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [initial, setInitial] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    getSearch(id).then((res) => setInitial(res.data)).catch(() => navigate('/searches'))
  }, [id])

  const handleSubmit = async (payload) => {
    setLoading(true)
    try {
      await updateSearch(id, payload)
      navigate('/searches')
    } finally {
      setLoading(false)
    }
  }

  if (!initial) return <p className="text-gray-500">Chargement…</p>

  return (
    <div className="max-w-2xl mx-auto">
      <h1 className="text-2xl font-bold mb-6">Modifier la recherche</h1>
      <SearchForm
        initial={initial}
        onSubmit={handleSubmit}
        submitLabel="Enregistrer les modifications"
        loading={loading}
      />
    </div>
  )
}
