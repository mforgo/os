<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import LifeTabs from '../lib/components/LifeTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatMoney, majorToMinor } from '../lib/money';
  import { warrantyBadge } from '../lib/life';
  import type { InventoryItem } from '../lib/types';

  let categoryFilter = $state('');
  let q = $state('');
  let items = $state<InventoryItem[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let addOpen = $state(false);
  let newName = $state('');
  let newCategory = $state('');
  let newLocation = $state('');
  let newSerial = $state('');
  let newPurchasedOn = $state('');
  let newPrice = $state('');
  let newCurrency = $state('CZK');
  let newWarrantyUntil = $state('');
  let newDocumentId = $state('');
  let newNotes = $state('');

  function optionalInt(value: string): number | null {
    if (!value.trim()) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) && parsed >= 1 ? Math.trunc(parsed) : null;
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listInventory({
        category: categoryFilter.trim() || undefined,
        q: q.trim() || undefined,
      });
      items = result.items ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    void reloadToken;
    void categoryFilter;
    void q;
    void load();
  });

  async function add(): Promise<void> {
    if (!newName.trim()) return;
    busy = 'add';
    error = '';
    try {
      await api.createInventoryItem({
        name: newName.trim(),
        category: newCategory.trim() || null,
        location: newLocation.trim() || null,
        serial: newSerial.trim() || null,
        purchased_on: newPurchasedOn || null,
        price_minor: newPrice.trim() ? majorToMinor(Number(newPrice)) : null,
        currency: newCurrency.trim().toUpperCase() || 'CZK',
        warranty_until: newWarrantyUntil || null,
        document_id: optionalInt(newDocumentId),
        notes: newNotes.trim() || null,
      });
      newName = '';
      newCategory = '';
      newLocation = '';
      newSerial = '';
      newPurchasedOn = '';
      newPrice = '';
      newWarrantyUntil = '';
      newDocumentId = '';
      newNotes = '';
      addOpen = false;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(item: InventoryItem): Promise<void> {
    busy = `delete-${item.id}`;
    error = '';
    try {
      await api.deleteInventoryItem(item.id);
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
  title="Majetek."
  lede="Everything valuable in one place — where it lives, what it cost and how long the warranty lasts."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={() => (addOpen = !addOpen)}>
    <Icon name="plus" size={15} />
    Nová položka · Add item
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
  <section class="panel" aria-label="Quick add inventory item">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nová položka · New item</h2>
      </div>
      <button class="icon-btn" type="button" aria-label="Close form" onclick={() => (addOpen = false)}>
        <Icon name="x" size={16} />
      </button>
    </div>
    <div class="panel-body">
      <div class="form-grid">
        <div class="field">
          <span class="label">Název · Name *</span>
          <input class="input" type="text" aria-label="Item name" placeholder="Název · Name" bind:value={newName} />
        </div>
        <div class="field">
          <span class="label">Kategorie · Category</span>
          <input class="input" type="text" aria-label="Item category" placeholder="electronics · vehicle · …" bind:value={newCategory} />
        </div>
        <div class="field">
          <span class="label">Umístění · Location</span>
          <input class="input" type="text" aria-label="Location" placeholder="Location" bind:value={newLocation} />
        </div>
        <div class="field">
          <span class="label">Sériové číslo · Serial</span>
          <input class="input" type="text" aria-label="Serial" placeholder="Serial" bind:value={newSerial} />
        </div>
        <div class="field">
          <span class="label">Koupeno · Purchased on</span>
          <input class="input" type="date" aria-label="Purchased on" bind:value={newPurchasedOn} />
        </div>
        <div class="field">
          <span class="label">Cena · Price (major units)</span>
          <input class="input" type="number" step="0.01" aria-label="Price" placeholder="24999.00" bind:value={newPrice} />
        </div>
        <div class="field">
          <span class="label">Měna · Currency</span>
          <input class="input" type="text" aria-label="Currency" placeholder="CZK" bind:value={newCurrency} />
        </div>
        <div class="field">
          <span class="label">Záruka do · Warranty until</span>
          <input class="input" type="date" aria-label="Warranty until" bind:value={newWarrantyUntil} />
        </div>
        <div class="field">
          <span class="label">Doklad ID · Document ID</span>
          <input class="input" type="number" min="1" aria-label="Document ID" placeholder="Optional" bind:value={newDocumentId} />
        </div>
        <div class="field wide">
          <span class="label">Poznámky · Notes</span>
          <input class="input" type="text" aria-label="Notes" placeholder="Notes" bind:value={newNotes} />
        </div>
      </div>
      <div class="form-actions">
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newName.trim()} onclick={() => void add()}>
          <Icon name="plus" size={14} />
          Přidat · Add
        </button>
        <span class="hint">Enter the price in major units; the API stores integer minor units.</span>
      </div>
    </div>
  </section>
{/if}

<section class="panel" aria-label="Inventory filters">
  <div class="panel-body filters">
    <input class="input category" type="text" aria-label="Category filter" placeholder="Kategorie · Category…" bind:value={categoryFilter} />
    <input class="input" type="search" aria-label="Search inventory" placeholder="Hledat · Search…" bind:value={q} />
    <span class="badge">{items.length} items</span>
  </div>
</section>

<section class="panel" aria-label="Inventory items">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Seznam · List</div>
      <h2 style="margin-top:.3rem">Majetek · {items.length}</h2>
    </div>
    <span class="hint">Prices are formatted from minor units; warranties use the 14-day warning window.</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if items.length === 0}
      <p class="muted" style="padding:1rem 0">No inventory items match these filters.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Název · Name</th><th>Umístění · Location</th><th>Sériové číslo</th>
              <th>Koupeno · Bought</th><th>Cena · Price</th><th>Záruka · Warranty</th><th></th>
            </tr>
          </thead>
          <tbody>
            {#each items as item (item.id)}
              {@const badge = warrantyBadge(item.warranty_until)}
              <tr>
                <td>
                  <strong>{item.name}</strong>
                  {#if item.category}<span class="badge">{item.category}</span>{/if}
                  {#if item.notes}<div class="muted small wrap">{item.notes}</div>{/if}
                  {#if item.document_id}<div class="muted small">Doklad #{item.document_id}</div>{/if}
                </td>
                <td>{item.location ?? '—'}</td>
                <td class="mono dates">{item.serial ?? '—'}</td>
                <td class="mono dates">{item.purchased_on ?? '—'}</td>
                <td class="mono price">{formatMoney(item.price_minor, item.currency || 'CZK')}</td>
                <td>
                  <div class="validity">
                    <span class="mono dates">{item.warranty_until ?? '—'}</span>
                    <span class={badge.className}>{badge.label}</span>
                  </div>
                </td>
                <td class="actions">
                  <button
                    class="btn btn-sm btn-ghost"
                    type="button"
                    aria-label={`Delete ${item.name}`}
                    disabled={busy === `delete-${item.id}`}
                    onclick={() => void remove(item)}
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

  .filters .category {
    width: 14rem;
  }

  .filters .input[type='search'] {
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

  .dates,
  .price {
    color: rgb(var(--muted));
    font-size: 0.62rem;
    white-space: nowrap;
  }

  .price {
    color: rgb(var(--ink));
    font-size: 0.68rem;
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
