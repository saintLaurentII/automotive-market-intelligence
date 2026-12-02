import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function Layout({ children }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <div className="min-h-screen flex flex-col">
      <nav className="bg-white border-b shadow-sm">
        <div className="max-w-6xl mx-auto px-4 h-14 flex items-center justify-between">
          <Link to="/searches" className="font-bold text-blue-700 text-lg tracking-tight">
            Automotive Market Intelligence
          </Link>
          <div className="flex items-center gap-6 text-sm">
            <Link to="/searches" className="hover:text-blue-600">Recherches</Link>
            <Link to="/profile" className="hover:text-blue-600">Profil</Link>
            {user?.role === 'admin' && (
              <Link to="/admin" className="hover:text-blue-600 text-purple-700 font-medium">
                Admin
              </Link>
            )}
            <button
              onClick={handleLogout}
              className="text-red-500 hover:text-red-700"
            >
              Déconnexion
            </button>
          </div>
        </div>
      </nav>
      <main className="flex-1 max-w-6xl mx-auto w-full px-4 py-6">
        {children}
      </main>
    </div>
  )
}
