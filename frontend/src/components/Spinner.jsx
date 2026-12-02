export default function Spinner({ className = '' }) {
  return (
    <div
      className={`inline-block h-5 w-5 border-2 border-current border-t-transparent rounded-full animate-spin ${className}`}
      role="status"
      aria-label="Chargement"
    />
  )
}
