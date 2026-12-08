import type { HoldWeather } from './api'
import { day, type UiLang } from './i18n'

export function weatherSummary(w: HoldWeather, lang: UiLang) {
  const hi = lang === 'hi'
  const window = day(w.from_date, lang) + ' – ' + day(w.to_date, lang, true)
  if (w.status === 'unavailable') return hi
    ? `${window} के लिए स्थानीय पूर्वानुमान उपलब्ध नहीं है। रुकने का फैसला करने से पहले मौसम जाँचें।`
    : `Local forecast unavailable for ${window}. Check the weather before deciding to wait.`
  if (w.status === 'clear') return hi
    ? `${window} के पूर्वानुमान में बारिश की चेतावनी नहीं है। इससे आगे के दिनों के लिए मौसम फिर जाँचें।`
    : `The forecast for ${window} did not trigger a rain warning. Check again for the rest of the holding period.`
  const when = w.risk_date ? day(w.risk_date, lang, true) : window
  const amount = w.rain_mm != null ? `${w.rain_mm} ${hi ? 'मिमी ' : 'mm of '}` : ''
  const forecast = hi ? `${when} को ${amount}बारिश का अनुमान है। ` : `${amount}rain forecast for ${when}. `
  if (w.effect === 'sell') return forecast + (hi ? 'माल खुले में है। इसे सूखा रखने की व्यवस्था करें या बेचने का विकल्प चुनें।' : 'Your load is exposed. Arrange dry storage or choose a sale option.')
  if (w.effect === 'conditional') return forecast + (hi ? 'तभी रुकें जब माल सूखा रख सकें।' : 'Wait only if you can keep this load dry.')
  if (w.effect === 'protected') return forecast + (hi ? 'माल को सूखी जगह पर रखें और मौसम फिर जाँचें।' : 'Keep the load under cover and recheck the weather.')
  return forecast.trim()
}
