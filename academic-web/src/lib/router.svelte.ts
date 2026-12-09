export type RouteName =
  | 'today'
  | 'ego'
  | 'weekly-review'
  | 'plan'
  | 'calendar'
  | 'time'
  | 'money'
  | 'money-transactions'
  | 'money-budgets'
  | 'money-subscriptions'
  | 'money-insights'
  | 'body'
  | 'body-measurements'
  | 'body-workouts'
  | 'body-nutrition'
  | 'mind'
  | 'mind-journal'
  | 'mind-reading'
  | 'mind-learning'
  | 'life'
  | 'life-contacts'
  | 'life-documents'
  | 'life-inventory'
  | 'life-maintenance'
  | 'dashboard'
  | 'study'
  | 'skills'
  | 'judo'
  | 'review'
  | 'decks'
  | 'cards'
  | 'analytics'
  | 'import'
  | 'mff'
  | 'export'
  | 'admin'
  | 'sources'
  | 'search'
  | 'not-found';

export interface Route {
  name: RouteName;
  path: string;
  query: URLSearchParams;
}

const ROUTES: Record<string, RouteName> = {
  '/': 'today',
  '/today': 'today',
  '/ego': 'ego',
  '/weekly-review': 'weekly-review',
  '/plan': 'plan',
  '/calendar': 'calendar',
  '/calendar/week': 'calendar',
  '/calendar/month': 'calendar',
  '/calendar/day': 'calendar',
  '/time': 'time',
  '/money': 'money',
  '/money/transactions': 'money-transactions',
  '/money/budgets': 'money-budgets',
  '/money/subscriptions': 'money-subscriptions',
  '/money/insights': 'money-insights',
  '/body': 'body',
  '/body/measurements': 'body-measurements',
  '/body/workouts': 'body-workouts',
  '/body/nutrition': 'body-nutrition',
  '/mind': 'mind',
  '/mind/journal': 'mind-journal',
  '/mind/reading': 'mind-reading',
  '/mind/learning': 'mind-learning',
  '/life': 'life',
  '/life/contacts': 'life-contacts',
  '/life/documents': 'life-documents',
  '/life/inventory': 'life-inventory',
  '/life/maintenance': 'life-maintenance',
  '/dashboard': 'dashboard',
  '/study': 'study',
  '/skills': 'skills',
  '/judo': 'judo',
  '/review': 'review',
  '/decks': 'decks',
  '/cards': 'cards',
  '/analytics': 'analytics',
  '/import': 'import',
  '/mff': 'mff',
  '/export': 'export',
  '/admin': 'admin',
  '/sources': 'sources',
  '/search': 'search',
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

export interface NavItem {
  path: string;
  label: string;
  route: RouteName;
  icon: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

/**
 * Life OS navigation (design/10 §10.17): Today · Plan · Time · Money · Body ·
 * Mind · Life · Study · System. Study and System keep the existing academic
 * views; Time and Money ship in Phases B/C, Body in Phase D, Mind in Phase E
 * and Life in Phase F. Czech labels are used where they read naturally.
 */
export const navGroups: NavGroup[] = [
  {
    label: 'Mentor',
    items: [{ path: '/ego', label: 'Ego Jinpachi', route: 'ego', icon: 'spark' }],
  },
  {
    label: 'Today',
    items: [
      { path: '/today', label: 'Today · Dnes', route: 'today', icon: 'spark' },
      { path: '/weekly-review', label: 'Týdenní review · Weekly', route: 'weekly-review', icon: 'calendar' },
    ],
  },
  { label: 'Plan', items: [{ path: '/plan', label: 'Plán', route: 'plan', icon: 'check' }] },
  {
    label: 'Time',
    items: [
      { path: '/time', label: 'Čas', route: 'time', icon: 'clock' },
      { path: '/calendar', label: 'Kalendář', route: 'calendar', icon: 'calendar' },
    ],
  },
  { label: 'Money', items: [{ path: '/money', label: 'Peníze', route: 'money', icon: 'calculator' }] },
  {
    label: 'Body',
    items: [
      { path: '/body', label: 'Tělo · Body', route: 'body', icon: 'flame' },
      { path: '/body/measurements', label: 'Měření', route: 'body-measurements', icon: 'chart' },
      { path: '/body/workouts', label: 'Tréninky', route: 'body-workouts', icon: 'award' },
      { path: '/body/nutrition', label: 'Výživa', route: 'body-nutrition', icon: 'layers' },
    ],
  },
  {
    label: 'Mind',
    items: [
      { path: '/mind', label: 'Mysl · Mind', route: 'mind', icon: 'book' },
      { path: '/mind/journal', label: 'Deník · Journal', route: 'mind-journal', icon: 'file' },
      { path: '/mind/reading', label: 'Čtení · Reading', route: 'mind-reading', icon: 'book' },
      { path: '/mind/learning', label: 'Učení · Learning', route: 'mind-learning', icon: 'graduation' },
    ],
  },
  {
    label: 'Life',
    items: [
      { path: '/life', label: 'Život · Life', route: 'life', icon: 'layers' },
      { path: '/life/contacts', label: 'Kontakty · Contacts', route: 'life-contacts', icon: 'history' },
      { path: '/life/documents', label: 'Doklady · Documents', route: 'life-documents', icon: 'file' },
      { path: '/life/inventory', label: 'Majetek · Inventory', route: 'life-inventory', icon: 'archive' },
      { path: '/life/maintenance', label: 'Údržba · Maintenance', route: 'life-maintenance', icon: 'clock' },
    ],
  },
  {
    label: 'Study',
    items: [
      { path: '/study', label: 'Studium', route: 'study', icon: 'graduation' },
      { path: '/review', label: 'Review', route: 'review', icon: 'layers' },
      { path: '/decks', label: 'Decks', route: 'decks', icon: 'stack' },
      { path: '/cards', label: 'Cards', route: 'cards', icon: 'cards' },
      { path: '/skills', label: 'Skills', route: 'skills', icon: 'tree' },
      { path: '/judo', label: 'Judo', route: 'judo', icon: 'flame' },
      { path: '/analytics', label: 'Analytics', route: 'analytics', icon: 'chart' },
      { path: '/mff', label: 'MFF', route: 'mff', icon: 'school' },
    ],
  },
  {
    label: 'System',
    items: [
      { path: '/import', label: 'Import', route: 'import', icon: 'upload' },
      { path: '/export', label: 'Export', route: 'export', icon: 'archive' },
      { path: '/search', label: 'Hledání · Search', route: 'search', icon: 'search' },
      { path: '/sources', label: 'Integrace · Sources', route: 'sources', icon: 'link' },
      { path: '/admin', label: 'Admin', route: 'admin', icon: 'settings' },
    ],
  },
];

/** Top-level destinations used by the mobile nav strip (one per group). */
export const navItems: NavItem[] = navGroups.map((group) => group.items[0]);
