const indiaNumber = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const istTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
const istDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' })

export const number = (value) => indiaNumber.format(value)
export const money = (value) => `₹${number(value)} Cr`
export const percent = (value, digits = 1) => `${value.toFixed(digits)}%`
export const signed = (value) => value == null ? '—' : `${value > 0 ? '+' : ''}${percent(value)}`
export const eventType = (event) => event.kind === 'win' ? 'Order win' : 'Cancellation'
export const statusLabel = (value) => ({
  confirmed: 'Confirmed', cancelled: 'Cancelled', mou: 'MoU', unconfirmed: 'Unconfirmed',
})[value]
export const day = (timestamp) => istDate.format(new Date(timestamp))
export const time = (timestamp) => istTime.format(new Date(timestamp))
export const shortDay = (timestamp) => new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short',
}).format(new Date(timestamp))

export async function getJson(path, options) {
  const response = await fetch(path, options)
  if (!response.ok) throw new Error(`The request could not be completed (${response.status}).`)
  return response.json()
}
