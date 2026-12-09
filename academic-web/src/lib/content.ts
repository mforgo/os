import katex from 'katex';

const TOKEN_PREFIX = 'ACADEMIC_MATH_TOKEN_';
const ALLOWED_TAGS = new Set([
  'A',
  'B',
  'BLOCKQUOTE',
  'BR',
  'CODE',
  'DIV',
  'EM',
  'H1',
  'H2',
  'H3',
  'H4',
  'H5',
  'H6',
  'HR',
  'IFRAME',
  'I',
  'IFRAME',
  'IMG',
  'LI',
  'OL',
  'P',
  'PRE',
  'SOURCE',
  'S',
  'SMALL',
  'SPAN',
  'STRONG',
  'SUB',
  'SUP',
  'TABLE',
  'TBODY',
  'TD',
  'TFOOT',
  'TH',
  'THEAD',
  'TR',
  'U',
  'UL',
  'VIDEO',
  'AUDIO',
]);
const DROP_TAGS = new Set([
  'SCRIPT',
  'STYLE',
  'OBJECT',
  'EMBED',
  'FORM',
  'INPUT',
  'BUTTON',
  'LINK',
  'META',
  'SVG',
  'MATH',
  'TEMPLATE',
  'CANVAS',
]);

const MATH_PATTERN =
  /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$([^$\n]+?)\$/g;

export function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function decodeMathEntities(raw: string): string {
  const normalized = raw.replace(/<br\s*\/?>/gi, ' ');
  if (typeof document !== 'undefined') {
    const ta = document.createElement('textarea');
    ta.innerHTML = normalized;
    return ta.value;
  }
  return normalized
    .replace(/&nbsp;|&#160;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&#x27;/gi, "'")
    .replace(/&#(\d+);/g, (_, n) => {
      const code = Number(n);
      return Number.isFinite(code) ? String.fromCodePoint(code) : _;
    })
    .replace(/&#x([0-9a-f]+);/gi, (_, n) => {
      const code = Number.parseInt(n, 16);
      return Number.isFinite(code) ? String.fromCodePoint(code) : _;
    });
}

function katexHtml(expression: string, displayMode: boolean): string {
  const decoded = decodeMathEntities(expression).trim();
  try {
    return katex.renderToString(decoded, {
      displayMode,
      throwOnError: false,
      trust: false,
      strict: 'ignore',
      output: 'html',
    });
  } catch {
    return `<code>${escapeHtml(decoded)}</code>`;
  }
}

function safeLink(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value, window.location.origin);
    if (['http:', 'https:', 'mailto:'].includes(url.protocol)) return url.href;
  } catch {
    return null;
  }
  return null;
}

function safeEmbedUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value, window.location.origin);
    if (!['https:', 'http:'].includes(url.protocol)) return null;
    const host = url.hostname.replace(/^www\./, '').toLowerCase();
    // YouTube: accept watch, shorts, embed and youtu.be short links and
    // normalize them to the embed URL.
    if (host === 'youtube.com' || host === 'm.youtube.com') {
      if (url.pathname === '/watch') {
        const id = url.searchParams.get('v');
        return id ? `https://www.youtube.com/embed/${encodeURIComponent(id)}` : null;
      }
      if (url.pathname.startsWith('/embed/') || url.pathname.startsWith('/shorts/')) {
        const id = url.pathname.split('/')[2];
        return id ? `https://www.youtube.com/embed/${encodeURIComponent(id)}` : null;
      }
      return null;
    }
    if (host === 'youtu.be') {
      const id = url.pathname.replace(/^\//, '');
      return id ? `https://www.youtube.com/embed/${encodeURIComponent(id)}` : null;
    }
    if (host === 'youtube-nocookie.com' && url.pathname.startsWith('/embed/')) {
      return url.href;
    }
    if (host === 'player.vimeo.com' && url.pathname.startsWith('/video/')) {
      return url.href;
    }
  } catch {
    return null;
  }
  return null;
}

function isAllowedAttachmentSource(src: string | null): src is string {
  return !!src && (src.startsWith('/api/v1/attachments/') || src.startsWith('/attachments/'));
}

