<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import Modal from '../lib/components/Modal.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage } from '../lib/api';
  import { cardPreview, splitFields, tagsOf } from '../lib/flds';
  import { FIELD_SEPARATOR } from '../lib/flds';
  import { plural } from '../lib/format';
  import { router } from '../lib/router.svelte';
  import { decks } from '../lib/stores/decks.svelte';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type { Card } from '../lib/types';

  const PAGE_SIZE = 25;

  let cards = $state<Card[]>([]);
  let loading = $state(true);
  let loadError = $state('');
  let search = $state('');
  let deckFilter = $state('all');
  let tagFilter = $state('all');
  let page = $state(1);

  let editorOpen = $state(false);
  let editing = $state<Card | null>(null);
  let fields = $state<string[]>(['', '']);
  let tags = $state('');
  let editorDeck = $state<number | null>(null);
  let editorError = $state('');
  let saving = $state(false);
  let deleteTarget = $state<Card | null>(null);
  let deleting = $state(false);

  const filtered = $derived.by(() => {
    const term = search.trim().toLowerCase();
    return cards.filter((card) => {
      if (deckFilter === 'unfiled' && card.deck_id !== null) return false;
      if (deckFilter !== 'all' && deckFilter !== 'unfiled' && card.deck_id !== Number(deckFilter)) {
        return false;
      }
      if (tagFilter === 'needs-rewrite' && !tagsOf(card).includes('needs-rewrite')) return false;
      if (tagFilter !== 'all' && tagFilter !== 'needs-rewrite' && !tagsOf(card).includes(tagFilter)) return false;
      if (!term) return true;
      return (
        String(card.id).includes(term) ||
        card.flds.toLowerCase().includes(term) ||
        card.sfld.toLowerCase().includes(term) ||
        card.tags.toLowerCase().includes(term) ||
        (card.deck_name ?? '').toLowerCase().includes(term)
      );
    });
  });

  const ordered = $derived([...filtered].sort((a, b) => b.id - a.id));
  const pageCount = $derived(Math.max(1, Math.ceil(ordered.length / PAGE_SIZE)));
  const visible = $derived(ordered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE));
  const unfiled = $derived(cards.filter((card) => card.deck_id === null).length);
  const fieldIndexes = $derived(fields.map((_field, index) => index));

  async function load(): Promise<void> {
    loading = true;
    loadError = '';
    try {
      await decks.ensure();
      cards = await api.listAllCards();
      applyInitialParams();
    } catch (error) {
      loadError = errorMessage(error);
    } finally {
      loading = false;
    }
  }

  function applyInitialParams(): void {
    const requested = router.current.query.get('deck');
    if (requested) {
      if (requested === 'unfiled') deckFilter = 'unfiled';
      else if (/^\d+$/.test(requested)) deckFilter = requested;
      else {
        const match = decks.decks.find((d) => d.name.toLowerCase() === requested.toLowerCase());
        if (match) deckFilter = String(match.id);
      }
    }
    const q = router.current.query.get('q');
    if (q) search = q;
    const tag = router.current.query.get('tag');
    if (tag) tagFilter = tag;
    const editId = router.current.query.get('edit');
    if (editId && /^\d+$/.test(editId)) {
      const card = cards.find((c) => c.id === Number(editId));
      if (card) openEdit(card);
    }
  }

  function openCreate(): void {
    editing = null;
    fields = ['', ''];
    tags = '';
    const preferred = deckFilter !== 'all' && deckFilter !== 'unfiled'
      ? Number(deckFilter)
      : decks.decks[0]?.id ?? null;
    editorDeck = preferred;
    editorError = '';
    editorOpen = true;
  }

  function openEdit(card: Card): void {
    editing = card;
    const parts = splitFields(card.flds);
    fields = parts.length > 0 ? [...parts] : ['', ''];
    if (fields.length === 1) fields.push('');
    tags = card.tags;
    editorDeck = card.deck_id;
    editorError = '';
    editorOpen = true;
  }

  function addField(): void {
    fields = [...fields, ''];
  }

  function removeField(index: number): void {
    if (fields.length <= 1) return;
    fields = fields.filter((_, position) => position !== index);
  }

  async function saveCard(): Promise<void> {
    if (!editorDeck) {
      editorError = 'Choose a deck for this card.';
      return;
    }
    if (fields.every((field) => !field.trim())) {
      editorError = 'Add at least one field with content.';
      return;
    }
    saving = true;
    editorError = '';
    const flds = fields.join(FIELD_SEPARATOR);
    const sfld = fields[0] ?? '';
    try {
      if (editing) {
        const updated = await api.updateCard(editing.id, {
          deck_id: editorDeck,
          flds,
          sfld,
          tags: tags.trim(),
        });
        cards = cards.map((card) => (card.id === updated.id ? updated : card));
        toasts.success('Card updated.');
      } else {
        const created = await api.createCard({
          deck_id: editorDeck,
          flds,
          sfld,
          tags: tags.trim(),
        });
        cards = [...cards, created];
        toasts.success('Card added.');
      }
      editorOpen = false;
    } catch (error) {
      editorError = errorMessage(error);
    } finally {
      saving = false;
    }
  }

  async function deleteCard(): Promise<void> {
    if (!deleteTarget) return;
    deleting = true;
    try {
      await api.deleteCard(deleteTarget.id);
      cards = cards.filter((card) => card.id !== deleteTarget?.id);
      toasts.success('Card deleted.');
      deleteTarget = null;
      page = Math.min(page, pageCount);
    } catch (error) {
      toasts.error(errorMessage(error));
    } finally {
      deleting = false;
    }
  }

  function changeDeck(value: string): void {
    deckFilter = value;
    page = 1;
  }

  function changeTag(value: string): void {
    tagFilter = value;
    page = 1;
  }

  function changeSearch(value: string): void {
    search = value;
    page = 1;
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Collection"
  title="Cards."
  lede="Browse the raw material. Edit fields, move cards between decks, or remove a card without touching its siblings."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={openCreate} disabled={decks.decks.length === 0}>
    <Icon name="plus" size={15} />
    Add card
  </button>
</PageHeader>

{#if loadError}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{loadError}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={load}>
      Retry
    </button>
  </div>
{/if}

<section class="filter-bar">
  <div class="search-wrap">
    <span class="search-icon"><Icon name="search" size={16} /></span>
    <input
      class="input search-input"
      type="search"
      placeholder="Search fronts, answers, tags…"
      value={search}
      oninput={(event) => changeSearch(event.currentTarget.value)}
      aria-label="Search cards"
    />
  </div>
  <select
    class="select deck-select"
    value={deckFilter}
    onchange={(event) => changeDeck(event.currentTarget.value)}
    aria-label="Filter by deck"
  >
    <option value="all">All decks</option>
    {#each decks.decks as deck (deck.id)}
      <option value={String(deck.id)}>{deck.name}</option>
    {/each}
    {#if unfiled > 0}
      <option value="unfiled">Unfiled ({unfiled})</option>
    {/if}
  </select>
  <select class="select deck-select" value={tagFilter} onchange={(event) => changeTag(event.currentTarget.value)} aria-label="Filter by tag">
    <option value="all">All tags</option>
    <option value="needs-rewrite">needs-rewrite</option>
  </select>
  <span class="result-count">{plural(filtered.length, 'card')}</span>
</section>

{#if loading}
  <div class="panel">
    <div class="stack" style="padding:1.3rem">
      {#each [0, 1, 2, 3, 4] as slot (slot)}
        <div class="skeleton" style="height:2.8rem"></div>
      {/each}
    </div>
  </div>
{:else if cards.length === 0}
  <div class="panel">
    <EmptyState
      title="No cards in the library."
      description="Import an Anki deck, or create a deck and add your first card by hand."
      icon="cards"
    >
      <div class="row" style="justify-content:center">
        <a class="btn btn-primary" href="#/import">Import cards</a>
        {#if decks.decks.length === 0}
          <a class="btn btn-secondary" href="#/decks">Create a deck</a>
        {/if}
      </div>
    </EmptyState>
  </div>
{:else if filtered.length === 0}
  <div class="panel">
    <EmptyState
      title="Nothing matches that filter."
      description="Try a different deck or clear the search to see the whole library."
      icon="search"
    >
      <button
        class="btn btn-secondary"
        type="button"
        onclick={() => {
          search = '';
          deckFilter = 'all';
          tagFilter = 'all';
          page = 1;
        }}
      >
        Clear filters
      </button>
    </EmptyState>
  </div>
{:else}
  <div class="panel">
    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr>
            <th style="width:44%">Front</th>
            <th>Deck</th>
            <th>Tags</th>
            <th class="num">Fields</th>
            <th class="num">ID</th>
            <th style="width:5rem"></th>
          </tr>
        </thead>
        <tbody>
          {#each visible as card (card.id)}
            <tr>
              <td>
                <button type="button" class="card-link" onclick={() => openEdit(card)}>
                  <span class="card-front">{cardPreview(card, 92)}</span>
                  {#if card.tags}<span class="card-sub">{card.tags}</span>{/if}
                </button>
              </td>
              <td>
                <span class="deck-name">
                  <span class="deck-dot"></span>
                  {card.deck_name ?? 'Unfiled'}
                </span>
              </td>
              <td>
                <div class="tag-list">
                  {#each tagsOf(card).slice(0, 2) as tag}
                    <span class="badge">{tag}</span>
                  {/each}
                  {#if tagsOf(card).length > 2}
                    <span class="badge">+{tagsOf(card).length - 2}</span>
                  {/if}
                  {#if tagsOf(card).length === 0}
                    <span class="muted">—</span>
                  {/if}
                </div>
              </td>
              <td class="num mono">{splitFields(card.flds).length}</td>
              <td class="num mono">{card.id}</td>
              <td>
                <div class="row-actions">
                  <button
                    class="icon-btn"
                    type="button"
                    aria-label={`Edit card ${card.id}`}
                    onclick={() => openEdit(card)}
                  >
                    <Icon name="edit" size={14} />
                  </button>
                  <button
                    class="icon-btn"
                    type="button"
                    aria-label={`Delete card ${card.id}`}
                    onclick={() => (deleteTarget = card)}
                  >
                    <Icon name="trash" size={14} />
                  </button>
                </div>
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    <div class="pagination">
      <span class="muted">
        Showing {(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, ordered.length)} of
        {ordered.length}
      </span>
      <div class="row" style="gap:.35rem">
        <button
          class="btn btn-sm btn-secondary"
          type="button"
          disabled={page <= 1}
          onclick={() => (page -= 1)}
        >
          <Icon name="arrow-left" size={13} />
          Prev
        </button>
        <span class="page-count mono">{page} / {pageCount}</span>
        <button
          class="btn btn-sm btn-secondary"
          type="button"
          disabled={page >= pageCount}
          onclick={() => (page += 1)}
        >
          Next
          <Icon name="arrow-right" size={13} />
        </button>
      </div>
    </div>
  </div>
{/if}

{#if decks.decks.length === 0 && !loading && cards.length > 0}
  <div class="alert" style="margin-top:1rem">
    <Icon name="alert" size={16} />
    <span>All cards are unfiled. <a href="#/decks" style="text-decoration:underline">Create a deck</a> to organise them.</span>
  </div>
{/if}

<Modal
  open={editorOpen}
  wide
  title={editing ? 'Edit card' : 'New card'}
  subtitle={editing ? `Card ${editing.id}` : 'Fields are joined into one Anki note.'}
  onclose={() => (editorOpen = false)}
>
  <div class="stack">
    <label class="field">
      <span class="label">Deck</span>
      <select class="select" bind:value={editorDeck}>
        {#each decks.decks as deck (deck.id)}
          <option value={deck.id}>{deck.name}</option>
        {/each}
      </select>
    </label>

    <div class="field">
      <div class="row-between">
        <span class="label">Note fields</span>
        <button class="btn btn-sm btn-ghost" type="button" onclick={addField}>
          <Icon name="plus" size={13} />
          Add field
        </button>
      </div>
      <div class="field-list">
        {#each fieldIndexes as index (index)}
          <div class="field-row">
            <span class="field-index">{index + 1}</span>
            <textarea
              class="textarea"
              rows="2"
              bind:value={fields[index]}
              placeholder={index === 0 ? 'Prompt — the question you will see first' : index === 1 ? 'Answer — what you want to recall' : `Additional field ${index + 1}`}
            ></textarea>
            <button
              class="icon-btn"
              type="button"
              aria-label={`Remove field ${index + 1}`}
              disabled={fields.length <= 1}
              onclick={() => removeField(index)}
            >
              <Icon name="x" size={14} />
            </button>
          </div>
        {/each}
      </div>
      <span class="hint">Plain text and limited HTML are supported. Wrap math in $…$ or $$…$$.</span>
    </div>

    <label class="field">
      <span class="label">Tags</span>
      <input class="input" bind:value={tags} placeholder="linear-algebra exam-week" />
      <span class="hint">Space-separated, like in Anki.</span>
    </label>

    {#if editorError}
      <div class="alert alert-error" role="alert">
        <Icon name="alert" size={16} />
        <span>{editorError}</span>
      </div>
    {/if}
  </div>

  {#snippet footer()}
    <button class="btn btn-ghost" type="button" onclick={() => (editorOpen = false)}>
      Cancel
    </button>
    <button class="btn btn-primary" type="button" onclick={saveCard} disabled={saving}>
      {#if saving}<Spinner size={14} />{/if}
      {editing ? 'Save changes' : 'Add card'}
    </button>
  {/snippet}
</Modal>

<Modal
  open={deleteTarget !== null}
  title="Delete this card?"
  subtitle={deleteTarget ? `Card ${deleteTarget.id} · ${cardPreview(deleteTarget, 48)}` : ''}
  onclose={() => (deleteTarget = null)}
>
  <div class="delete-copy">
    <span class="delete-icon"><Icon name="alert" size={20} /></span>
    <p>
      The card, its FSRS state, and its review history will be deleted. If this note has sibling
      cards, the shared note fields stay.
    </p>
  </div>
  {#snippet footer()}
    <button class="btn btn-ghost" type="button" onclick={() => (deleteTarget = null)}>
      Keep card
    </button>
    <button class="btn btn-danger" type="button" onclick={deleteCard} disabled={deleting}>
      {#if deleting}<Spinner size={14} />{/if}
      Delete card
    </button>
  {/snippet}
</Modal>

<style>
  .filter-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.65rem;
    margin-bottom: 0.9rem;
  }

  .search-wrap {
    position: relative;
    flex: 1;
    min-width: 14rem;
  }

  .search-icon {
    position: absolute;
    top: 50%;
    left: 0.8rem;
    color: rgb(var(--muted));
    pointer-events: none;
    transform: translateY(-50%);
  }

  .search-input {
    padding-left: 2.25rem;
    background: rgb(var(--surface));
  }

  .deck-select {
    width: 13rem;
    background-color: rgb(var(--surface));
  }

  .result-count {
    margin-left: auto;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.6rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }

  .card-link {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.14rem;
    padding: 0;
    border: 0;
    text-align: left;
    background: none;
  }

  .card-front {
    max-width: 34rem;
    overflow: hidden;
    color: rgb(var(--ink));
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1rem;
    font-weight: 500;
    line-height: 1.25;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .card-link:hover .card-front {
    color: rgb(var(--accent));
  }

  .card-sub {
    max-width: 34rem;
    overflow: hidden;
    color: rgb(var(--muted));
    font-size: 0.63rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .deck-name {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    color: rgb(var(--muted));
    font-size: 0.73rem;
    white-space: nowrap;
  }

  .deck-dot {
    width: 0.36rem;
    height: 0.36rem;
    border-radius: 50%;
    background: rgb(var(--sage) / 0.65);
  }

  .tag-list {
    display: flex;
    flex-wrap: wrap;
    gap: 0.2rem;
  }

  .row-actions {
    display: flex;
    justify-content: flex-end;
    gap: 0.1rem;
    opacity: 0.42;
    transition: opacity 140ms ease;
  }

  tr:hover .row-actions,
  .row-actions:focus-within {
    opacity: 1;
  }

  .pagination {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.8rem 1.1rem;
    border-top: 1px solid rgb(var(--line) / 0.65);
    font-size: 0.7rem;
  }

  .page-count {
    min-width: 3.8rem;
    color: rgb(var(--muted));
    font-size: 0.6rem;
    text-align: center;
  }

  .field-list {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .field-row {
    display: flex;
    align-items: flex-start;
    gap: 0.5rem;
  }

  .field-index {
    display: grid;
    flex: 0 0 auto;
    place-items: center;
    width: 1.6rem;
    height: 1.6rem;
    margin-top: 0.45rem;
    border-radius: 50%;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.4);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.56rem;
  }

  .field-row .textarea {
    min-height: 4.2rem;
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1rem;
  }

  .field-row .icon-btn {
    margin-top: 0.45rem;
  }

  .delete-copy {
    display: flex;
    gap: 0.8rem;
    padding: 0.9rem;
    border: 1px solid rgb(var(--rose) / 0.16);
    border-radius: 0.7rem;
    background: rgb(var(--rose) / 0.045);
  }

  .delete-icon {
    color: rgb(var(--rose));
  }

  .delete-copy p {
    font-size: 0.8rem;
  }

  @media (max-width: 620px) {
    .deck-select {
      width: 100%;
    }

    .result-count {
      margin-left: 0;
    }

    .table th:nth-child(3),
    .table td:nth-child(3),
    .table th:nth-child(5),
    .table td:nth-child(5) {
      display: none;
    }

    .pagination {
      flex-direction: column;
      align-items: stretch;
      text-align: center;
    }
  }
</style>
