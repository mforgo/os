<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import Modal from '../lib/components/Modal.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage } from '../lib/api';
  import { plural } from '../lib/format';
  import { decks } from '../lib/stores/decks.svelte';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type { Card, Deck } from '../lib/types';

  let cards = $state<Card[]>([]);
  let loading = $state(true);
  let loadError = $state('');
  let actionError = $state('');
  let busy = $state(false);
  let createOpen = $state(false);
  let renameOpen = $state(false);
  let deleteTarget = $state<Deck | null>(null);
  let editing = $state<Deck | null>(null);
  let name = $state('');

  const counts = $derived.by(() => {
    const map = new Map<number, number>();
    for (const card of cards) {
      if (card.deck_id !== null) {
        map.set(card.deck_id, (map.get(card.deck_id) ?? 0) + 1);
      }
    }
    return map;
  });
  const unfiled = $derived(cards.filter((card) => card.deck_id === null).length);
  const totalCards = $derived(cards.length);

  async function load(): Promise<void> {
    loading = true;
    loadError = '';
    try {
      await decks.ensure(true);
      cards = await api.listAllCards();
    } catch (error) {
      loadError = errorMessage(error);
    } finally {
      loading = false;
    }
  }

  function openCreate(): void {
    name = '';
    actionError = '';
    createOpen = true;
  }

  function openRename(deck: Deck): void {
    editing = deck;
    name = deck.name;
    actionError = '';
    renameOpen = true;
  }

  function openDelete(deck: Deck): void {
    deleteTarget = deck;
    actionError = '';
  }

  async function createDeck(): Promise<void> {
    if (!name.trim()) {
      actionError = 'Give the deck a name.';
      return;
    }
    busy = true;
    actionError = '';
    try {
      await decks.create(name);
      createOpen = false;
      toasts.success(`Deck “${name.trim()}” created.`);
    } catch (error) {
      actionError = errorMessage(error);
    } finally {
      busy = false;
    }
  }

  async function renameDeck(): Promise<void> {
    if (!editing) return;
    if (!name.trim()) {
      actionError = 'The name cannot be empty.';
      return;
    }
    busy = true;
    actionError = '';
    try {
      await decks.rename(editing.id, name);
      renameOpen = false;
      toasts.success('Deck renamed.');
    } catch (error) {
      actionError = errorMessage(error);
    } finally {
      busy = false;
    }
  }

  async function deleteDeck(): Promise<void> {
    if (!deleteTarget) return;
    busy = true;
    actionError = '';
    try {
      await decks.remove(deleteTarget.id);
      cards = cards.map((card) =>
        card.deck_id === deleteTarget?.id
          ? { ...card, deck_id: null, deck_name: null }
          : card,
      );
      toasts.success('Deck deleted. Its cards were preserved as unfiled.');
      deleteTarget = null;
    } catch (error) {
      actionError = errorMessage(error);
    } finally {
      busy = false;
    }
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Library"
  title="Decks."
  lede="Keep related material together. A deck is a home, not a cage — cards can move at any time."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={openCreate}>
    <Icon name="plus" size={15} />
    New deck
  </button>
</PageHeader>

<div class="deck-summary">
  <div>
    <span class="eyebrow">Collection</span>
    <strong>{plural(decks.decks.length, 'deck')}</strong>
  </div>
  <div>
    <span class="eyebrow">Material</span>
    <strong>{plural(totalCards, 'card')}</strong>
  </div>
  <div>
    <span class="eyebrow">Unfiled</span>
    <strong>{plural(unfiled, 'card')}</strong>
  </div>
  <a href="#/import" class="summary-link">
    Grow the library
    <Icon name="arrow-right" size={15} />
  </a>
</div>

{#if loadError}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{loadError}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={load}>
      Retry
    </button>
  </div>
{/if}

{#if loading}
  <div class="grid grid-3">
    {#each [0, 1, 2, 3, 4, 5] as slot (slot)}
      <div class="skeleton" style="height:13.5rem"></div>
    {/each}
  </div>
{:else if decks.decks.length === 0}
  <div class="panel">
    <EmptyState
      title="No decks yet."
      description="Create a deck to organise cards by course, topic, or however your brain likes to sort the world."
      icon="layers"
    >
      <button class="btn btn-primary" type="button" onclick={openCreate}>
        <Icon name="plus" size={15} />
        Create the first deck
      </button>
    </EmptyState>
  </div>
{:else}
  <div class="grid grid-3">
    {#each decks.decks as deck, index (deck.id)}
      {@const count = counts.get(deck.id) ?? 0}
      <article class="deck-card tone-{index % 4}">
        <div class="deck-card-top">
          <span class="deck-glyph"><Icon name="stack" size={18} /></span>
          <div class="deck-actions">
            <button
              class="icon-btn"
              type="button"
              title="Rename deck"
              aria-label={`Rename ${deck.name}`}
              onclick={() => openRename(deck)}
            >
              <Icon name="edit" size={14} />
            </button>
            <button
              class="icon-btn"
              type="button"
              title="Delete deck"
              aria-label={`Delete ${deck.name}`}
              onclick={() => openDelete(deck)}
            >
              <Icon name="trash" size={14} />
            </button>
          </div>
        </div>

        <a class="deck-card-body" href={`#/cards?deck=${encodeURIComponent(deck.name)}`}>
          <h3>{deck.name}</h3>
          <p>{plural(count, 'card')}</p>
        </a>

        <div class="deck-card-footer">
          <span class="mono">DECK {String(deck.id).padStart(3, '0')}</span>
          <a class="deck-open" href={`#/cards?deck=${encodeURIComponent(deck.name)}`}>
            Open
            <Icon name="arrow-right" size={13} />
          </a>
        </div>
      </article>
    {/each}
  </div>

  {#if unfiled > 0}
    <a class="unfiled-strip" href="#/cards?deck=unfiled">
      <span class="unfiled-icon"><Icon name="cards" size={19} /></span>
      <span>
        <strong>{plural(unfiled, 'unfiled card')}</strong>
        <span>Cards detached from a deck still keep their review history.</span>
      </span>
      <Icon name="chevron-right" size={16} />
    </a>
  {/if}
{/if}

<Modal
  open={createOpen}
  title="New deck"
  subtitle="A simple name is enough. You can rename it later."
  onclose={() => (createOpen = false)}
>
  <form
    id="create-deck-form"
    onsubmit={(event) => {
      event.preventDefault();
      void createDeck();
    }}
  >
    <label class="field">
      <span class="label">Deck name</span>
      <input class="input" bind:value={name} placeholder="e.g. Linear Algebra" />
    </label>
    {#if actionError}<p class="alert alert-error" style="margin-top:.8rem">{actionError}</p>{/if}
  </form>
  {#snippet footer()}
    <button class="btn btn-ghost" type="button" onclick={() => (createOpen = false)}>
      Cancel
    </button>
    <button class="btn btn-primary" type="submit" form="create-deck-form" disabled={busy}>
      {#if busy}<Spinner size={14} />{/if}
      Create deck
    </button>
  {/snippet}
</Modal>

<Modal
  open={renameOpen}
  title="Rename deck"
  subtitle={editing ? `Currently “${editing.name}”.` : ''}
  onclose={() => (renameOpen = false)}
>
  <form
    id="rename-deck-form"
    onsubmit={(event) => {
      event.preventDefault();
      void renameDeck();
    }}
  >
    <label class="field">
      <span class="label">Deck name</span>
      <input class="input" bind:value={name} />
    </label>
    {#if actionError}<p class="alert alert-error" style="margin-top:.8rem">{actionError}</p>{/if}
  </form>
  {#snippet footer()}
    <button class="btn btn-ghost" type="button" onclick={() => (renameOpen = false)}>
      Cancel
    </button>
    <button class="btn btn-primary" type="submit" form="rename-deck-form" disabled={busy}>
      {#if busy}<Spinner size={14} />{/if}
      Save name
    </button>
  {/snippet}
</Modal>

<Modal
  open={deleteTarget !== null}
  title="Delete this deck?"
  subtitle={deleteTarget ? `“${deleteTarget.name}” will be removed.` : ''}
  onclose={() => (deleteTarget = null)}
>
  <div class="delete-copy">
    <span class="delete-icon"><Icon name="alert" size={21} /></span>
    <p>
      The cards are <strong>not deleted</strong>. They become unfiled and keep their notes, review
      history, and FSRS state. This action cannot be undone.
    </p>
  </div>
  {#if actionError}<p class="alert alert-error" style="margin-top:.8rem">{actionError}</p>{/if}
  {#snippet footer()}
    <button class="btn btn-ghost" type="button" onclick={() => (deleteTarget = null)}>
      Keep deck
    </button>
    <button class="btn btn-danger" type="button" onclick={deleteDeck} disabled={busy}>
      {#if busy}<Spinner size={14} />{/if}
      Delete deck
    </button>
  {/snippet}
</Modal>

<style>
  .deck-summary {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr)) auto;
    gap: 1rem;
    align-items: center;
    margin-bottom: 1rem;
    padding: 0.95rem 1.2rem;
    border-top: 1px solid rgb(var(--line));
    border-bottom: 1px solid rgb(var(--line));
  }

  .deck-summary > div {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .deck-summary strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.15rem;
    font-weight: 540;
    letter-spacing: -0.01em;
  }

  .deck-summary .eyebrow::before {
    display: none;
  }

  .summary-link {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    color: rgb(var(--accent));
    font-size: 0.74rem;
    font-weight: 600;
  }

  .deck-card {
    position: relative;
    display: flex;
    flex-direction: column;
    min-height: 13.5rem;
    padding: 1.15rem;
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.9);
    border-radius: 1rem;
    background: rgb(var(--surface) / 0.92);
    box-shadow: var(--shadow-sm);
    transition:
      transform 180ms ease,
      box-shadow 180ms ease,
      border-color 180ms ease;
  }

  .deck-card::before {
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    height: 3px;
    content: '';
    background: rgb(var(--sage) / 0.55);
  }

  .deck-card.tone-1::before {
    background: rgb(var(--accent) / 0.7);
  }

  .deck-card.tone-2::before {
    background: rgb(var(--amber) / 0.7);
  }

  .deck-card.tone-3::before {
    background: color-mix(in srgb, rgb(var(--sage)) 65%, rgb(var(--accent)));
  }

  .deck-card:hover {
    border-color: rgb(var(--line));
    box-shadow: var(--shadow-md);
    transform: translateY(-3px);
  }

  .deck-card-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .deck-glyph {
    display: grid;
    place-items: center;
    width: 2.25rem;
    height: 2.25rem;
    border-radius: 0.65rem;
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.09);
  }

  .tone-1 .deck-glyph {
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft));
  }

  .tone-2 .deck-glyph {
    color: rgb(var(--amber));
    background: rgb(var(--amber) / 0.1);
  }

  .deck-actions {
    display: flex;
    gap: 0.1rem;
    opacity: 0.35;
    transition: opacity 150ms ease;
  }

  .deck-card:hover .deck-actions,
  .deck-actions:focus-within {
    opacity: 1;
  }

  .deck-card-body {
    display: block;
    padding: 1.4rem 0;
  }

  .deck-card-body h3 {
    font-size: 1.4rem;
    line-height: 1.15;
    overflow-wrap: anywhere;
  }

  .deck-card-body p {
    margin-top: 0.3rem;
    color: rgb(var(--muted));
    font-size: 0.72rem;
  }

  .deck-card-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-top: auto;
    padding-top: 0.8rem;
    border-top: 1px solid rgb(var(--line) / 0.6);
    color: rgb(var(--muted));
    font-size: 0.54rem;
    letter-spacing: 0.06em;
  }

  .deck-open {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    color: rgb(var(--ink));
    font-family: 'Public Sans Variable', sans-serif;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0;
  }

  .deck-open:hover {
    color: rgb(var(--accent));
  }

  .unfiled-strip {
    display: flex;
    align-items: center;
    gap: 0.85rem;
    margin-top: 1rem;
    padding: 1rem 1.2rem;
    border: 1px dashed rgb(var(--line));
    border-radius: 0.85rem;
    background: rgb(var(--surface) / 0.55);
  }

  .unfiled-strip:hover {
    background: rgb(var(--surface));
  }

  .unfiled-icon {
    display: grid;
    place-items: center;
    width: 2.4rem;
    height: 2.4rem;
    border-radius: 50%;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.45);
  }

  .unfiled-strip > span:nth-child(2) {
    display: flex;
    flex: 1;
    flex-direction: column;
  }

  .unfiled-strip strong {
    font-size: 0.8rem;
  }

  .unfiled-strip span span {
    color: rgb(var(--muted));
    font-size: 0.68rem;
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

  @media (max-width: 700px) {
    .deck-summary {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }

    .summary-link {
      grid-column: 1 / -1;
    }
  }
</style>
