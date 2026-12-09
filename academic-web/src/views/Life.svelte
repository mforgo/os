<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import LifeTabs from '../lib/components/LifeTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { birthdayLabel, documentKindLabel, dueBadge, expiryBadge, maintenanceTargetLabel } from '../lib/life';
  import type {
    BirthdayAlert,
    Contact,
    Document,
    DueMaintenanceRule,
    ExpiringDocument,
    InventoryItem,
    MaintenanceRule,
  } from '../lib/types';

  let contacts = $state<Contact[]>([]);
  let documents = $state<Document[]>([]);
  let inventory = $state<InventoryItem[]>([]);
  let rules = $state<MaintenanceRule[]>([]);
  let birthdays = $state<BirthdayAlert[]>([]);
  let expiring = $state<ExpiringDocument[]>([]);
  let dueRules = $state<DueMaintenanceRule[]>([]);
  let loading = $state(true);
  let error = $state('');
  let reloadToken = $state(0);

  const activeRules = $derived(rules.filter((rule) => rule.enabled).length);
  const alertCount = $derived(birthdays.length + expiring.length + dueRules.length);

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
      loadPart(() => api.listContacts(), (value) => (contacts = value.contacts ?? [])),
      loadPart(() => api.listDocuments(), (value) => (documents = value.documents ?? [])),
      loadPart(() => api.listInventory(), (value) => (inventory = value.items ?? [])),
      loadPart(() => api.listMaintenance(), (value) => (rules = value.rules ?? [])),
      loadPart(() => api.listBirthdays(14), (value) => (birthdays = value.birthdays ?? [])),
      loadPart(
        () => api.listExpiringDocuments(14),
        (value) => (expiring = value.documents ?? []),
      ),
      loadPart(() => api.listDueMaintenance(14), (value) => (dueRules = value.rules ?? [])),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void load();
  });
</script>

<PageHeader
  eyebrow="Život · Life"
  title="Život."
  lede="People, papers, possessions and the maintenance that keeps them useful — one quiet 14-day scan."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/life/contacts">
    <Icon name="plus" size={15} />
    Nový kontakt · Add contact
  </a>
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

<section class="grid grid-4 stats" aria-label="Life at a glance">
  <div class="panel stat">
    <div class="eyebrow">Kontakty · Contacts</div>
    <strong>{loading ? '—' : contacts.length}</strong>
    <span class="muted">Birthdays and contact cadence</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Doklady · Documents</div>
    <strong>{loading ? '—' : documents.length}</strong>
    <span class="muted">{expiring.length} expiring in 14 days</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Majetek · Inventory</div>
    <strong>{loading ? '—' : inventory.length}</strong>
    <span class="muted">Valuable things and warranties</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Údržba · Maintenance</div>
    <strong>{loading ? '—' : rules.length}</strong>
    <span class="muted">{activeRules} active · {dueRules.length} due soon</span>
  </div>
</section>

