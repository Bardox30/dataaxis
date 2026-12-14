// Muestra fecha/hora en la zona horaria local del navegador, pero SIEMPRE
// etiquetando cuál es esa zona (ej. "GMT-5") — sin forzar ninguna zona en particular.
export function formatDateTime(value: string | number | Date): string {
  return new Date(value).toLocaleString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit',
    timeZoneName: 'short',
  })
}

export function formatDate(value: string | number | Date): string {
  return new Date(value).toLocaleDateString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
    timeZoneName: 'short',
  })
}
