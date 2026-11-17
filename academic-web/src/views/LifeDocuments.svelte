<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import LifeTabs from '../lib/components/LifeTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { DOCUMENT_KINDS, documentKindLabel, expiryBadge } from '../lib/life';
  import type { Document, ExpiringDocument } from '../lib/types';

  let kindFilter = $state('');
  let viewMode = $state<'all' | 'expiring'>('all');
  let documents = $state<Document[]>([]);
  let expiring = $state<ExpiringDocument[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let addOpen = $state(false);
  let newKind = $state('id');
  let newTitle = $state('');
  let newIssuer = $state('');
  let newIssuedOn = $state('');
  let newExpiresOn = $state('');
  let newReference = $state('');
  let newFilePath = $state('');
  let newNotes = $state('');

  async function loadPart<T>(request: () => Promise<T>, apply: (value: T) => void): Promise<void> {
    try {
      apply(await request());
    } catch (failure) {
      error = errorMessage(failure);
    }
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    await Promise.all([
      loadPart(
        () => api.listDocuments({ kind: kindFilter || undefined }),
        (value) => (documents = value.documents ?? []),
      ),
      loadPart(
        () => api.listExpiringDocuments(14),
        (value) => (expiring = value.documents ?? []),
      ),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void kindFilter;
    void load();
  });

  async function add(): Promise<void> {
    if (!newTitle.trim()) return;
    busy = 'add';
    error = '';
    try {
      await api.createDocument({
        kind: newKind,
        title: newTitle.trim(),
        issuer: newIssuer.trim() || null,
        issued_on: newIssuedOn || null,
        expires_on: newExpiresOn || null,
        reference: newReference.trim() || null,
        file_path: newFilePath.trim() || null,
        notes: newNotes.trim() || null,
      });
      newTitle = '';
      newIssuer = '';
      newIssuedOn = '';
      newExpiresOn = '';
      newReference = '';
      newFilePath = '';
      newNotes = '';
      addOpen = false;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(id: number): Promise<void> {
    busy = `delete-${id}`;
    error = '';
    try {
      await api.deleteDocument(id);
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
  title="Doklady."
  lede="IDs, passports, insurance and warranties with an explicit 14-day expiry watch."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={() => (addOpen = !addOpen)}>
    <Icon name="plus" size={15} />
    Nový doklad · Add document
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
  <section class="panel" aria-label="Quick add document">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nový doklad · New document</h2>
      </div>
      <button class="icon-btn" type="button" aria-label="Close form" onclick={() => (addOpen = false)}>
        <Icon name="x" size={16} />
      </button>
    </div>
    <div class="panel-body">
      <div class="form-grid">
        <div class="field">
          <span class="label">Název · Title *</span>
          <input class="input" type="text" aria-label="Document title" placeholder="Název · Title" bind:value={newTitle} />
        </div>
        <div class="field">
          <span class="label">Druh · Kind</span>
          <select class="select" aria-label="Document kind" bind:value={newKind}>
            {#each DOCUMENT_KINDS as kind (kind)}<option value={kind}>{documentKindLabel(kind)}</option>{/each}
          </select>
        </div>
        <div class="field">
          <span class="label">Vydavatel · Issuer</span>
          <input class="input" type="text" aria-label="Issuer" placeholder="Issuer" bind:value={newIssuer} />
        </div>
        <div class="field">
          <span class="label">Referenční číslo · Reference</span>
          <input class="input" type="text" aria-label="Reference" placeholder="Reference" bind:value={newReference} />
        </div>
        <div class="field">
          <span class="label">Vydáno · Issued on</span>
          <input class="input" type="date" aria-label="Issued on" bind:value={newIssuedOn} />
        </div>
        <div class="field">
          <span class="label">Platnost do · Expires on</span>
          <input class="input" type="date" aria-label="Expires on" bind:value={newExpiresOn} />
        </div>
        <div class="field wide">
          <span class="label">Cesta k souboru · File path</span>
          <input class="input" type="text" aria-label="File path" placeholder="Docs/passport.pdf" bind:value={newFilePath} />
        </div>
        <div class="field wide">
          <span class="label">Poznámky · Notes</span>
          <input class="input" type="text" aria-label="Notes" placeholder="Notes" bind:value={newNotes} />
        </div>
      </div>
      <div class="form-actions">
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newTitle.trim()} onclick={() => void add()}>
          <Icon name="plus" size={14} />
          Přidat · Add
        </button>
        <span class="hint">Only a title is required. The file path is optional metadata.</span>
      </div>
    </div>
  </section>
{/if}

<section class="panel" aria-label="Document filters">
  <div class="panel-body filters">
    <select class="select" aria-label="Document kind filter" bind:value={kindFilter}>
      <option value="">Všechny druhy · All kinds</option>
      {#each DOCUMENT_KINDS as kind (kind)}<option value={kind}>{documentKindLabel(kind)}</option>{/each}
    </select>
    <div class="segmented" role="group" aria-label="Document view">
      <button class="btn btn-sm" class:btn-primary={viewMode === 'all'} class:btn-secondary={viewMode !== 'all'} type="button" onclick={() => (viewMode = 'all')}>
        Vše · All <span class="count">{documents.length}</span>
      </button>
      <button class="btn btn-sm" class:btn-primary={viewMode === 'expiring'} class:btn-secondary={viewMode !== 'expiring'} type="button" onclick={() => (viewMode = 'expiring')}>
        Expirující · Expiring <span class="count">{expiring.length}</span>
      </button>
    </div>
    <span class="badge badge-amber">14-day window</span>
  </div>
</section>

<section class="panel" aria-label="Documents">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Seznam · List</div>
      <h2 style="margin-top:.3rem">
        {viewMode === 'all' ? 'Doklady · Documents' : 'Brzy expiruje · Expiring soon'}
      </h2>
    </div>
    <span class="hint">
      {viewMode === 'all'
        ? 'Badges use the same 14-day window as Life overview.'
        : 'Fed by GET /life/documents/expiring?days=14.'}
    </span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if viewMode === 'expiring'}
      {#if expiring.length === 0}
        <p class="muted" style="padding:1rem 0">No documents expire in the next 14 days.</p>
      {:else}
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr><th>Název · Title</th><th>Druh · Kind</th><th>Platnost do · Expires</th><th>Dní · Days</th><th></th></tr>
            </thead>
            <tbody>
              {#each expiring as doc (doc.id)}
                {@const badge = expiryBadge(doc.expires_on)}
                <tr>
                  <td><strong>{doc.title}</strong></td>
                  <td><span class="badge">{documentKindLabel(doc.kind)}</span></td>
                  <td class="mono dates">{doc.expires_on}</td>
                  <td><span class={badge.className}>{badge.label}</span></td>
                  <td class="actions">
                    <button
                      class="btn btn-sm btn-ghost"
                      type="button"
                      aria-label={`Delete ${doc.title}`}
                      disabled={busy === `delete-${doc.id}`}
                      onclick={() => void remove(doc.id)}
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
    {:else if documents.length === 0}
      <p class="muted" style="padding:1rem 0">No documents match this filter.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Název · Title</th><th>Druh · Kind</th><th>Vydavatel · Issuer</th>
              <th>Platnost · Validity</th><th>Soubor · File</th><th></th>
            </tr>
          </thead>
          <tbody>
            {#each documents as doc (doc.id)}
              {@const badge = expiryBadge(doc.expires_on)}
              <tr>
                <td>
                  <strong>{doc.title}</strong>
                  {#if doc.reference}<div class="muted small">Ref: {doc.reference}</div>{/if}
                  {#if doc.notes}<div class="muted small wrap">{doc.notes}</div>{/if}
                </td>
                <td><span class="badge">{documentKindLabel(doc.kind)}</span></td>
                <td>{doc.issuer ?? '—'}</td>
                <td>
                  <div class="validity">
                    <span class="mono dates">{doc.issued_on ?? '—'} → {doc.expires_on ?? '—'}</span>
                    <span class={badge.className}>{badge.label}</span>
                  </div>
                </td>
                <td class="mono dates">{doc.file_path ?? '—'}</td>
                <td class="actions">
                  <button
                    class="btn btn-sm btn-ghost"
                    type="button"
                    aria-label={`Delete ${doc.title}`}
                    disabled={busy === `delete-${doc.id}`}
                    onclick={() => void remove(doc.id)}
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

  .segmented {
    display: flex;
    gap: 0.25rem;
  }

  .count {
    opacity: 0.7;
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

  .field.wide {
    grid-column: 1 / -1;
  }

  .validity {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.2rem;
    white-space: nowrap;
  }

  .dates {
    color: rgb(var(--muted));
    font-size: 0.62rem;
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
</style>
