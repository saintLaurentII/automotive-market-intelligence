import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { ToastProvider } from './context/ToastContext'
import ProtectedRoute from './components/ProtectedRoute'
import AdminRoute from './components/AdminRoute'
import Layout from './components/Layout'

import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import SearchesPage from './pages/SearchesPage'
import CreateSearchPage from './pages/CreateSearchPage'
import EditSearchPage from './pages/EditSearchPage'
import ResultsPage from './pages/ResultsPage'
import ProfilePage from './pages/ProfilePage'
import AdminPage from './pages/AdminPage'

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
      <BrowserRouter>
        <Routes>
          {/* Public */}
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />

          {/* Protected */}
          <Route
            path="/searches"
            element={
              <ProtectedRoute>
                <Layout><SearchesPage /></Layout>
              </ProtectedRoute>
            }
          />
          <Route
            path="/searches/new"
            element={
              <ProtectedRoute>
                <Layout><CreateSearchPage /></Layout>
              </ProtectedRoute>
            }
          />
          <Route
            path="/searches/:id/edit"
            element={
              <ProtectedRoute>
                <Layout><EditSearchPage /></Layout>
              </ProtectedRoute>
            }
          />
          <Route
            path="/searches/:id/results"
            element={
              <ProtectedRoute>
                <Layout><ResultsPage /></Layout>
              </ProtectedRoute>
            }
          />
          <Route
            path="/profile"
            element={
              <ProtectedRoute>
                <Layout><ProfilePage /></Layout>
              </ProtectedRoute>
            }
          />

          {/* Admin */}
          <Route
            path="/admin"
            element={
              <AdminRoute>
                <Layout><AdminPage /></Layout>
              </AdminRoute>
            }
          />

          {/* Fallback */}
          <Route path="*" element={<Navigate to="/searches" replace />} />
        </Routes>
      </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  )
}
