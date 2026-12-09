<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import LifeTabs from '../lib/components/LifeTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate } from '../lib/format';
  import {
    CONTACT_RELATIONS,
    INTERACTION_KINDS,
    asInteractionKind,
    contactCadence,
    contactRelationLabel,
    interactionKindLabel,
    lifeToday,
  } from '../lib/life';
  import type { Contact, Interaction } from '../lib/types';

  let relationFilter = $state('');
  let q = $state('');
  let contacts = $state<Contact[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let addOpen = $state(false);
  let newName = $state('');
  let newRelation = $state('friend');
  let newBirthday = $state('');
  let newPhone = $state('');
  let newEmail = $state('');
  let newNotes = $state('');
  let newGiftIdeas = $state('');
  let newCadence = $state('');

  let selectedId = $state<number | null>(null);
  let interactions = $state<Interaction[]>([]);
  let interactionsLoading = $state(false);
  let inlineKinds = $state<Record<number, string>>({});
  let logDate = $state(lifeToday());
  let logKind = $state('call');
  let logNote = $state('');

  const selected = $derived(contacts.find((contact) => contact.id === selectedId) ?? null);
  const overdueCount = $derived(contacts.filter((contact) => contactCadence(contact).overdue).length);

  function optionalInt(value: string): number | null {
    if (!value.trim()) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) && parsed >= 1 ? Math.trunc(parsed) : null;
  }

  function inlineKind(id: number): string {
    return inlineKinds[id] ?? 'call';
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listContacts({
        relation: relationFilter || undefined,
        q: q.trim() || undefined,
      });
      contacts = result.contacts ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  async function loadInteractions(contactId: number): Promise<void> {
    interactionsLoading = true;
    try {
      const result = await api.listContactInteractions(contactId);
      interactions = result.interactions ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      interactionsLoading = false;
    }
  }

  $effect(() => {
    void reloadToken;
    void relationFilter;
    void q;
    void load();
  });

  $effect(() => {
    const contactId = selectedId;
    if (contactId === null) {
      interactions = [];
      return;
    }
    void loadInteractions(contactId);
  });

  async function add(): Promise<void> {
    if (!newName.trim()) return;
    busy = 'add';
    error = '';
    try {
      await api.createContact({
        name: newName.trim(),
        relation: newRelation.trim() || null,
        birthday: newBirthday || null,
        phone: newPhone.trim() || null,
        email: newEmail.trim() || null,
        notes: newNotes.trim() || null,
        gift_ideas: newGiftIdeas.trim() || null,
        contact_cadence_days: optionalInt(newCadence),
      });
      newName = '';
      newBirthday = '';
      newPhone = '';
      newEmail = '';
      newNotes = '';
      newGiftIdeas = '';
      newCadence = '';
      addOpen = false;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  /** One-tap log from the table: today's date, chosen kind, no note. */
  async function quickLog(contact: Contact): Promise<void> {
    busy = `log-${contact.id}`;
    error = '';
    try {
      await api.createContactInteraction(contact.id, {
        occurred_on: lifeToday(),
        kind: asInteractionKind(inlineKind(contact.id)),
        note: null,
      });
      reloadToken += 1;
      if (selectedId === contact.id) await loadInteractions(contact.id);
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addInteraction(): Promise<void> {
    if (selectedId === null) return;
    const contactId = selectedId;
    busy = 'interaction';
    error = '';
    try {
      await api.createContactInteraction(contactId, {
        occurred_on: logDate || lifeToday(),
        kind: asInteractionKind(logKind),
        note: logNote.trim() || null,
      });
      logNote = '';
      reloadToken += 1;
      await loadInteractions(contactId);
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(contact: Contact): Promise<void> {
    busy = `delete-${contact.id}`;
    error = '';
    try {
      await api.deleteContact(contact.id);
      if (selectedId === contact.id) selectedId = null;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }
</script>

<PageHeader
  eyebrow="Život · Life"
  title="Kontakty."
  lede="Birthdays, a contact cadence that nags only when needed, gift ideas and a dated interaction log."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={() => (addOpen = !addOpen)}>
    <Icon name="plus" size={15} />
    Nový kontakt · Add contact
  </button>
</PageHeader>

<LifeTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

{#if addOpen}
  <section class="panel" aria-label="Quick add contact">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nový kontakt · New contact</h2>
      </div>
      <button class="icon-btn" type="button" aria-label="Close form" onclick={() => (addOpen = false)}>
        <Icon name="x" size={16} />
      </button>
    </div>
    <div class="panel-body">
      <datalist id="contact-relations">
        {#each CONTACT_RELATIONS as relation (relation)}
          <option value={relation}></option>
        {/each}
      </datalist>
      <div class="form-grid">
        <div class="field">
          <span class="label">Jméno · Name *</span>
          <input class="input" type="text" aria-label="Contact name" placeholder="Jméno · Name" bind:value={newName} />
        </div>
        <div class="field">
          <span class="label">Vztah · Relation</span>
          <input
            class="input"
            type="text"
            list="contact-relations"
            aria-label="Contact relation"
            placeholder="family · friend · colleague · …"
            bind:value={newRelation}
          />
        </div>
        <div class="field">
          <span class="label">Narozeniny · Birthday</span>
          <input class="input" type="date" aria-label="Birthday" bind:value={newBirthday} />
        </div>
        <div class="field">
          <span class="label">Kadence (dny) · Cadence (days)</span>
          <input class="input" type="number" min="0" aria-label="Contact cadence days" placeholder="30" bind:value={newCadence} />
        </div>
        <div class="field">
          <span class="label">Telefon · Phone</span>
          <input class="input" type="text" aria-label="Phone" placeholder="Phone" bind:value={newPhone} />
        </div>
        <div class="field">
          <span class="label">E-mail · Email</span>
          <input class="input" type="email" aria-label="Email" placeholder="name@example.com" bind:value={newEmail} />
        </div>
        <div class="field">
          <span class="label">Poznámky · Notes</span>
          <input class="input" type="text" aria-label="Notes" placeholder="Notes" bind:value={newNotes} />
        </div>
        <div class="field">
          <span class="label">Dárky · Gift ideas</span>
          <input class="input" type="text" aria-label="Gift ideas" placeholder="Gift ideas" bind:value={newGiftIdeas} />
        </div>
      </div>
      <div class="form-actions">
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newName.trim()} onclick={() => void add()}>
          <Icon name="plus" size={14} />
          Přidat · Add
        </button>
        <span class="hint">Only a name is required. Relation accepts free text.</span>
      </div>
    </div>
  </section>
{/if}

<section class="panel" aria-label="Contact filters">
  <div class="panel-body filters">
    <select class="select" aria-label="Relation filter" bind:value={relationFilter}>
      <option value="">Všechny vztahy · All relations</option>
      {#each CONTACT_RELATIONS as relation (relation)}
        <option value={relation}>{contactRelationLabel(relation)}</option>
      {/each}
    </select>
    <input class="input" type="search" aria-label="Search contacts" placeholder="Hledat · Search…" bind:value={q} />
    <span class="badge">{contacts.length} contacts</span>
    {#if overdueCount > 0}<span class="badge badge-rose">{overdueCount} overdue</span>{/if}
  </div>
</section>

<section class="panel" aria-label="Contacts">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Seznam · List</div>
      <h2 style="margin-top:.3rem">Kontakty · {contacts.length}</h2>
    </div>
    <span class="hint">Select a contact for its interaction history.</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if contacts.length === 0}
      <p class="muted" style="padding:1rem 0">No contacts match these filters.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Jméno · Name</th><th>Vztah · Relation</th><th>Narozeniny</th>
              <th>Poslední kontakt · Last contact</th><th>Dárky · Notes</th><th></th>
            </tr>
          </thead>
          <tbody>
            {#each contacts as contact (contact.id)}
              {@const cadence = contactCadence(contact)}
              <tr class:selected={contact.id === selectedId}>
                <td>
                  <strong>{contact.name}</strong>
                  {#if contact.phone || contact.email}
                    <div class="muted small">{[contact.phone, contact.email].filter(Boolean).join(' · ')}</div>
                  {/if}
                </td>
                <td><span class="badge">{contactRelationLabel(contact.relation)}</span></td>
                <td class="mono dates">{contact.birthday ?? '—'}</td>
                <td>
                  <div class="cadence-cell">
                    <span class="mono dates">{contact.last_contact_on ?? '—'}</span>
                    <span class={cadence.className}>{cadence.label}</span>
                    <div class="quick-log">
                      <select
                        class="select compact"
                        aria-label={`Interaction kind for ${contact.name}`}
                        value={inlineKind(contact.id)}
                        onchange={(event) => (inlineKinds[contact.id] = event.currentTarget.value)}
                      >
                        {#each INTERACTION_KINDS as kind (kind)}
                          <option value={kind}>{interactionKindLabel(kind)}</option>
                        {/each}
                      </select>
                      <button
                        class="btn btn-sm btn-ghost"
                        type="button"
                        aria-label={`Log interaction with ${contact.name}`}
                        title="Zapsat dnešní kontakt · Log today"
                        disabled={busy === `log-${contact.id}`}
                        onclick={() => void quickLog(contact)}
                      >
                        <Icon name="check" size={14} />
                        Log
                      </button>
                    </div>
                  </div>
                </td>
                <td>
                  <div class="muted small wrap">
                    {#if contact.gift_ideas}<div>Dárky: {contact.gift_ideas}</div>{/if}
                    {#if contact.notes}<div>{contact.notes}</div>{/if}
                  </div>
                </td>
                <td class="actions">
                  <button
                    class="btn btn-sm btn-secondary"
                    type="button"
                    onclick={() => (selectedId = selectedId === contact.id ? null : contact.id)}
                  >
                    {selectedId === contact.id ? 'Skrýt · Hide' : 'Historie · History'}
                  </button>
                  <button
                    class="btn btn-sm btn-ghost"
                    type="button"
                    aria-label={`Delete ${contact.name}`}
                    disabled={busy === `delete-${contact.id}`}
                    onclick={() => void remove(contact)}
                  >
                    <Icon name="trash" size={13} />
                  </button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </div>
</section>

{#if selected}
  <section class="panel history" aria-label="Interaction history">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Historie · Interactions</div>
        <h2 style="margin-top:.3rem">{selected.name}</h2>
      </div>
      <span class="badge">{interactions.length} entries</span>
    </div>
    <div class="panel-body history-body">
      <div class="history-list">
        {#if interactionsLoading}
          <div class="skeleton" style="height:6rem"></div>
        {:else if interactions.length === 0}
          <p class="muted">No interactions logged yet. The first one updates last contact.</p>
        {:else}
          {#each [...interactions].sort((a, b) => b.occurred_on.localeCompare(a.occurred_on)) as interaction (interaction.id)}
            <div class="history-row">
              <span class="mono dates">{formatDate(interaction.occurred_on)}</span>
              <span class="badge badge-accent">{interactionKindLabel(interaction.kind)}</span>
              <span class="muted small">{interaction.note ?? '—'}</span>
            </div>
          {/each}
        {/if}
      </div>
      <div class="add-interaction">
        <div class="eyebrow">Zapsat kontakt · Add interaction</div>
        <div class="field">
          <span class="label">Datum · Occurred on</span>
          <input class="input" type="date" aria-label="Interaction date" bind:value={logDate} />
        </div>
        <div class="field">
          <span class="label">Způsob · Kind</span>
          <select class="select" aria-label="Interaction kind" bind:value={logKind}>
            {#each INTERACTION_KINDS as kind (kind)}
              <option value={kind}>{interactionKindLabel(kind)}</option>
            {/each}
          </select>
        </div>
        <div class="field">
          <span class="label">Poznámka · Note</span>
          <input
            class="input"
            type="text"
            aria-label="Interaction note"
            placeholder="About what…"
            bind:value={logNote}
            onkeydown={(event) => {
              if (event.key === 'Enter') void addInteraction();
            }}
          />
        </div>
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'interaction'} onclick={() => void addInteraction()}>
          <Icon name="plus" size={14} />
          Přidat záznam · Add interaction
        </button>
      </div>
    </div>
  </section>
{/if}

<style>
  .filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.6rem;
  }

  .filters .select {
    width: 14rem;
  }

  .filters .input {
    flex: 1;
    min-width: 10rem;
  }

  .form-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.75rem;
    margin-top: 0.9rem;
  }

  .hint,
  .small {
    font-size: 0.66rem;
  }

  .table tr.selected {
    background: rgb(var(--accent-soft) / 0.55);
  }

  .cadence-cell {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.2rem;
    min-width: 10rem;
  }

  .quick-log {
    display: flex;
    align-items: center;
    gap: 0.3rem;
  }

  .select.compact {
    width: 8rem;
    padding: 0.3rem 1.8rem 0.3rem 0.5rem;
    font-size: 0.68rem;
  }

  .dates {
    color: rgb(var(--muted));
    font-size: 0.62rem;
    white-space: nowrap;
  }

  .wrap {
    max-width: 16rem;
    overflow-wrap: anywhere;
  }

  .actions {
    display: flex;
    gap: 0.25rem;
    white-space: nowrap;
  }

  .history {
    margin-top: 1rem;
  }

  .history-body {
    display: grid;
    grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
    gap: 1.5rem;
  }

  .history-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.55rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .history-row:last-child {
    border-bottom: 0;
  }

  .add-interaction {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
    padding-left: 1.25rem;
    border-left: 1px solid rgb(var(--line) / 0.7);
  }

  @media (max-width: 1100px) {
    .history-body {
      grid-template-columns: minmax(0, 1fr);
    }

    .add-interaction {
      padding-left: 0;
      border-left: 0;
    }
  }
</style>
