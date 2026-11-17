<script lang="ts">
  type IconName =
    | 'home'
    | 'layers'
    | 'stack'
    | 'cards'
    | 'chart'
    | 'upload'
    | 'school'
    | 'archive'
    | 'settings'
    | 'search'
    | 'plus'
    | 'trash'
    | 'edit'
    | 'x'
    | 'chevron-right'
    | 'chevron-down'
    | 'arrow-right'
    | 'arrow-left'
    | 'check'
    | 'clock'
    | 'flame'
    | 'refresh'
    | 'download'
    | 'play'
    | 'file'
    | 'image'
    | 'alert'
    | 'logout'
    | 'menu'
    | 'book'
    | 'calendar'
    | 'spark'
    | 'external'
    | 'filter'
    | 'database'
    | 'shield'
    | 'copy'
    | 'history'
    | 'link'
    | 'calculator'
    | 'award'
    | 'pdf'
    | 'graduation'
    | 'tree';

  let {
    name,
    size = 18,
    strokeWidth = 1.7,
    class: className = '',
  }: {
    name: IconName;
    size?: number;
    strokeWidth?: number;
    class?: string;
  } = $props();

  const paths: Record<IconName, string[]> = {
    home: ['M3 10.7 12 3l9 7.7', 'M5.2 9.4V21h13.6V9.4', 'M9.2 21v-6.8h5.6V21'],
    layers: ['m12 3 9 5-9 5-9-5 9-5Z', 'm3 12 9 5 9-5', 'm3 16 9 5 9-5'],
    stack: ['M4 4h16v16H4z', 'M4 9h16', 'M9 9v11'],
    cards: [
      'M7.5 4.5h9A2.5 2.5 0 0 1 19 7v10a2.5 2.5 0 0 1-2.5 2.5h-9A2.5 2.5 0 0 1 5 17V7a2.5 2.5 0 0 1 2.5-2.5Z',
      'M8 9h8',
      'M8 13h6',
    ],
    chart: ['M4 20V10', 'M10 20V4', 'M16 20v-7', 'M22 20H2'],
    upload: ['M12 16V4', 'm7 9 5-5 5 5', 'M4 16v3.5A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5V16'],
    school: ['m3 10 9-6 9 6-9 6-9-6Z', 'M7 12.5V18c2.7 1.8 7.3 1.8 10 0v-5.5', 'M21 10v6'],
    archive: ['M3 6h18v4H3z', 'M5 10v10h14V10', 'M9.5 14h5'],
    settings: [
      'M12 15.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4Z',
      'M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06-2 3.46-.09-.02a1.7 1.7 0 0 0-1.79-.21l-.1.05a1.7 1.7 0 0 0-1 1.55V22h-4v-.13a1.7 1.7 0 0 0-1.06-1.56l-.1-.05a1.7 1.7 0 0 0-1.79.2l-.09.03-2-3.46.06-.06A1.7 1.7 0 0 0 4.6 15l-.04-.1a1.7 1.7 0 0 0-1.4-1.04H3v-4h.16A1.7 1.7 0 0 0 4.56 8.8l.04-.1a1.7 1.7 0 0 0-.34-1.87l-.06-.06 2-3.46.09.02a1.7 1.7 0 0 0 1.79.21l.1-.05a1.7 1.7 0 0 0 1-1.55V2h4v.13a1.7 1.7 0 0 0 1.06 1.56l.1.05a1.7 1.7 0 0 0 1.79-.2l.09-.03 2 3.46-.06.06a1.7 1.7 0 0 0-.34 1.87l.04.1a1.7 1.7 0 0 0 1.4 1.04H21v4h-.16A1.7 1.7 0 0 0 19.4 15Z',
    ],
    search: ['M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16Z', 'm21 21-4.2-4.2'],
    plus: ['M12 5v14', 'M5 12h14'],
    trash: ['M4 7h16', 'M9 3h6l1 4H8l1-4Z', 'M6 7l1 14h10l1-14', 'M10 11v6', 'M14 11v6'],
    edit: ['M4 20h4l11-11-4-4L4 16v4Z', 'm13.5 6.5 4 4'],
    x: ['M6 6l12 12', 'M18 6 6 18'],
    'chevron-right': ['m9 5 7 7-7 7'],
    'chevron-down': ['m5 9 7 7 7-7'],
    'arrow-right': ['M4 12h16', 'm14 6 6 6-6 6'],
    'arrow-left': ['M20 12H4', 'm10 6-6 6 6 6'],
    check: ['m5 12 4.5 4.5L19 7'],
    clock: ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z', 'M12 7v5l3 2'],
    flame: ['M12 22c4 0 6.5-2.6 6.5-6 0-4.2-4.1-6.2-4.1-10 0-1.8-.9-3.3-.9-3.3s-.6 4-3.2 6.1C7.8 10.6 5.5 12.2 5.5 16c0 3.4 2.5 6 6.5 6Z', 'M9.5 16.2c0 2.2 1.2 3.5 2.7 3.5s2.6-1.3 2.6-3c0-1.8-1.6-2.6-1.9-4.8-1.3 1.2-3.4 2-3.4 4.3Z'],
    refresh: ['M20 11a8 8 0 0 0-14.8-3.5L3 10', 'M3 5v5h5', 'M4 13a8 8 0 0 0 14.8 3.5L21 14', 'M21 19v-5h-5'],
    download: ['M12 4v12', 'm7 11 5 5 5-5', 'M4 20h16'],
    play: ['m9 6 9 6-9 6V6Z'],
    file: ['M6 3h8l5 5v13H6V3Z', 'M14 3v5h5', 'M9 13h6', 'M9 17h6'],
    image: ['M4 4h16v16H4z', 'M8.5 9a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z', 'm4 17 5-5 3.5 3.5L16 12l4 5'],
    alert: ['M12 3 2.7 20h18.6L12 3Z', 'M12 9v5', 'M12 17.5v.1'],
    logout: ['M10 4H5v16h5', 'M14 8l4 4-4 4', 'M8 12h10'],
    menu: ['M4 6h16', 'M4 12h16', 'M4 18h16'],
    book: ['M4 4h7a3 3 0 0 1 3 3v13a3 3 0 0 0-3-3H4V4Z', 'M20 4h-3a3 3 0 0 0-3 3v13a3 3 0 0 1 3-3h3V4Z'],
    calendar: ['M5 5h14v15H5z', 'M8 3v4', 'M16 3v4', 'M5 9h14', 'M8 13h2', 'M14 13h2', 'M8 17h2', 'M14 17h2'],
    spark: ['M12 3l1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z', 'M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z'],
    external: ['M14 4h6v6', 'M20 4 11 13', 'M18 14v5H5V6h5'],
    filter: ['M3 5h18', 'M6 12h12', 'M10 19h4'],
    database: ['M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3Z', 'M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6', 'M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6'],
    shield: ['M12 3 4.5 6v5.4c0 4.8 3.2 8 7.5 9.6 4.3-1.6 7.5-4.8 7.5-9.6V6L12 3Z', 'm9 12 2 2 4-4'],
    copy: ['M8 8h12v12H8V8Z', 'M4 16H3V3h13v1'],
    history: ['M3 12a9 9 0 1 0 2.6-6.4L3 8', 'M3 3v5h5', 'M12 7v5l3.5 2'],
    link: ['M10 13a5 5 0 0 0 7.1.1l2-2a5 5 0 0 0-7.1-7.1l-1.1 1.1', 'M14 11a5 5 0 0 0-7.1-.1l-2 2A5 5 0 0 0 12 20l1.1-1.1'],
    calculator: ['M6 3h12v18H6z', 'M9 7h6', 'M9 12h.01', 'M12 12h.01', 'M15 12h.01', 'M9 16h.01', 'M12 16h.01', 'M15 16h.01'],
    award: ['M12 15a6 6 0 1 0 0-12 6 6 0 0 0 0 12Z', 'm8.5 13.5-1 7.5 4.5-2.6 4.5 2.6-1-7.5'],
    pdf: ['M6 3h8l5 5v13H6V3Z', 'M14 3v5h5', 'M9 17v-4h1.2a1.4 1.4 0 0 1 0 2.8H9', 'M13.5 17v-4h1a2 2 0 0 1 0 4h-1'],
    graduation: ['m3 10 9-6 9 6-9 6-9-6Z', 'M7 12.5V18c2.7 1.8 7.3 1.8 10 0v-5.5', 'M21 10v6', 'M12 16v2'],
    tree: ['M12 3v5', 'M12 8 6 13v4', 'M12 8l6 5v4', 'M3 20h6', 'M15 20h6', 'M6 17v3', 'M18 17v3'],
  };
</script>

<svg
  width={size}
  height={size}
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width={strokeWidth}
  stroke-linecap="round"
  stroke-linejoin="round"
  aria-hidden="true"
  class={className}
>
  {#each paths[name] as path}
    <path d={path} />
  {/each}
</svg>
