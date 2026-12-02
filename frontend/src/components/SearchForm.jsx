import { useState, useEffect } from 'react'
import { getBrands, getModels } from '../api/catalog'

const EMPTY = {
  name: '',
  brand: '',
  model: '',
  trims: '',
  price_max_eur: '',
  mileage_max_km: '',
  year_min: '',
  year_max: '',
  horsepower_min: '',
  horsepower_max: '',
  gearbox: '',
  fuel: '',
  color_ext: '',
  must_have_text: '',
  nice_to_have: '',
  threshold_notify: 70,
}

export default function SearchForm({ initial = {}, onSubmit, submitLabel = 'Enregistrer', loading = false }) {
  const [form, setForm] = useState({ ...EMPTY, ...initial })
  const [brands, setBrands] = useState([])
  const [models, setModels] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    getBrands().then((res) => setBrands(res.data)).catch(() => {})
  }, [])

  useEffect(() => {
    if (form.brand) {
      getModels(form.brand).then((res) => setModels(res.data)).catch(() => setModels([]))
    } else {
      setModels([])
    }
  }, [form.brand])

  const set = (key) => (e) => {
    const val = e.target.type === 'number' ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value
    if (key === 'brand') {
      setForm((f) => ({ ...f, brand: val, model: '' }))
    } else {
      setForm((f) => ({ ...f, [key]: val }))
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    // Strip empty strings to avoid sending empty optional fields
    const payload = Object.fromEntries(
      Object.entries(form).filter(([, v]) => v !== '' && v !== null)
    )
    try {
      await onSubmit(payload)
    } catch (err) {
      setError(err.response?.data?.detail || 'Erreur lors de la sauvegarde')
    }
  }

  const field = (label, key, type = 'text', extra = {}) => (
    <div>
      <label className="block text-sm font-medium mb-1">{label}</label>
      <input
        type={type}
        value={form[key]}
        onChange={set(key)}
        className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
        {...extra}
      />
    </div>
  )

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      {/* Identity */}
      <section className="space-y-3">
        <h2 className="font-semibold text-gray-700 border-b pb-1">Identité</h2>
        {field('Nom de la recherche *', 'name', 'text', { required: true })}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm font-medium mb-1">Marque *</label>
            <select
              required
              value={form.brand}
              onChange={set('brand')}
              className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value="">-- choisir --</option>
              {brands.map((b) => (
                <option key={b} value={b}>{b}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Modèle *</label>
            <select
              required
              value={form.model}
              onChange={set('model')}
              disabled={!form.brand}
              className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
            >
              <option value="">-- choisir --</option>
              {models.map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </div>
        </div>
        {field('Finition / motorisation (ex: 1.5 VVT-i)', 'trims')}
      </section>

      {/* Filters */}
      <section className="space-y-3">
        <h2 className="font-semibold text-gray-700 border-b pb-1">Filtres</h2>
        <div className="grid grid-cols-2 gap-3">
          {field('Prix max (€)', 'price_max_eur', 'number', { min: 0 })}
          {field('Kilométrage max (km)', 'mileage_max_km', 'number', { min: 0 })}
          {field('Année min', 'year_min', 'number', { min: 1990, max: 2030 })}
          {field('Année max', 'year_max', 'number', { min: 1990, max: 2030 })}
          {field('Puissance min (ch)', 'horsepower_min', 'number', { min: 0 })}
          {field('Puissance max (ch)', 'horsepower_max', 'number', { min: 0 })}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm font-medium mb-1">Boîte</label>
            <select
              value={form.gearbox}
              onChange={set('gearbox')}
              className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value="">-- indifférent --</option>
              <option value="manuelle">Manuelle</option>
              <option value="automatique">Automatique</option>
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Carburant</label>
            <select
              value={form.fuel}
              onChange={set('fuel')}
              className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value="">-- indifférent --</option>
              <option value="essence">Essence</option>
              <option value="diesel">Diesel</option>
              <option value="hybride">Hybride</option>
              <option value="électrique">Électrique</option>
            </select>
          </div>
        </div>
        {field('Couleur extérieure', 'color_ext')}
      </section>

      {/* AI criteria */}
      <section className="space-y-3">
        <h2 className="font-semibold text-gray-700 border-b pb-1">Critères IA</h2>
        <div>
          <label className="block text-sm font-medium mb-1">Équipements indispensables</label>
          <textarea
            value={form.must_have_text}
            onChange={(e) => setForm((f) => ({ ...f, must_have_text: e.target.value }))}
            rows={2}
            placeholder="ex: toit ouvrant, caméra de recul, GPS"
            className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">Équipements souhaités</label>
          <textarea
            value={form.nice_to_have}
            onChange={(e) => setForm((f) => ({ ...f, nice_to_have: e.target.value }))}
            rows={2}
            placeholder="ex: cuir, Apple CarPlay"
            className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">
            Score minimum de notification : <span className="font-bold">{form.threshold_notify}</span>
          </label>
          <input
            type="range"
            min={0}
            max={100}
            value={form.threshold_notify}
            onChange={set('threshold_notify')}
            className="w-full"
          />
        </div>
      </section>

      {error && <p className="text-red-600 text-sm">{error}</p>}

      <button
        type="submit"
        disabled={loading}
        className="w-full bg-blue-600 text-white py-2 rounded hover:bg-blue-700 disabled:opacity-50"
      >
        {loading ? 'Enregistrement…' : submitLabel}
      </button>
    </form>
  )
}