function sanitizeElement(root: HTMLElement): void {
  const elements = Array.from(root.querySelectorAll('*')).reverse();
  for (const element of elements) {
    if (DROP_TAGS.has(element.tagName)) {
      element.remove();
      continue;
    }
    if (!ALLOWED_TAGS.has(element.tagName)) {
      element.replaceWith(...Array.from(element.childNodes));
      continue;
    }

    const href = element.getAttribute('href');
    const src = element.getAttribute('src');
    for (const attribute of Array.from(element.attributes)) {
      element.removeAttribute(attribute.name);
    }

    if (element.tagName === 'A') {
      const url = safeLink(href);
      if (url) {
        element.setAttribute('href', url);
        element.setAttribute('target', '_blank');
        element.setAttribute('rel', 'noopener noreferrer');
      }
    }
    if (element.tagName === 'IFRAME') {
      const url = safeEmbedUrl(src);
      if (!url) {
        element.remove();
      } else {
        element.setAttribute('src', url);
        element.setAttribute('loading', 'lazy');
        element.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
        element.setAttribute(
          'allow',
          'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share',
        );
        element.setAttribute('allowfullscreen', '');
      }
    }
    if (element.tagName === 'IMG') {
      if (!isAllowedAttachmentSource(src)) {
        element.remove();
      } else {
        element.setAttribute('src', src);
        element.setAttribute('loading', 'lazy');
      }
    }
    if (element.tagName === 'SOURCE') {
      const parentTag = element.parentElement?.tagName;
      if ((parentTag !== 'VIDEO' && parentTag !== 'AUDIO') || !isAllowedAttachmentSource(src)) {
        element.remove();
      } else {
        element.setAttribute('src', src);
      }
    }
    if (element.tagName === 'VIDEO' || element.tagName === 'AUDIO') {
      const hasInlineSrc = isAllowedAttachmentSource(src);
      const hasSourceChild = Array.from(element.querySelectorAll('source')).some((sourceElement) =>
        isAllowedAttachmentSource(sourceElement.getAttribute('src')),
      );
      if (!hasInlineSrc && !hasSourceChild) {
        element.remove();
      } else {
        if (hasInlineSrc) {
          element.setAttribute('src', src);
        }
        element.setAttribute('controls', '');
        element.setAttribute('preload', 'metadata');
        if (element.tagName === 'VIDEO') {
          element.setAttribute('playsinline', '');
        }
      }
    }
  }
}

/**
 * Renders Anki fields as safe, styled HTML with KaTeX math.
 *
 * Raw card HTML is sanitized before trusted KaTeX output is substituted back
 * in, so a note cannot smuggle script/style/event-handler attributes through
 * either path.
 */
export function renderRichText(raw: string): string {
  if (!raw) return '';
  const math: { html: string }[] = [];
  const withTokens = raw.replace(
    MATH_PATTERN,
    (_match, display: string, displayBracket: string, inlineParen: string, inline: string) => {
      const expression = display ?? displayBracket ?? inlineParen ?? inline ?? '';
      const isDisplay = display !== undefined || displayBracket !== undefined;
      const token = `${TOKEN_PREFIX}${math.length}`;
      math.push({ html: katexHtml(expression, isDisplay) });
      return token;
    },
  );

  let html: string;
  if (typeof document === 'undefined') {
    html = escapeHtml(withTokens).replace(/\n/g, '<br>');
  } else if (!withTokens.includes('<')) {
    html = escapeHtml(withTokens).replace(/\n/g, '<br>');
  } else {
    const template = document.createElement('template');
    template.innerHTML = withTokens;
    sanitizeElement(template.content as unknown as HTMLElement);
    html = template.innerHTML;
  }

  return math.reduce(
    (result, entry, index) => result.replaceAll(`${TOKEN_PREFIX}${index}`, entry.html),
    html,
  );
}

export function isRichTextEmpty(raw: string): boolean {
  return raw.replace(/<[^>]*>/g, '').replace(/&nbsp;/g, ' ').trim().length === 0;
}
