/** Navigate within the app (hash routes, see App.tsx). */
export function go(path: string) {
  window.location.hash = path
  window.scrollTo({ top: 0 })
}
