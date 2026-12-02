import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { getMe, updateMe, deleteMe } from '../api/users'
import { useAuth } from '../context/AuthContext'

export default function ProfilePage() {
  const { logout } = useAuth()
  const navigate = useNavigate()
  const [profile, setProfile] = useState(null)

  // Edit form state
  const [email, setEmail] = useState('')
  const [currentPwd, setCurrentPwd] = useState('')
  const [newPwd, setNewPwd] = useState('')
  const [editMsg, setEditMsg] = useState(null)
  const [editLoading, setEditLoading] = useState(false)

  // Delete state
  const [deleteConfirm, setDeleteConfirm] = useState(false)
  const [deletePwd, setDeletePwd] = useState('')
  const [deleteMsg, setDeleteMsg] = useState(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  useEffect(() => {
    getMe().then((res) => {
      setProfile(res.data)
      setEmail(res.data.email)
    })
  }, [])

  const handleUpdate = async (e) => {
    e.preventDefault()
    setEditMsg(null)
    setEditLoading(true)
    const payload = { current_password: currentPwd }
    if (email !== profile.email) payload.new_email = email
    if (newPwd) payload.new_password = newPwd
    try {
      const response = await updateMe(payload)
      setProfile(response.data)
      setEmail(response.data.email)
      setEditMsg({ ok: true, text: 'Profil mis à jour.' })
      setCurrentPwd('')
      setNewPwd('')
    } catch (err) {
      setEditMsg({ ok: false, text: err.response?.data?.detail || 'Erreur' })
    } finally {
      setEditLoading(false)
    }
  }

  const handleDelete = async (e) => {
    e.preventDefault()
    setDeleteMsg(null)
    setDeleteLoading(true)
    try {
      await deleteMe(deletePwd)
      logout()
      navigate('/login')
    } catch (err) {
      setDeleteMsg({ ok: false, text: err.response?.data?.detail || 'Mot de passe incorrect' })
    } finally {
      setDeleteLoading(false)
    }
  }

  if (!profile) return <p className="text-gray-500">Chargement…</p>

  return (
    <div className="max-w-lg mx-auto space-y-10">
      <h1 className="text-2xl font-bold">Mon profil</h1>

      {/* Info */}
      <div className="bg-white border rounded-lg p-5 space-y-2 text-sm">
        <div className="flex justify-between">
          <span className="text-gray-500">Email</span>
          <span className="font-medium">{profile.email}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-gray-500">Rôle</span>
          <span className="font-medium capitalize">{profile.role}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-gray-500">Quota de recherches</span>
          <span className="font-medium">{profile.search_limit}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-gray-500">Compte actif</span>
          <span className={`font-medium ${profile.is_active ? 'text-green-600' : 'text-red-500'}`}>
            {profile.is_active ? 'Oui' : 'Non'}
          </span>
        </div>
      </div>

      {/* Edit */}
      <div className="bg-white border rounded-lg p-5">
        <h2 className="font-semibold mb-4">Modifier le compte</h2>
        <form onSubmit={handleUpdate} className="space-y-3">
          <div>
            <label className="block text-sm font-medium mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Nouveau mot de passe (laisser vide pour ne pas changer)</label>
            <input
              type="password"
              value={newPwd}
              onChange={(e) => setNewPwd(e.target.value)}
              minLength={8}
              className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Mot de passe actuel (requis pour confirmer)</label>
            <input
              type="password"
              required
              value={currentPwd}
              onChange={(e) => setCurrentPwd(e.target.value)}
              className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          {editMsg && (
            <p className={`text-sm ${editMsg.ok ? 'text-green-600' : 'text-red-600'}`}>{editMsg.text}</p>
          )}
          <button
            type="submit"
            disabled={editLoading}
            className="w-full bg-blue-600 text-white py-2 rounded hover:bg-blue-700 disabled:opacity-50 text-sm"
          >
            {editLoading ? 'Enregistrement…' : 'Enregistrer les modifications'}
          </button>
        </form>
      </div>

      {/* Delete */}
      <div className="bg-white border border-red-200 rounded-lg p-5">
        <h2 className="font-semibold mb-2 text-red-700">Supprimer le compte</h2>
        {!deleteConfirm ? (
          <button
            onClick={() => setDeleteConfirm(true)}
            className="text-sm text-red-600 border border-red-300 px-4 py-2 rounded hover:bg-red-50"
          >
            Supprimer mon compte
          </button>
        ) : (
          <form onSubmit={handleDelete} className="space-y-3">
            <p className="text-sm text-gray-600">
              Cette action est irréversible. Toutes vos recherches seront supprimées.
            </p>
            <div>
              <label className="block text-sm font-medium mb-1">Mot de passe pour confirmer</label>
              <input
                type="password"
                required
                value={deletePwd}
                onChange={(e) => setDeletePwd(e.target.value)}
                className="w-full border rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
              />
            </div>
            {deleteMsg && (
              <p className="text-sm text-red-600">{deleteMsg.text}</p>
            )}
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={deleteLoading}
                className="bg-red-600 text-white px-4 py-2 rounded hover:bg-red-700 disabled:opacity-50 text-sm"
              >
                {deleteLoading ? 'Suppression…' : 'Confirmer la suppression'}
              </button>
              <button
                type="button"
                onClick={() => setDeleteConfirm(false)}
                className="border px-4 py-2 rounded hover:bg-gray-50 text-sm"
              >
                Annuler
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
