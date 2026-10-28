export type RouteName =
  | 'dashboard'
  | 'review'
  | 'decks'
  | 'cards'
  | 'import'
  | 'mff'
  | 'analytics'
  | 'export'
  | 'admin'
  | 'not-found';

export interface Route {
  name: RouteName;
  path: string;
  query: URLSearchParams;
}

const ROUTES: Record<string, RouteName> = {
  '/': 'dashboard',
  '/dashboard': 'dashboard',
  '/review': 'review',
  '/decks': 'decks',
  '/cards': 'cards',
  '/import': 'import',
  '/mff': 'mff',
  '/analytics': 'analytics',
  '/export': 'export',
  '/admin': 'admin',
};

function parseHash(hash: string): Route {
  const raw = hash.replace(/^#/, '') || '/';
  const [pathname, search = ''] = raw.split('?');
  const normalized = pathname.startsWith('/') ? pathname : `/${pathname}`;
  const name = ROUTES[normalized] ?? 'not-found';
  return {
    name,
    path: normalized,
    query: new URLSearchParams(search),
  };
}

const initialHash = typeof window !== 'undefined' ? window.location.hash : '#/';
let current = $state<Route>(parseHash(initialHash));

export const router = {
  get current(): Route {
    return current;
  },
  navigate(path: string, options: { replace?: boolean } = {}): void {
    const target = path.startsWith('/') ? path : `/${path}`;
    if (options.replace) {
      window.history.replaceState(null, '', `#${target}`);
      current = parseHash(`#${target}`);
      return;
    }
    window.location.hash = target;
  },
  start(): () => void {
    const onHashChange = () => {
      current = parseHash(window.location.hash);
      window.scrollTo({ top: 0, behavior: 'instant' });
    };
    window.addEventListener('hashchange', onHashChange);
    if (!window.location.hash) window.history.replaceState(null, '', '#/');
    return () => window.removeEventListener('hashchange', onHashChange);
  },
};

export const navItems: { path: string; label: string; route: RouteName; icon: string }[] = [
  { path: '/', label: 'Overview', route: 'dashboard', icon: 'home' },
  { path: '/review', label: 'Review', route: 'review', icon: 'layers' },
  { path: '/decks', label: 'Decks', route: 'decks', icon: 'stack' },
  { path: '/cards', label: 'Cards', route: 'cards', icon: 'cards' },
  { path: '/analytics', label: 'Analytics', route: 'analytics', icon: 'chart' },
  { path: '/import', label: 'Import', route: 'import', icon: 'upload' },
  { path: '/mff', label: 'MFF', route: 'mff', icon: 'school' },
  { path: '/export', label: 'Export', route: 'export', icon: 'archive' },
  { path: '/admin', label: 'Admin', route: 'admin', icon: 'settings' },
];
