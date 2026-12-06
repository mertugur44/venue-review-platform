import { useState } from 'react'

type Precision = 'year' | 'month' | 'day'
const monthFormat = new Intl.DateTimeFormat('tr-TR', { month: 'long', timeZone: 'UTC' })
const months = Array.from({ length: 12 }, (_, index) => ({
  value: String(index + 1).padStart(2, '0'),
  label: monthFormat.format(new Date(Date.UTC(2020, index, 1))),
}))

function daysInMonth(year: string, month: string) {
  const date = new Date(0)
  date.setUTCFullYear(Number(year) || 2000, Number(month) || 1, 0)
  return date.getUTCDate()
}

export function VisitDateField({ initial }: { initial?: string | null }) {
  const [precision, setPrecision] = useState<Precision>(
    initial?.length === 4 ? 'year' : initial?.length === 7 ? 'month' : 'day',
  )
  const [[year = '', month = '', day = ''], setParts] = useState(() => initial?.split('-') ?? [])
  const dayCount = daysInMonth(year, month)
  const value = precision === 'year' ? year : precision === 'month' ? [year, month].join('-') : [year, month, day].join('-')

  return (
    <div className="admin-field">
      <label htmlFor="visit-precision">Son ziyaret tarihi</label>
      <select id="visit-precision" value={precision} onChange={(event) => setPrecision(event.currentTarget.value as Precision)}>
        <option value="year">Yalnız yıl</option>
        <option value="month">Yıl ve ay</option>
        <option value="day">Tam tarih</option>
      </select>
      <div className="admin-visit-parts">
        <div className="admin-field">
          <label htmlFor="visit-year">Yıl</label>
          <input id="visit-year" inputMode="numeric" pattern="(?!0000)[0-9]{4}" maxLength={4}
            placeholder="2026" value={year} required
            onChange={(event) => setParts([event.currentTarget.value, precision === 'year' ? '' : month])} />
        </div>
        {precision !== 'year' && <div className="admin-field">
          <label htmlFor="visit-month">Ay</label>
          <select id="visit-month" value={month} onChange={(event) => setParts([year, event.currentTarget.value])} required>
            <option value="" disabled>Ay seçin</option>
            {months.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>}
        {precision === 'day' && <div className="admin-field">
          <label htmlFor="visit-day">Gün</label>
          <select id="visit-day" value={day} onChange={(event) => setParts([year, month, event.currentTarget.value])} required>
            <option value="" disabled>Gün seçin</option>
            {Array.from({ length: dayCount }, (_, index) => (
              <option key={index} value={String(index + 1).padStart(2, '0')}>{index + 1}</option>
            ))}
          </select>
        </div>}
      </div>
      <input type="hidden" name="last_visit_date" value={value} />
    </div>
  )
}
