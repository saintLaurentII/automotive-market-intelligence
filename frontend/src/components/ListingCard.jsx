const SCORE_COLOR = (score) => {
  if (score >= 80) return 'bg-green-100 text-green-700'
  if (score >= 50) return 'bg-yellow-100 text-yellow-700'
  return 'bg-red-100 text-red-600'
}

export default function ListingCard({ listing }) {
  const { listing: ad, match_report: match } = listing

  return (
    <div className="bg-white border rounded-lg shadow-sm overflow-hidden flex flex-col">
      {ad.image_url && (
        <img
          src={ad.image_url}
          alt={ad.title}
          className="h-44 w-full object-cover"
          loading="lazy"
        />
      )}
      {!ad.image_url && (
        <div className="h-44 bg-gray-100 flex items-center justify-center text-gray-400 text-sm">
          Pas d'image
        </div>
      )}
      <div className="p-4 flex flex-col gap-2 flex-1">
        <div className="flex items-start justify-between gap-2">
          <h3 className="font-semibold text-sm leading-tight line-clamp-2">{ad.title}</h3>
          {match && (
            <span className={`text-xs font-bold px-2 py-0.5 rounded-full shrink-0 ${SCORE_COLOR(match.score)}`}>
              {match.score}/100
            </span>
          )}
        </div>
        <div className="text-sm text-gray-600 flex flex-wrap gap-x-3 gap-y-0.5">
          {ad.price_eur && <span className="font-medium text-gray-900">{ad.price_eur.toLocaleString()} €</span>}
          {ad.mileage_km && <span>{ad.mileage_km.toLocaleString()} km</span>}
          {ad.year && <span>{ad.year}</span>}
          {ad.energy && <span>{ad.energy}</span>}
          {ad.gearbox && <span>{ad.gearbox}</span>}
        </div>
        {ad.location && <p className="text-xs text-gray-400">{ad.location}</p>}
        {match?.market_context && (
          <div className="text-xs text-green-800 bg-green-50 border-l-4 border-green-400 px-3 py-2 rounded-r">
            📊 {match.market_context}
          </div>
        )}
        {match?.explanation && (
          <div className="text-xs text-amber-800 bg-amber-50 border-l-4 border-amber-400 px-3 py-2 rounded-r italic">
            🔍 {match.explanation}
          </div>
        )}
        <div className="mt-auto flex items-center justify-between pt-2">
          <span className="text-xs bg-gray-100 text-gray-500 px-2 py-0.5 rounded">{ad.source}</span>
          <a
            href={ad.href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs text-blue-600 hover:underline"
          >
            Voir l'annonce →
          </a>
        </div>
      </div>
    </div>
  )
}