<section class="panel" aria-label="14-day alerts">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Připomínky · Alerts</div>
      <h2 style="margin-top:.3rem">Dalších 14 dní · Next 14 days</h2>
    </div>
    <span class="badge" class:badge-amber={alertCount > 0}>{alertCount} items</span>
  </div>
  <div class="panel-body alert-grid">
    <div class="alert-column">
      <div class="row-between alert-title">
        <span><Icon name="spark" size={14} /> Narozeniny · Birthdays</span>
        <a class="btn btn-sm btn-ghost" href="#/life/contacts">{birthdays.length}</a>
      </div>
      {#if loading}
        <div class="skeleton" style="height:6rem"></div>
      {:else if birthdays.length === 0}
        <p class="muted">No birthdays in the next 14 days.</p>
      {:else}
        {#each birthdays as entry (entry.contact_id)}
          <div class="alert-row">
            <span>{birthdayLabel(entry)}</span>
            <a class="btn btn-sm btn-ghost" href="#/life/contacts" aria-label={`Open ${entry.name}`}>
              <Icon name="chevron-right" size={13} />
            </a>
          </div>
        {/each}
      {/if}
    </div>

    <div class="alert-column">
      <div class="row-between alert-title">
        <span><Icon name="file" size={14} /> Expirace · Expiries</span>
        <a class="btn btn-sm btn-ghost" href="#/life/documents">{expiring.length}</a>
      </div>
      {#if loading}
        <div class="skeleton" style="height:6rem"></div>
      {:else if expiring.length === 0}
        <p class="muted">No documents expiring soon.</p>
      {:else}
        {#each expiring as doc (doc.id)}
          {@const badge = expiryBadge(doc.expires_on)}
          <div class="alert-row">
            <div class="alert-copy">
              <strong>{doc.title}</strong>
              <span class="muted">{documentKindLabel(doc.kind)} · {doc.expires_on}</span>
            </div>
            <span class={badge.className}>{badge.label}</span>
          </div>
        {/each}
      {/if}
    </div>

    <div class="alert-column">
      <div class="row-between alert-title">
        <span><Icon name="clock" size={14} /> Údržba · Maintenance</span>
        <a class="btn btn-sm btn-ghost" href="#/life/maintenance">{dueRules.length}</a>
      </div>
      {#if loading}
        <div class="skeleton" style="height:6rem"></div>
      {:else if dueRules.length === 0}
        <p class="muted">Nothing due in the next 14 days.</p>
      {:else}
        {#each dueRules as rule (rule.id)}
          {@const badge = dueBadge(rule.next_due_on)}
          <div class="alert-row">
            <div class="alert-copy">
              <strong>{rule.title}</strong>
              <span class="muted">{maintenanceTargetLabel(rule.target_type)} · {rule.next_due_on}</span>
            </div>
            <span class={badge.className}>{badge.label}</span>
          </div>
        {/each}
      {/if}
    </div>
  </div>
</section>

<section class="grid grid-4 section-links" aria-label="Life sections">
  <a class="panel link-card" href="#/life/contacts">
    <Icon name="history" size={18} />
    <strong>Kontakty · Contacts</strong>
    <span class="muted">Cadence, gifts and interaction history</span>
  </a>
  <a class="panel link-card" href="#/life/documents">
    <Icon name="file" size={18} />
    <strong>Doklady · Documents</strong>
    <span class="muted">IDs, insurance and expiry reminders</span>
  </a>
  <a class="panel link-card" href="#/life/inventory">
    <Icon name="archive" size={18} />
    <strong>Majetek · Inventory</strong>
    <span class="muted">What you own, where it is, what it cost</span>
  </a>
  <a class="panel link-card" href="#/life/maintenance">
    <Icon name="clock" size={18} />
    <strong>Údržba · Maintenance</strong>
    <span class="muted">Recurring care for home, car and gear</span>
  </a>
</section>

<style>
  .stats {
    margin: 1rem 0;
  }

  .stat {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 1rem 1.1rem;
  }

  .stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.6rem;
    font-weight: 500;
    line-height: 1.15;
  }

  .stat .muted {
    font-size: 0.66rem;
  }

  .alert-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1.25rem;
  }

  .alert-column {
    min-width: 0;
  }

  .alert-title {
    margin-bottom: 0.5rem;
    color: rgb(var(--muted));
    font-size: 0.72rem;
    font-weight: 600;
  }

  .alert-title span {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
  }

  .alert-column > p {
    font-size: 0.74rem;
  }

  .alert-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
    font-size: 0.74rem;
  }

  .alert-row:last-child {
    border-bottom: 0;
  }

  .alert-copy {
    display: flex;
    flex-direction: column;
    min-width: 0;
    line-height: 1.3;
  }

  .alert-copy .muted {
    font-size: 0.62rem;
  }

  .section-links {
    margin-top: 1rem;
  }

  .link-card {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    padding: 1rem 1.1rem;
    transition: transform 150ms ease;
  }

  .link-card:hover {
    transform: translateY(-2px);
  }

  .link-card > :global(svg) {
    color: rgb(var(--accent));
  }

  .link-card .muted {
    font-size: 0.66rem;
  }

  @media (max-width: 1100px) {
    .alert-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
