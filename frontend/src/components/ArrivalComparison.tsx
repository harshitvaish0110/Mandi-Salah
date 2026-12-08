import type { Option } from '../lib/api'
import { compareArrivals } from '../lib/arrivals'
import { useUi } from '../lib/i18n'

export default function ArrivalComparison({ arrivals, qty, planLink = false }: { arrivals: Option['arrivals']; qty?: number; planLink?: boolean }) {
  const { lang } = useUi()
  const result = compareArrivals(arrivals, qty, lang)
  if (!result) return null
  if (!result.evidence) return <p className="mt-1 text-sm">{result.summary}</p>
  return <div className="mt-1 text-sm">
    <details>
      <summary className="cursor-pointer py-1 font-semibold">{result.summary}</summary>
      <p>{result.evidence}</p>
      <p>{result.note}</p>
    </details>
    {result.warning && <p className="font-semibold">{result.warning}{planLink && <> <a className="link" href="#buyer-confirmation"
      onClick={() => { const box = document.getElementById('buyer-confirmation')?.closest('details'); if (box) box.open = true }}>
      {lang === 'hi' ? 'तय मात्रा और भाव भरें' : 'Enter agreed quantity and price'}</a></>}</p>}
  </div>
}
