<script lang="ts">
  import { onMount, tick } from 'svelte';
  import Icon from '../lib/components/Icon.svelte';
  import Modal from '../lib/components/Modal.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import RichText from '../lib/components/RichText.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { analyzeReviews, ratingLabel } from '../lib/analytics';
  import { api, errorMessage } from '../lib/api';
  import { renderRichText } from '../lib/content';
  import { FIELD_SEPARATOR, splitFields, tagsOf } from '../lib/flds';
  import { tagLabel, tagStyle } from '../lib/tags';
  import { formatDuration, formatPercent, plural } from '../lib/format';
  import { decks } from '../lib/stores/decks.svelte';
  import { router } from '../lib/router.svelte';
  import type { Card, CardTag } from '../lib/types';

  type Phase = 'setup' | 'loading' | 'review' | 'summary' | 'empty';
  type UndoEntry = {
    reviewId: number;
    cardId: number;
    index: number;
    rating: number;
    durationMs: number;
    revealMs?: number | null;
    rateMs?: number | null;
    confidence?: number | null;
  };

  let phase = $state<Phase>('setup');
  let deckId = $state<number | null>(null);
  let availableTags = $state<CardTag[]>([]);
  let selectedTags = $state<string[]>([]);
  let tagSearch = $state('');
  let tagMenuOpen = $state(false);
  let tagsLoading = $state(false);
  let tagError = $state('');
  let tagMenuRef = $state<HTMLDivElement | null>(null);
  let tagInputRef = $state<HTMLInputElement | null>(null);
  let tagLoadSeq = 0;
  let tagMatch = $state<'all' | 'any'>('all');
  let maxCards = $state(20);
  let easyDayFactor = $state(0.6);
  let cards = $state<Card[]>([]);
  let index = $state(0);
  let revealed = $state(false);
  let busy = $state(false);
  let error = $state('');
  let ratings = $state<number[]>([]);
  let startTime = $state(0);
  let cardStart = $state(0);
  let revealedAt = $state(0);
  let sessionId = $state('');
  let confidence = $state<number | null>(null);
  let clock = $state(Date.now());
  let undoStack = $state<UndoEntry[]>([]);
  let redoEntry = $state<UndoEntry | null>(null);
  let notice = $state('');
  let editorOpen = $state(false);
  let editFields = $state<string[]>([]);
  let editTags = $state('');
  let editorTagRef = $state<HTMLInputElement | null>(null);

  const current = $derived(cards[index] ?? null);
  const currentFields = $derived(current ? splitFields(current.flds) : []);
  const frontHtml = $derived(current ? renderRichText(currentFields[0] ?? '') : '');
  const backHtml = $derived(
    current ? renderRichText(currentFields.slice(1).join('\n\n<br>\n\n')) : '',
  );
  const elapsed = $derived(
    startTime ? Math.max(0, Math.floor((clock - startTime) / 1000)) : 0,
  );
  const answered = $derived(index);
  const total = $derived(cards.length);
  const progress = $derived(total ? (answered / total) * 100 : 0);
  const summary = $derived(
    analyzeReviews(
      ratings.map((rating, position) => ({
        id: position,
        card_id: position,
        review_time: Date.now(),
        delta_t: 0,
        rating,
        review_state: 0,
        duration_ms: 0,
        sibling_key: null,
      })),
      [],
      null,
    ),
  );

  const sessionStreak = $derived.by(() => {
    let good = 0;
    let bad = 0;
    for (let i = ratings.length - 1; i >= 0; i--) {
      const r = ratings[i];
      if (r >= 3) { if (bad > 0) break; good += 1; }
      else { if (good > 0) break; bad += 1; }
    }
    let bestGood = 0;
    let run = 0;
    for (const r of ratings) {
      if (r >= 3) { run += 1; if (run > bestGood) bestGood = run; }
      else run = 0;
    }
    return { good, bad, bestGood, last: ratings.slice(-8) };
  });
  const tagQuery = $derived(tagSearch.trim().toLowerCase());
  const filteredTags = $derived(
    availableTags.filter(
      (tag) =>
        !selectedTags.some((name) => name.toLowerCase() === tag.name.toLowerCase()) &&
        (!tagQuery || tag.name.toLowerCase().includes(tagQuery)),
    ),
  );
  const customTag = $derived(tagSearch.trim());
  const canAddCustomTag = $derived(
    customTag.length > 0 &&
      !availableTags.some((tag) => tag.name.toLowerCase() === customTag.toLowerCase()) &&
      !selectedTags.some((name) => name.toLowerCase() === customTag.toLowerCase()),
  );

  async function loadTagMenu(requestedDeck: number | null): Promise<void> {
    const loadId = ++tagLoadSeq;
    tagsLoading = true;
    tagError = '';
    try {
      const menu = await api.listCardTags(requestedDeck);
      if (loadId !== tagLoadSeq) return;
      availableTags = menu.tags;
      const available = new Set(menu.tags.map((tag) => tag.name.toLowerCase()));
      selectedTags = selectedTags.filter((name) => available.has(name.toLowerCase()));
    } catch (failure) {
      if (loadId !== tagLoadSeq) return;
      availableTags = [];
      tagError = errorMessage(failure);
    } finally {
      if (loadId === tagLoadSeq) tagsLoading = false;
    }
  }

  // Re-read the menu whenever the deck selection changes; tags are deck-scoped.
  $effect(() => {
    void loadTagMenu(deckId);
  });

  function toggleTag(name: string): void {
    const tag = name.trim();
    if (!tag) return;
    const existing = selectedTags.find((item) => item.toLowerCase() === tag.toLowerCase());
    selectedTags = existing
      ? selectedTags.filter((item) => item !== existing)
      : [...selectedTags, tag];
  }

  function addCustomTag(): void {
    if (!canAddCustomTag) return;
    toggleTag(customTag);
    tagSearch = '';
    tagMenuOpen = true;
    tagInputRef?.focus();
  }

  function onTagInputKeydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      tagMenuOpen = false;
      return;
    }
    if (event.key === 'Enter' || event.key === ',') {
      if (canAddCustomTag) {
        event.preventDefault();
        addCustomTag();
      } else if (filteredTags.length === 1 && event.key === 'Enter') {
        event.preventDefault();
        toggleTag(filteredTags[0].name);
        tagSearch = '';
      }
    }
    if (event.key === 'Backspace' && !tagSearch && selectedTags.length) {
      selectedTags = selectedTags.slice(0, -1);
    }
  }

  function closeTagMenu(event: MouseEvent): void {
    if (
      tagMenuOpen &&
      event.target instanceof Node &&
      tagMenuRef &&
      !tagMenuRef.contains(event.target)
    ) {
      tagMenuOpen = false;
    }
  }

  onMount(() => {
    // Deep links such as #/review?tags=csju-6-5 prefill the setup form.
    const linkedTags = router.current.query
      .getAll('tags')
      .flatMap((value) => value.split(','))
      .map((tag) => tag.trim())
      .filter(Boolean);
    if (linkedTags.length) selectedTags = linkedTags;
    const linkedMatch = router.current.query.get('tag_match');
    if (linkedMatch === 'all' || linkedMatch === 'any') tagMatch = linkedMatch;

    void decks.ensure();
    window.addEventListener('click', closeTagMenu);
    const timer = window.setInterval(() => {
      clock = Date.now();
    }, 1000);
    return () => {
      window.removeEventListener('click', closeTagMenu);
      window.clearInterval(timer);
    };
  });

  async function startSession(): Promise<void> {
    phase = 'loading';
    error = '';
    try {
      const created = await api.createSession({
        deck_id: deckId,
        max_cards: maxCards,
        easy_day_factor: easyDayFactor,
        cooldown_seconds: 0,
        tags: selectedTags.length ? selectedTags : undefined,
        tagMatch,
      });
      if (created.queue.length === 0) {
        phase = 'empty';
        return;
      }
      const hydrated = await Promise.all(created.queue.map((item) => api.getCard(item.id)));
      cards = hydrated;
      index = 0;
      ratings = [];
      undoStack = [];
      redoEntry = null;
      notice = '';
      editorOpen = false;
      revealed = false;
      startTime = Date.now();
      clock = startTime;
      cardStart = Date.now();
      revealedAt = 0;
      sessionId = (globalThis.crypto?.randomUUID?.() ?? `s-${Date.now()}-${Math.random().toString(36).slice(2)}`);
      phase = 'review';
    } catch (failure) {
      error = errorMessage(failure);
      phase = 'setup';
    }
  }

  async function rate(rating: number): Promise<void> {
    if (!current || busy || !revealed) return;
    busy = true;
    error = '';
    const now = Date.now();
    const durationMs = Math.max(0, now - cardStart);
    const revealMs = revealedAt > 0 ? Math.max(0, revealedAt - cardStart) : durationMs;
    const rateMs = revealedAt > 0 ? Math.max(0, now - revealedAt) : 0;
    try {
      const result = await api.submitReview(current.id, rating, durationMs, {
        revealMs,
        rateMs,
        sessionPos: index,
        sessionId,
        confidence: confidence ?? undefined,
      });
      if (result.review_id) {
        undoStack = [
          ...undoStack,
          {
            reviewId: result.review_id,
            cardId: current.id,
            index,
            rating,
            durationMs,
            revealMs,
            rateMs,
            confidence,
          },
        ];
      }
      redoEntry = null;
      ratings = [...ratings, rating];
      revealed = false;
      revealedAt = 0;
      confidence = null;
      if (index + 1 >= cards.length) {
        clock = Date.now();
        phase = 'summary';
      } else {
        index += 1;
        cardStart = Date.now();
      }
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = false;
    }
  }

  async function undoLastRating(): Promise<void> {
    const entry = undoStack.at(-1);
    if (!entry || busy || editorOpen) return;
    busy = true;
    error = '';
    try {
      const result = await api.undoReview(entry.reviewId);
      undoStack = undoStack.slice(0, -1);
      ratings = ratings.slice(0, -1);
      const position = cards.findIndex((card) => card.id === entry.cardId);
      if (position >= 0) {
        cards = cards.map((card, i) => (i === position ? result.card : card));
      } else {
        const next = [...cards];
        next.splice(Math.min(entry.index, next.length), 0, result.card);
        cards = next;
      }
      index = Math.min(entry.index, Math.max(0, cards.length - 1));
      phase = 'review';
      revealed = false;
      revealedAt = 0;
      confidence = null;
      cardStart = Date.now();
      redoEntry = entry;
      notice = `Undone: ${ratingLabel(entry.rating).toLowerCase()} on card ${entry.cardId} — it is back in the queue.`;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = false;
    }
  }

  async function redoRating(): Promise<void> {
    const entry = redoEntry;
    if (!entry || busy || editorOpen) return;
    busy = true;
    error = '';
    try {
      const result = await api.submitReview(entry.cardId, entry.rating, entry.durationMs, {
        revealMs: entry.revealMs ?? undefined,
        rateMs: entry.rateMs ?? undefined,
        sessionPos: entry.index,
        sessionId,
        confidence: entry.confidence ?? undefined,
      });
      if (result.review_id) {
        undoStack = [...undoStack, { ...entry, reviewId: result.review_id }];
      }
      ratings = [...ratings, entry.rating];
      redoEntry = null;
      notice = `Re-applied ${ratingLabel(entry.rating).toLowerCase()} on card ${entry.cardId}.`;
      if (index + 1 >= cards.length) {
        clock = Date.now();
        phase = 'summary';
      } else {
        index += 1;
        cardStart = Date.now();
      }
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = false;
    }
  }

  function openEditor(focusTags = false): void {
    if (!current) return;
    editFields = [...splitFields(current.flds)];
    editTags = tagsOf(current).join(' ');
    notice = '';
    redoEntry = null;
    editorOpen = true;
    if (focusTags) void tick().then(() => editorTagRef?.focus());
  }

  function toggleEditTag(tag: string): void {
    const names = editTags.split(/\s+/).filter(Boolean);
    editTags = names.includes(tag)
      ? names.filter((name) => name !== tag).join(' ')
      : [...names, tag].join(' ');
  }

  async function saveEditor(): Promise<void> {
    if (!current || busy) return;
    const fields = editFields.map((field) => field.trim());
    if (!fields[0]) {
      error = 'The front of the card cannot be empty.';
      return;
    }
    busy = true;
    error = '';
    try {
      const updated = await api.updateCard(current.id, {
        flds: fields.join(FIELD_SEPARATOR),
        sfld: fields[0],
        tags: editTags.trim().split(/\s+/).filter(Boolean).join(' '),
      });
      cards = cards.map((card) =>
        card.note_id === updated.note_id
          ? { ...card, flds: updated.flds, sfld: updated.sfld, tags: updated.tags }
          : card,
      );
      editorOpen = false;
      notice = `Card ${updated.id} updated for the whole note.`;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = false;
    }
  }

  function reveal(): void {
    if (!busy) {
      revealed = true;
      revealedAt = Date.now();
      confidence = null;
    }
  }

  function onkeydown(event: KeyboardEvent): void {
    if (editorOpen) return;
    if (event.key === 'Escape' && tagMenuOpen) {
      tagMenuOpen = false;
      return;
    }
    const target = event.target;
    if (
      target instanceof HTMLInputElement ||
      target instanceof HTMLTextAreaElement ||
      target instanceof HTMLSelectElement
    ) {
      return;
    }
    if (phase !== 'review' && phase !== 'summary') return;
    if (event.key.toLowerCase() === 'u' && undoStack.length > 0) {
      event.preventDefault();
      void undoLastRating();
      return;
    }
    if (event.key.toLowerCase() === 'r' && redoEntry) {
      event.preventDefault();
      void redoRating();
      return;
    }
    if (phase !== 'review') return;
    if (!revealed && (event.code === 'Space' || event.key === 'Enter')) {
      event.preventDefault();
      reveal();
      return;
    }
    if (revealed && ['1', '2', '3', '4'].includes(event.key)) {
      event.preventDefault();
      void rate(Number(event.key));
    }
  }

  function reset(): void {
    phase = 'setup';
    cards = [];
    index = 0;
    ratings = [];
    undoStack = [];
    redoEntry = null;
    notice = '';
    editorOpen = false;
    revealed = false;
    error = '';
  }
