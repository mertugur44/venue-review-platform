import { useSyncExternalStore, type ComponentProps } from 'react'

function subscribe(onChange: () => void) {
  window.addEventListener('popstate', onChange)
  return () => window.removeEventListener('popstate', onChange)
}

export function useLocation(initial = '/') {
  return useSyncExternalStore(subscribe, () => window.location.pathname + window.location.search, () => initial)
}

export function navigate(href: string, replace = false) {
  if (href === window.location.pathname + window.location.search) return

  if (replace) window.history.replaceState(null, '', href)
  else window.history.pushState(null, '', href)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export function Link({ href, onClick, ...props }: ComponentProps<'a'> & { href: string }) {
  return (
    <a
      {...props}
      href={href}
      onClick={(event) => {
        onClick?.(event)
        if (
          event.defaultPrevented || event.button !== 0 || event.metaKey ||
          event.ctrlKey || event.shiftKey || event.altKey || props.target
        ) return

        event.preventDefault()
        navigate(href)
      }}
    />
  )
}
