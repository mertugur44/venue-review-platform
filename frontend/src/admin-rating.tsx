export function AdminRating({ value }: { value: number }) {
  const label = String(value).replace('.', ',')

  return (
    <span className="rating" role="img" aria-label={`5 üzerinden ${label} yıldız`}>
      <RatingStars value={value} />
      <span className="rating-value" aria-hidden="true">{label}/5</span>
    </span>
  )
}

export function RatingStars({ value }: { value: number }) {
  return (
    <span className="rating-stars" aria-hidden="true">
      {Array.from({ length: 5 }, (_, index) => {
        const fill = value - index
        if (fill > 0 && fill < 1) {
          return (
            <span key={index} className="rating-star-partial">
              <span>☆</span>
              <span style={{ clipPath: `inset(0 ${(1 - fill) * 100}% 0 0)` }}>★</span>
            </span>
          )
        }
        return <span key={index}>{fill > 0 ? '★' : '☆'}</span>
      })}
    </span>
  )
}