</script>

<svelte:window onkeydown={onkeydown} />

<PageHeader
  eyebrow="Focused practice"
  title={phase === 'review' ? 'In session.' : phase === 'summary' ? 'Session complete.' : 'Review.'}
  lede={phase === 'review'
    ? 'One card at a time. Answer honestly, then let the schedule do the rest.'
    : 'Build a calm, bounded session from your deck. Your rating updates the FSRS state immediately.'}
>
  {#if phase === 'review'}
    <span class="chip mono"><Icon name="clock" size={13} /> {formatDuration(elapsed * 1000)}</span>
    {#if undoStack.length > 0}
      <button class="btn btn-secondary btn-sm" type="button" onclick={undoLastRating} disabled={busy} title="Undo the rating you just gave (U)">
        <Icon name="history" size={14} /> Undo rating
      </button>
    {/if}
    <button class="btn btn-secondary" type="button" onclick={reset}>End session</button>
  {:else if phase === 'summary'}
    {#if undoStack.length > 0}
      <button class="btn btn-secondary btn-sm" type="button" onclick={undoLastRating} disabled={busy} title="Undo the last rating (U)">
        <Icon name="history" size={14} /> Undo last rating
      </button>
    {/if}
    <button class="btn btn-secondary" type="button" onclick={reset}>New session</button>
    <a class="btn btn-primary" href="#/">Back to overview</a>
  {/if}
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
  </div>
{/if}

{#if notice && (phase === 'review' || phase === 'summary')}
  <div class="alert alert-success" role="status" style="margin-bottom:1rem">
    <Icon name="check" size={17} />
    <span>{notice}</span>
    {#if redoEntry}
      <button class="btn btn-secondary btn-sm" type="button" onclick={redoRating} disabled={busy} title="Re-apply the rating you just undid">
        <Icon name="refresh" size={13} /> Redo rating
      </button>
    {/if}
    <button class="icon-btn" type="button" onclick={() => { notice = ''; redoEntry = null; }} aria-label="Dismiss message">
      <Icon name="x" size={14} />
    </button>
  </div>
{/if}

<Modal
  open={editorOpen}
  title="Edit card"
  subtitle="Fields and tags live on the note — every card made from it sees the change."
  onclose={() => (editorOpen = false)}
  wide
>
  <div class="editor-fields">
    {#each editFields.keys() as position}
      <label class="label">
        {position === 0 ? 'Front' : `Field ${position + 1}`}
        <textarea
          class="textarea"
          rows={position === 0 ? 4 : 6}
          bind:value={editFields[position]}
        ></textarea>
      </label>
    {/each}
  </div>
  <label class="label" style="margin-top:1rem">
    Tags
    <input class="input" bind:this={editorTagRef} bind:value={editTags} placeholder="space-separated tags" />
  </label>
  {#if availableTags.length > 0}
    <div class="editor-tag-menu" aria-label="Existing tags">
      {#each availableTags.slice(0, 24) as tag}
        <button
          class="badge tag-colored editor-tag"
          type="button"
          style={tagStyle(tag.name)}
          onclick={() => toggleEditTag(tag.name)}
        >
          {tagLabel(tag.name)}
        </button>
      {/each}
    </div>
  {/if}
  {#snippet footer()}
    <button class="btn btn-secondary" type="button" onclick={() => (editorOpen = false)}>Cancel</button>
    <button class="btn btn-primary" type="button" onclick={saveEditor} disabled={busy}>Save card</button>
  {/snippet}
</Modal>

{#if phase === 'setup' || phase === 'loading'}
  <div class="setup-grid">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Session setup</div>
          <h2 style="margin-top:.3rem">Set the bounds.</h2>
        </div>
      </div>
      <div class="panel-body stack">
        <label class="field">
          <span class="label">Deck</span>
          <select class="select" bind:value={deckId}>
            <option value={null}>All decks</option>
            {#each decks.decks as deck (deck.id)}
              <option value={deck.id}>{deck.name}</option>
            {/each}
          </select>
          <span class="hint">Leave on all decks for a mixed, interleaved session.</span>
        </label>

        <div class="field tag-field">
          <span class="label">Topic tags (optional)</span>
          <div class="tag-selector" bind:this={tagMenuRef}>
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <!-- svelte-ignore a11y_no_static_element_interactions -->
            <div class="input tag-combobox" class:open={tagMenuOpen} onclick={() => { tagMenuOpen = true; tagInputRef?.focus(); }}>
              {#each selectedTags as tag (tag)}
                <button
                  class="chip selected-tag tag-colored"
                  type="button"
                  style={tagStyle(tag)}
                  aria-label={`Remove ${tag}`}
                  onclick={(e) => { e.stopPropagation(); toggleTag(tag); }}
                >
                  {tagLabel(tag)}
                  <Icon name="x" size={12} />
                </button>
              {/each}
              <input
                bind:this={tagInputRef}
                class="tag-input"
                bind:value={tagSearch}
                placeholder={selectedTags.length ? 'Add tag…' : 'Search or type tags…'}
                aria-label="Search or add tags"
                onfocus={() => (tagMenuOpen = true)}
                onkeydown={onTagInputKeydown}
              />
              <Icon name="chevron-down" size={15} />
            </div>

            {#if tagMenuOpen}
              <div class="tag-popover">
                <div class="tag-options">
                  {#if tagsLoading}
                    <p class="tag-empty"><Spinner size={14} /> Loading tags…</p>
                  {:else if tagError}
                    <p class="tag-empty tag-error">{tagError}</p>
                  {:else if filteredTags.length === 0 && !canAddCustomTag}
                    <p class="tag-empty">No matching tags. Type and press Enter to add.</p>
                  {/if}

                  {#each filteredTags as tag (tag.name)}
                    <button class="tag-option" type="button" onclick={() => { toggleTag(tag.name); tagSearch = ''; tagInputRef?.focus(); }}>
                      <span class="tag-name" style={tagStyle(tag.name)}>{tagLabel(tag.name)}</span>
                      <span class="badge">{tag.card_count}</span>
                    </button>
                  {/each}

                  {#if canAddCustomTag}
                    <button class="tag-option add-option" type="button" onclick={addCustomTag}>
                      <span><Icon name="plus" size={13} /> Add “{customTag}”</span>
                    </button>
                  {/if}
                </div>
              </div>
            {/if}
          </div>

          <span class="hint">
            Click once, type to search, Enter/comma to add. Backspace removes last tag. “All listed tags” requires every selection; blank means all cards in deck.
          </span>
        </div>

        <label class="field">
          <span class="label">Tag match</span>
          <select class="select" bind:value={tagMatch}>
            <option value="all">All listed tags</option>
            <option value="any">Any listed tag</option>
          </select>
        </label>

        <div class="form-grid">
          <label class="field">
            <span class="label">Cards in session</span>
            <input class="input" type="number" min="1" max="500" bind:value={maxCards} />
          </label>
          <label class="field">
            <span class="label">New-card share</span>
            <select class="select" bind:value={easyDayFactor}>
              <option value={0}>No new cards</option>
              <option value={0.25}>A quarter</option>
              <option value={0.5}>Half</option>
              <option value={0.6}>Balanced</option>
              <option value={1}>No limit</option>
            </select>
          </label>
        </div>

        <div class="rewrite-shortcut">
          <button class="btn btn-sm btn-ghost" type="button" onclick={() => { if (!selectedTags.includes('needs-rewrite')) selectedTags = [...selectedTags, 'needs-rewrite']; }}>
            <Icon name="edit" size={13} /> Include needs-rewrite
          </button>
          <a class="btn btn-sm btn-ghost" href="#/cards?tag=needs-rewrite"><Icon name="cards" size={13} /> Manage rewrites</a>
        </div>

        <div class="session-estimate">
          <span class="estimate-icon"><Icon name="clock" size={18} /></span>
          <div>
            <strong>About {formatDuration(Math.max(1, maxCards) * 28_000)}</strong>
            <p>Estimated at a relaxed 28 seconds per card, including thinking time.</p>
          </div>
        </div>

        <button class="btn btn-primary btn-lg" type="button" onclick={startSession} disabled={phase === 'loading'}>
          {#if phase === 'loading'}
            <Spinner size={15} />
            Building queue…
          {:else}
            Build session
            <Icon name="arrow-right" size={16} />
          {/if}
        </button>
      </div>
    </div>

    <aside class="ritual-panel">
      <div class="eyebrow" style="color:#c8d0cb">The ritual</div>
      <h2>Recall first.<br /><em>Reveal second.</em></h2>
      <ol>
        <li>
          <span>01</span>
          <p>Read the prompt and answer aloud or in your head before touching the card.</p>
        </li>
        <li>
          <span>02</span>
          <p>Reveal the answer and compare it with what you actually remembered.</p>
        </li>
        <li>
          <span>03</span>
          <p>Rate the recall, not the difficulty. Honest ratings make the schedule useful.</p>
        </li>
      </ol>
      <div class="ritual-note">
        <Icon name="spark" size={16} />
        Keyboard: <span class="mono">Space</span> reveal, <span class="mono">1–4</span> rate, <span class="mono">U</span> undo.
      </div>
    </aside>
  </div>
{:else if phase === 'empty'}
  <div class="panel">
    <div class="empty-state">
      <span class="empty-icon"><Icon name="check" size={24} /></span>
      <h3>The queue is clear.</h3>
      <p>
        There are no cards available for this selection. Try another deck, import new material, or
        come back later.
      </p>
      <div class="row">
        <button class="btn btn-secondary" type="button" onclick={reset}>Change session</button>
        <a class="btn btn-primary" href="#/import">Import cards</a>
      </div>
    </div>
  </div>
{:else if phase === 'review' && current}
  <div class="review-stage">
    <div class="review-meta">
      <div class="review-progress">
        <span class="progress-track review-track">
          <span class="progress-fill review-fill" style={`width:${progress}%`}></span>
        </span>
        <span class="mono muted">{index + 1} / {total}</span>
      </div>
      <div class="review-meta-right">
        {#if sessionStreak.good > 0}
          <span class="chip streak-chip good" title="Current correct streak">🔥 {sessionStreak.good} streak</span>
        {:else if sessionStreak.bad > 0}
          <span class="chip streak-chip bad" title="Current missed streak">Reset streak: {sessionStreak.bad} miss</span>
        {/if}
        <span class="chip">{current.deck_name ?? 'Unfiled'}</span>
      </div>
    </div>
    <div class="review-shortcuts" aria-label="Keyboard shortcuts">
      <span><span class="kbd">Space</span> reveal</span>
      <span><span class="kbd">1</span>–<span class="kbd">4</span> rate</span>
      <span><span class="kbd">U</span> undo</span>
      {#if redoEntry}<span><span class="kbd">R</span> redo</span>{/if}
    </div>

    {#if sessionStreak.last.length > 0}
      <div class="session-pips" aria-label="Recent ratings">
        {#each sessionStreak.last as r}
          <span class="pip rating-{r}" title={ratingLabel(r)}>{r >= 3 ? '✓' : '✕'}</span>
        {/each}
      </div>
    {/if}

    <article class="review-card">
      <div class="card-topline">
        <span class="mono">Card {current.id}</span>
        {#if tagsOf(current).length}
          <span class="card-tags">
            {#each tagsOf(current).slice(0, 3) as tag}
              <span class="badge tag-colored" style={tagStyle(tag)}>{tagLabel(tag)}</span>
            {/each}
          </span>
        {/if}
        <span class="card-tools">
          <button class="btn btn-secondary btn-sm" type="button" onclick={() => openEditor(true)} title="Add or remove tags on this note">
            <Icon name="plus" size={13} /> Tag
          </button>
          <button class="btn btn-secondary btn-sm" type="button" onclick={() => openEditor()} title="Edit the fields of this note">
            <Icon name="edit" size={13} /> Edit
          </button>
        </span>
      </div>

      <div class="prompt">
        <div class="eyebrow" style="margin-bottom:1rem">Prompt</div>
        <RichText html={frontHtml} class="card-copy" />
      </div>

      {#if revealed}
        <div class="answer">
          <div class="eyebrow" style="margin-bottom:1rem">Answer</div>
          {#if backHtml}
            <RichText html={backHtml} class="card-copy answer-copy" />
          {:else}
            <p class="muted italic">This card has only one field. Trust your recall.</p>
          {/if}
        </div>

        <div class="rating-block">
          <div class="rating-heading">
            <span>How did that feel?</span>
            <span class="hint">Your rating schedules the next review.</span>
          </div>
          <div class="confidence-row" aria-label="Confidence before rating">
            <span class="confidence-label">Confidence:</span>
            <button class="confidence-btn" class:active={confidence === 1} type="button" onclick={() => confidence = confidence === 1 ? null : 1}>Guess</button>
            <button class="confidence-btn" class:active={confidence === 2} type="button" onclick={() => confidence = confidence === 2 ? null : 2}>Unsure</button>
            <button class="confidence-btn" class:active={confidence === 3} type="button" onclick={() => confidence = confidence === 3 ? null : 3}>Sure</button>
            <span class="hint confidence-hint">optional</span>
          </div>
          <div class="rating-grid">
            <button class="rating-btn rating-again" type="button" onclick={() => rate(1)} disabled={busy}>
              <span class="rating-key">1</span>
              <strong>Again</strong>
              <span>Missed it</span>
            </button>
            <button class="rating-btn rating-hard" type="button" onclick={() => rate(2)} disabled={busy}>
              <span class="rating-key">2</span>
              <strong>Hard</strong>
              <span>Struggled</span>
            </button>
            <button class="rating-btn rating-good" type="button" onclick={() => rate(3)} disabled={busy}>
              <span class="rating-key">3</span>
              <strong>Good</strong>
              <span>Recalled it</span>
            </button>
            <button class="rating-btn rating-easy" type="button" onclick={() => rate(4)} disabled={busy}>
              <span class="rating-key">4</span>
              <strong>Easy</strong>
              <span>Immediate</span>
            </button>
          </div>
        </div>
      {:else}
        <div class="reveal-block">
          <button class="btn btn-primary btn-lg reveal-btn" type="button" onclick={reveal}>
            Show answer
            <span class="kbd">Space</span>
          </button>
        </div>
      {/if}
    </article>
  </div>
{:else if phase === 'summary'}
  <div class="summary-grid">
    <div class="panel summary-main">
      <div class="summary-mark"><Icon name="check" size={30} /></div>
      <div class="eyebrow" style="justify-content:center">Session logged</div>
      <h2>{plural(ratings.length, 'card')} reviewed.</h2>
      <p class="muted">
        You spent {formatDuration(elapsed * 1000)} with the material and kept a
        {formatPercent(summary.retention)} recall rate.
      </p>
      <div class="summary-stats">
        <div><strong>{ratings.length}</strong><span>reviews</span></div>
        <div><strong>{formatDuration(elapsed * 1000)}</strong><span>session</span></div>
        <div><strong>{sessionStreak.bestGood}</strong><span>best streak</span></div>
        <div><strong>{summary.streak}d</strong><span>day streak</span></div>
      </div>
      <div class="summary-actions">
        <button class="btn btn-secondary" type="button" onclick={reset}>Another session</button>
        <a class="btn btn-primary" href="#/">Return to overview</a>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Breakdown</div>
          <h2 style="margin-top:.3rem">How you rated</h2>
        </div>
      </div>
      <div class="panel-body">
        {#each [1, 2, 3, 4] as rating}
          <div class="rating-result">
            <span class="rating-stamp rating-{rating}">{rating}</span>
            <span>{ratingLabel(rating)}</span>
            <span class="mini-track">
              <span
                class="mini-fill"
                style={`width:${ratings.length ? ((summary.ratings[rating as 1 | 2 | 3 | 4] ?? 0) / ratings.length) * 100 : 0}%`}
              ></span>
            </span>
            <strong class="mono">{summary.ratings[rating as 1 | 2 | 3 | 4] ?? 0}</strong>
          </div>
        {/each}
      </div>
    </div>
  </div>
{/if}

<style>
  .setup-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.15fr) minmax(18rem, 0.85fr);
    gap: 1rem;
    align-items: stretch;
  }

  .tag-selector {
    position: relative;
  }

  .tag-combobox {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.35rem;
    min-height: 2.7rem;
    padding: 0.35rem 0.55rem;
    cursor: text;
  }
  .tag-combobox.open { border-color: rgb(var(--accent) / 0.45); box-shadow: 0 0 0 3px rgb(var(--accent) / 0.08); }
  .tag-input {
    flex: 1 1 7rem;
    min-width: 4rem;
    border: 0;
    outline: none;
    background: transparent;
    color: rgb(var(--ink));
    font: inherit;
    font-size: 0.82rem;
    padding: 0.2rem 0;
  }
  .tag-input::placeholder { color: rgb(var(--muted)); }
  .selected-tag { cursor: pointer; padding: 0.12rem 0.45rem; font-size: 0.72rem; }

  .tag-popover {
    position: absolute;
    z-index: 20;
    top: calc(100% + 0.35rem);
    left: 0;
    right: 0;
    padding: 0.5rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.8rem;
    background: rgb(var(--surface));
    box-shadow: 0 14px 38px rgb(23 31 27 / 0.16);
  }

  .tag-options {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    max-height: 14rem;
    margin-top: 0.45rem;
    overflow-y: auto;
  }

  .tag-option {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    width: 100%;
    padding: 0.4rem 0.5rem;
    border: 0;
    border-radius: 0.5rem;
    color: rgb(var(--ink));
    background: transparent;
    font-size: 0.78rem;
    text-align: left;
    cursor: pointer;
  }

  .tag-option:hover {
    background: rgb(var(--line) / 0.35);
  }

  .add-option {
    color: rgb(var(--accent));
  }

  .add-option span {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .tag-empty {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    margin: 0;
    padding: 0.45rem 0.5rem;
    color: rgb(var(--muted));
    font-size: 0.75rem;
  }

  .tag-error {
    color: rgb(var(--rose));
  }

  .tag-combobox .selected-tag { margin: 0; }

  .ritual-panel {
    display: flex;
    flex-direction: column;
    padding: 1.6rem;
    border-radius: 1.1rem;
    color: #f4f0e8;
    background:
      radial-gradient(circle at 90% 5%, rgba(190, 91, 54, 0.35), transparent 18rem),
      linear-gradient(155deg, #2a3a33, #1d2823);
  }

  .ritual-panel h2 {
    margin: 0.75rem 0 1.4rem;
    font-size: 2rem;
    font-weight: 430;
  }

  .ritual-panel h2 em {
    color: #e3a17d;
  }

  .ritual-panel ol {
    display: flex;
    flex-direction: column;
    gap: 1rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .ritual-panel li {
    display: flex;
    gap: 0.85rem;
  }

  .ritual-panel li > span {
    color: #c97a55;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.62rem;
  }

  .ritual-panel li p {
    color: #bdc7c1;
    font-size: 0.8rem;
    line-height: 1.5;
  }

  .ritual-note {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem;
    margin-top: auto;
    padding-top: 1.4rem;
    color: #aab4ae;
    font-size: 0.68rem;
  }

  .ritual-note .mono {
    padding: 0.1rem 0.3rem;
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 0.25rem;
    color: #f4f0e8;
    font-size: 0.6rem;
  }

  .rewrite-shortcut { display:flex; gap:.5rem; flex-wrap:wrap; margin-bottom:.25rem; }
  .session-estimate {
    display: flex;
    gap: 0.8rem;
    padding: 0.85rem;
    border: 1px solid rgb(var(--line) / 0.8);
    border-radius: 0.7rem;
    background: #fbf7ef;
  }

  .estimate-icon {
    display: grid;
    flex: 0 0 auto;
    place-items: center;
    width: 2.2rem;
    height: 2.2rem;
    border-radius: 50%;
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft));
  }

  .session-estimate strong {
    font-size: 0.82rem;
  }

  .session-estimate p {
    margin-top: 0.15rem;
    color: rgb(var(--muted));
    font-size: 0.69rem;
  }

  .review-stage {
    width: min(860px, 100%);
    margin: 0 auto;
  }

  .review-meta {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.6rem;
  }

  .review-meta-right { display:flex; align-items:center; gap:.5rem; flex-wrap:wrap; justify-content:flex-end; }
  .review-shortcuts {
    display: flex;
    flex-wrap: wrap;
    gap: 0.9rem;
    margin: -0.15rem 0 0.8rem;
    font-size: 0.72rem;
    color: rgb(var(--muted));
  }
  .review-shortcuts > span { display: inline-flex; align-items: center; gap: 0.3rem; }
  .streak-chip.good { background: rgb(var(--sage) / .14); color: #3f6b54; border:1px solid rgb(var(--sage) / .25); font-weight:600; }
  .streak-chip.bad { background: rgb(var(--rose) / .1); color: rgb(var(--rose)); border:1px solid rgb(var(--rose) / .2); }
  .session-pips { display:flex; gap:.35rem; margin-bottom:.85rem; flex-wrap:wrap; }
  .pip { width:1.45rem; height:1.45rem; display:grid; place-items:center; border-radius:999px; font-size:.62rem; font-weight:700; color:#fff; }
  .pip.rating-1 { background: rgb(var(--rose) / .85); }
  .pip.rating-2 { background: rgb(var(--amber) / .9); }
  .pip.rating-3 { background: rgb(var(--sage) / .85); }
  .pip.rating-4 { background: #3f6b54; }

  .review-progress {
    display: flex;
    flex: 1;
    align-items: center;
    gap: 0.75rem;
  }

  .review-track {
    flex: 1;
    height: 0.3rem;
  }

  .review-fill {
    background: rgb(var(--accent));
    transition: width 280ms ease;
  }

  .review-progress .mono {
    font-size: 0.58rem;
  }

  .review-card {
    padding: clamp(1.4rem, 4vw, 2.8rem);
    border: 1px solid rgb(var(--line));
    border-radius: 1.2rem;
    background:
      linear-gradient(90deg, transparent 0, transparent 2.65rem, rgba(190, 91, 54, 0.13) 2.65rem, rgba(190, 91, 54, 0.13) 2.7rem, transparent 2.7rem),
      repeating-linear-gradient(0deg, transparent 0, transparent 2.35rem, rgba(81, 108, 88, 0.06) 2.35rem, rgba(81, 108, 88, 0.06) calc(2.35rem + 1px)),
      rgb(var(--surface));
    box-shadow: var(--shadow-md);
  }

  .card-topline {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 2.2rem;
    padding-left: 1.3rem;
    color: rgb(var(--muted));
  }

  .card-topline .mono {
    font-size: 0.56rem;
    letter-spacing: 0.07em;
    text-transform: uppercase;
  }

  .card-tags {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 0.3rem;
  }

  .card-tools {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-left: auto;
  }

  .editor-fields {
    display: grid;
    gap: 0.9rem;
  }

  .editor-tag-menu {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-top: 0.7rem;
  }

  .editor-tag {
    cursor: pointer;
    border: 1px solid transparent;
  }

  .editor-tag:hover {
    border-color: rgb(var(--ink) / 0.25);
  }

  .prompt,
  .answer {
    padding-left: 1.3rem;
  }

  .card-copy {
    max-width: 44rem;
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: clamp(1.5rem, 3vw, 2.25rem);
    letter-spacing: -0.015em;
    line-height: 1.25;
  }

  .answer {
    margin-top: 2.2rem;
    padding-top: 1.8rem;
    border-top: 1px dashed rgb(var(--line));
  }

  .answer-copy {
    font-size: clamp(1.05rem, 2vw, 1.4rem);
    line-height: 1.5;
  }

  .reveal-block {
    display: flex;
    justify-content: center;
    margin-top: 2.5rem;
    padding-top: 1.6rem;
    border-top: 1px dashed rgb(var(--line));
  }

  .reveal-btn {
    min-width: 13rem;
    justify-content: space-between;
  }

  .kbd {
    padding: 0.12rem 0.35rem;
    border: 1px solid rgba(255, 255, 255, 0.24);
    border-radius: 0.28rem;
    color: rgba(255, 255, 255, 0.7);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.56rem;
  }

  .rating-block {
    margin-top: 2rem;
    padding-top: 1.6rem;
    border-top: 1px solid rgb(var(--line) / 0.7);
  }

  .rating-heading {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.75rem;
    font-size: 0.82rem;
    font-weight: 600;
  }

  .confidence-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    margin-bottom: 0.75rem;
    flex-wrap: wrap;
  }
  .confidence-label { font-size: 0.68rem; color: rgb(var(--muted)); font-family: 'IBM Plex Mono', monospace; text-transform: uppercase; letter-spacing: .04em; }
  .confidence-btn {
    padding: 0.22rem 0.55rem; border: 1px solid rgb(var(--line)); border-radius: 999px;
    background: #fffdf8; color: rgb(var(--muted)); font-size: 0.66rem; cursor: pointer;
  }
  .confidence-btn:hover { color: rgb(var(--ink)); border-color: rgb(var(--ink) / 0.25); }
  .confidence-btn.active { background: rgb(var(--ink)); color: rgb(var(--paper)); border-color: rgb(var(--ink)); }
  .confidence-hint { font-size: 0.6rem; }

  .rating-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.55rem;
  }

  .rating-btn {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    padding: 0.8rem 0.75rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.65rem;
    text-align: left;
    background: #fffdf8;
    transition:
      transform 150ms ease,
      border-color 150ms ease,
      background 150ms ease;
  }

  .rating-btn:hover:not(:disabled) {
    transform: translateY(-2px);
  }

  .rating-btn strong {
    font-size: 0.82rem;
  }

  .rating-btn > span:last-child {
    color: rgb(var(--muted));
    font-size: 0.63rem;
  }

  .rating-key {
    position: absolute;
    top: 0.45rem;
    right: 0.55rem;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.55rem;
  }

  .rating-again {
    border-color: rgb(var(--rose) / 0.2);
  }

  .rating-again:hover:not(:disabled) {
    background: rgb(var(--rose) / 0.07);
  }

  .rating-hard {
    border-color: rgb(var(--amber) / 0.25);
  }

  .rating-hard:hover:not(:disabled) {
    background: rgb(var(--amber) / 0.07);
  }

  .rating-good {
    border-color: rgb(var(--sage) / 0.25);
  }

  .rating-good:hover:not(:disabled) {
    background: rgb(var(--sage) / 0.07);
  }

  .rating-easy {
    border-color: rgb(var(--sage) / 0.35);
  }

  .rating-easy:hover:not(:disabled) {
    background: rgb(var(--sage) / 0.11);
  }

  .summary-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(18rem, 0.9fr);
    gap: 1rem;
    max-width: 860px;
    margin: 0 auto;
  }

  .summary-main {
    padding: 2.2rem;
    text-align: center;
  }

  .summary-mark {
    display: grid;
    place-items: center;
    width: 4rem;
    height: 4rem;
    margin: 0 auto 1rem;
    border-radius: 50%;
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.1);
  }

  .eyebrow {
    justify-content: center;
  }

  .summary-main h2 {
    margin: 0.5rem 0;
    font-size: 2.2rem;
  }

  .summary-main > p {
    max-width: 26rem;
    margin: 0 auto;
    font-size: 0.84rem;
  }

  .summary-stats {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 0.5rem;
    margin: 1.6rem 0;
    padding: 1rem 0;
    border-top: 1px solid rgb(var(--line) / 0.65);
    border-bottom: 1px solid rgb(var(--line) / 0.65);
  }

  .summary-stats div {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .summary-stats strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.35rem;
    font-weight: 550;
    line-height: 1;
  }

  .summary-stats span {
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.55rem;
    letter-spacing: 0.07em;
    text-transform: uppercase;
  }

  .summary-actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 0.55rem;
  }

  .rating-result {
    display: grid;
    grid-template-columns: 1.65rem 4.2rem 1fr 1.5rem;
    gap: 0.6rem;
    align-items: center;
    padding: 0.55rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.5);
    font-size: 0.76rem;
  }

  .rating-result:last-child {
    border-bottom: 0;
  }

  .rating-stamp {
    display: grid;
    place-items: center;
    width: 1.5rem;
    height: 1.5rem;
    border-radius: 50%;
    color: #fff;
    background: rgb(var(--sage));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.58rem;
  }

  .rating-1 {
    background: rgb(var(--rose));
  }

  .rating-2 {
    background: rgb(var(--amber));
  }

  .rating-4 {
    background: #3f6b54;
  }

  .mini-track {
    height: 0.25rem;
    overflow: hidden;
    border-radius: 999px;
    background: rgb(var(--line) / 0.55);
  }

  .mini-fill {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: rgb(var(--sage) / 0.65);
  }

  .summary-main .btn {
    margin-top: 0;
  }

  @media (max-width: 820px) {
    .setup-grid,
    .summary-grid {
      grid-template-columns: minmax(0, 1fr);
    }

    .ritual-panel {
      min-height: 18rem;
    }

    .prompt,
    .answer {
      padding-left: 0.6rem;
    }

    .card-topline {
      padding-left: 0.6rem;
    }
  }

  @media (max-width: 560px) {
    .rating-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .rating-heading {
      flex-direction: column;
      gap: 0.2rem;
    }

    .review-card {
      background: rgb(var(--surface));
    }

    .summary-stats {
      grid-template-columns: 1fr;
      gap: 1rem;
    }
  }
</style>
