<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import BodyTabs from '../lib/components/BodyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, formatDateTime } from '../lib/format';
  import { nutritionTotals } from '../lib/body';
  import type { BodyFood, BodyMeal, BodyNutritionEntry } from '../lib/types';

  const meals: BodyMeal[] = ['breakfast', 'lunch', 'dinner', 'snack', 'other'];

  function nowLocal(): string {
    const now = new Date(Date.now() - new Date().getTimezoneOffset() * 60_000);
    return now.toISOString().slice(0, 16);
  }

  let mealFilter = $state('');
  let from = $state('');
  let to = $state('');
  let limit = $state(100);
  let entries = $state<BodyNutritionEntry[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let newMeal = $state<BodyMeal>('lunch');
  let newDescription = $state('');
  let newEaten = $state(nowLocal());
  let newQuantity = $state('');
  let newKcal = $state('');
  let newProtein = $state('');
  let newCarbs = $state('');
  let newFat = $state('');
  let newFoodRef = $state('');

  let foodQuery = $state('');
  let foods = $state<BodyFood[]>([]);
  let foodSearched = $state(false);

  // Narrow immediately on filter changes; the API also accepts `meal` on reload.
  const visibleEntries = $derived(
    mealFilter ? entries.filter((entry) => entry.meal === mealFilter) : entries,
  );
  const totals = $derived(nutritionTotals(visibleEntries));

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listBodyNutrition({
        meal: (mealFilter || undefined) as BodyMeal | undefined,
        from: from || undefined,
        to: to || undefined,
        limit,
      });
      entries = [...(result.entries ?? [])].sort((a, b) => b.eaten_at.localeCompare(a.eaten_at));
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    void reloadToken;
    void mealFilter;
    void from;
    void to;
    void limit;
    void load();
  });

  async function searchFoods(): Promise<void> {
    if (!foodQuery.trim()) return;
    busy = 'foods';
    error = '';
    try {
      const result = await api.searchBodyFoods(foodQuery.trim());
      foods = result.foods ?? [];
      foodSearched = true;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  function useFood(food: BodyFood): void {
    newDescription = food.brand ? `${food.brand} · ${food.name}` : food.name;
    newQuantity = '100';
    newKcal = food.kcal_100g != null ? String(food.kcal_100g) : '';
    newProtein = food.protein_100g != null ? String(food.protein_100g) : '';
    newCarbs = food.carbs_100g != null ? String(food.carbs_100g) : '';
    newFat = food.fat_100g != null ? String(food.fat_100g) : '';
    newFoodRef = food.ref;
    foods = [];
    foodQuery = '';
  }

  async function addEntry(): Promise<void> {
    if (!newDescription.trim()) return;
    busy = 'add';
    error = '';
    try {
      await api.createBodyNutrition({
        meal: newMeal,
        description: newDescription.trim(),
        eaten_at: newEaten ? new Date(newEaten).toISOString() : undefined,
        quantity_g: Number(newQuantity) || null,
        kcal: Number(newKcal) || null,
        protein_g: Number(newProtein) || null,
        carbs_g: Number(newCarbs) || null,
        fat_g: Number(newFat) || null,
        food_ref: newFoodRef.trim() || null,
      });
      newDescription = '';
      newQuantity = '';
      newKcal = '';
      newProtein = '';
      newCarbs = '';
      newFat = '';
      newFoodRef = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(entry: BodyNutritionEntry): Promise<void> {
    busy = `delete-${entry.id}`;
    error = '';
    try {
      await api.deleteBodyNutrition(entry.id);
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }
</script>

<PageHeader
  eyebrow="Tělo · Body"
  title="Výživa."
  lede="Kcal and macros per entry, with offline food-cache lookup. Manual entry is always one form; barcode sync enriches later."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/body">
    <Icon name="chart" size={15} />
    Přehled
  </a>
</PageHeader>

<BodyTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

<section class="grid grid-4 facts" aria-label="Nutrition totals">
  <div class="panel fact"><div class="eyebrow">Energy</div><strong>{Math.round(totals.kcal)} kcal</strong></div>
  <div class="panel fact"><div class="eyebrow">Protein</div><strong>{Math.round(totals.protein_g)} g</strong></div>
  <div class="panel fact"><div class="eyebrow">Carbs</div><strong>{Math.round(totals.carbs_g)} g</strong></div>
  <div class="panel fact"><div class="eyebrow">Fat</div><strong>{Math.round(totals.fat_g)} g</strong></div>
</section>

<div class="nutrition-grid">
  <section class="panel" aria-label="Quick add nutrition">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nový záznam · New entry</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Description"
          placeholder="Co jsi snědl(a)? · Description…"
          bind:value={newDescription}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addEntry();
          }}
        />
        <select class="select compact" aria-label="Meal" bind:value={newMeal}>
          {#each meals as meal (meal)}<option value={meal}>{meal}</option>{/each}
        </select>
      </div>
      <div class="inline-form">
        <input class="input datetime" type="datetime-local" aria-label="Eaten at" bind:value={newEaten} />
        <input class="input short" type="number" aria-label="Quantity in grams" placeholder="g" bind:value={newQuantity} />
      </div>
      <div class="inline-form">
        <input class="input short" type="number" aria-label="Kcal" placeholder="kcal" bind:value={newKcal} />
        <input class="input short" type="number" aria-label="Protein grams" placeholder="P g" bind:value={newProtein} />
        <input class="input short" type="number" aria-label="Carbs grams" placeholder="C g" bind:value={newCarbs} />
        <input class="input short" type="number" aria-label="Fat grams" placeholder="F g" bind:value={newFat} />
      </div>
      <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newDescription.trim()} onclick={addEntry}>
        <Icon name="plus" size={14} />
        Přidat jídlo
      </button>
      <div class="divider"></div>
      <div class="eyebrow">Food cache · Offline lookup</div>
      <div class="inline-form">
        <input
          class="input"
          type="search"
          aria-label="Search cached foods"
          placeholder="Název nebo značka · Food name…"
          bind:value={foodQuery}
          onkeydown={(event) => {
            if (event.key === 'Enter') void searchFoods();
          }}
        />
        <button class="btn btn-secondary btn-sm" type="button" disabled={busy === 'foods' || !foodQuery.trim()} onclick={() => void searchFoods()}>
          <Icon name="search" size={14} />
          Find
        </button>
      </div>
      {#if foods.length > 0}
        <div class="food-results">
          {#each foods as food (food.ref)}
            <button class="food-result" type="button" onclick={() => useFood(food)}>
              <strong>{food.name}</strong>
              <span class="muted">{food.brand ?? '—'} · {food.kcal_100g ?? '—'} kcal/100 g</span>
            </button>
          {/each}
        </div>
      {:else if foodSearched}
        <p class="hint">Cache is empty — nothing synced yet. Enter the macros manually.</p>
      {/if}
      {#if newFoodRef}<p class="hint">food_ref: {newFoodRef}</p>{/if}
    </div>
  </section>

  <section class="panel" aria-label="Nutrition filters">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Filtry · Filters</div>
        <h2 style="margin-top:.3rem">Historie · History</h2>
      </div>
      <span class="badge">{visibleEntries.length}</span>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <select class="select" aria-label="Meal filter" bind:value={mealFilter}>
          <option value="">Všechna jídla · All meals</option>
          {#each meals as meal (meal)}<option value={meal}>{meal}</option>{/each}
        </select>
        <select class="select compact" aria-label="Limit" bind:value={limit}>
          <option value={50}>50</option>
          <option value={100}>100</option>
          <option value={200}>200</option>
        </select>
      </div>
      <div class="inline-form">
        <input class="input date" type="date" aria-label="From date" bind:value={from} />
        <span class="muted">–</span>
        <input class="input date" type="date" aria-label="To date" bind:value={to} />
      </div>
      <p class="hint">Totals above cover the loaded entries only. The overview uses the summary endpoint.</p>
    </div>
  </section>
</div>

<section class="panel" aria-label="Nutrition log">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Jídelníček · Log</div>
      <h2 style="margin-top:.3rem">Záznamy · {visibleEntries.length}</h2>
    </div>
    <span class="badge badge-sage">{Math.round(totals.kcal)} kcal</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if visibleEntries.length === 0}
      <p class="muted" style="padding:1rem 0">No nutrition entries in this range.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>When</th><th>Meal</th><th>Description</th><th class="num">g</th>
              <th class="num">kcal</th><th class="num">P</th><th class="num">C</th><th class="num">F</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {#each visibleEntries as entry (entry.id)}
              <tr>
                <td class="mono">{formatDate(entry.eaten_at)} · {formatDateTime(entry.eaten_at).split(', ').pop()}</td>
                <td><span class="badge">{entry.meal}</span></td>
                <td>
                  <strong>{entry.description}</strong>
                  {#if entry.food_ref}<span class="muted ref"> · {entry.food_ref}</span>{/if}
                </td>
                <td class="num mono">{entry.quantity_g ?? '—'}</td>
                <td class="num mono">{entry.kcal ?? '—'}</td>
                <td class="num mono">{entry.protein_g ?? '—'}</td>
                <td class="num mono">{entry.carbs_g ?? '—'}</td>
                <td class="num mono">{entry.fat_g ?? '—'}</td>
                <td>
                  <button class="btn btn-sm btn-ghost" type="button" disabled={busy === `delete-${entry.id}`} onclick={() => void remove(entry)}>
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
  .facts {
    margin-bottom: 1rem;
  }

  .fact {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 0.9rem 1.1rem;
  }

  .fact strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.5rem;
    font-weight: 500;
  }

  .nutrition-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
    margin-bottom: 1rem;
  }

  .inline-form {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.55rem;
  }

  .inline-form .input:first-child,
  .inline-form .select:first-child {
    flex: 1;
    min-width: 0;
  }

  .inline-form .short {
    width: 6rem;
  }

  .inline-form .compact {
    width: 7rem;
  }

  .inline-form .datetime {
    width: 13rem;
  }

  .inline-form .date {
    width: 11rem;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .divider {
    margin: 1rem 0;
    border-top: 1px solid rgb(var(--line) / 0.6);
  }

  .food-results {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    margin-top: 0.5rem;
  }

  .food-result {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    padding: 0.5rem 0.6rem;
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 0.5rem;
    text-align: left;
    cursor: pointer;
    font-size: 0.75rem;
  }

  .food-result:hover {
    border-color: rgb(var(--accent));
    background: rgb(var(--accent) / 0.05);
  }

  .food-result .muted {
    font-size: 0.62rem;
  }

  .ref {
    font-size: 0.66rem;
  }

  @media (max-width: 1100px) {
    .nutrition-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
