import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createSearch } from '../api/searches'
import SearchForm from '../components/SearchForm'

export default function CreateSearchPage() {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (payload) => {
    setLoading(true)
    try {
      await createSearch(payload)
      navigate('/searches')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-2xl mx-auto">
      <h1 className="text-2xl font-bold mb-6">Nouvelle recherche</h1>
      <SearchForm onSubmit={handleSubmit} submitLabel="Créer la recherche" loading={loading} />
    </div>
  )
}
