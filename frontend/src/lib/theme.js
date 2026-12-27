export function initTheme() {
  const dark = localStorage.theme === 'dark' || (!localStorage.theme && window.matchMedia?.('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', !!dark)
}
export function toggleTheme() {
  const dark = !document.documentElement.classList.contains('dark')
  document.documentElement.classList.toggle('dark', dark)
  localStorage.theme = dark ? 'dark' : 'light'
  return dark
}
