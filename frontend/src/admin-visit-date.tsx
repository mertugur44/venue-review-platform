import { useLayoutEffect, useRef, useState } from 'react'

const monthPattern = '0?[1-9]|1[0-2]'

function daysInMonth(year: string, month: string) {
  const date = new Date(0)
  date.setUTCFullYear(Number(year) || 2000, Number(month), 0)
  return date.getUTCDate()
}

export function VisitDateField({ initial }: { initial?: string | null }) {
  const [[year = '', month = '', day = ''], setParts] = useState(() => initial?.split('-') ?? [])
  const dayInput = useRef<HTMLInputElement>(null)
  const value = [year, month && month.padStart(2, '0'), month && day && day.padStart(2, '0')]
    .filter(Boolean).join('-')

  useLayoutEffect(() => {
    const invalidDay = day && month && Number(day) > daysInMonth(year, month)
    dayInput.current?.setCustomValidity(invalidDay ? 'Bu ay için geçerli bir gün girin.' : '')
  }, [day, month, year])

  return (
    <div className="admin-field" role="group" aria-labelledby="visit-date-label" aria-describedby="visit-date-help">
      <span id="visit-date-label">Son ziyaret tarihi</span>
      <div className="admin-visit-parts">
        <label htmlFor="visit-day">Gün
          <input ref={dayInput} id="visit-day" inputMode="numeric" pattern="0?[1-9]|[12][0-9]|3[01]"
            maxLength={2} placeholder="GG" value={day}
            onChange={(event) => setParts([year, month, event.currentTarget.value])} />
        </label>
        <label htmlFor="visit-month">Ay
          <input id="visit-month" inputMode="numeric" pattern={monthPattern}
            maxLength={2} placeholder="AA" value={month} required={day !== ''}
            onChange={(event) => {
              const next = event.currentTarget.value
              setParts([year, next, next ? day : ''])
            }} />
        </label>
        <label htmlFor="visit-year">Yıl
          <input id="visit-year" inputMode="numeric" pattern="(?!0000)[0-9]{4}" maxLength={4}
            placeholder="YYYY" value={year} required
            onChange={(event) => setParts([event.currentTarget.value, month, day])} />
        </label>
      </div>
      <p id="visit-date-help" className="admin-help">Yıl zorunlu. Gün girerseniz ayı da girin.</p>
      <input type="hidden" name="last_visit_date" value={value} />
    </div>
  )
}
