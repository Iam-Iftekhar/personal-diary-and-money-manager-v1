/** One date format for the operator panel: absolute, local, unambiguous. */
export function shortMoment(value: string | null): string {
  if (!value) return 'never'
  return new Date(value).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
