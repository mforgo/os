<script lang="ts">
  import { monthGrid } from '../time';
  import type { MonthGridItem } from '../types';

  interface Props {
    anchor: string;
    today: string;
    items?: MonthGridItem[];
    label?: string;
    onitem?: (item: MonthGridItem) => void;
    onday?: (day: string) => void;
  }

  let {
    anchor,
    today,
    items = [],
    label = 'Month grid',
    onitem,
    onday,
  }: Props = $props();

  const weekdays = ['Po', 'Út', 'St', 'Čt', 'Pá', 'So', 'Ne'];

  let cells = $derived(monthGrid(anchor));
  let byDay = $derived.by(() => {
    const map = new Map<string, MonthGridItem[]>();
    for (const item of items) {
      if (!item.day) continue;
      map.set(item.day, [...(map.get(item.day) ?? []), item]);
    }
    return map;
  });

  function dayNumber(day: string): number {
    return Number(day.slice(8)) || 0;
  }
</script>

<div class="month-grid" aria-label={label}>
  <div class="weekday-row">
    {#each weekdays as weekday (weekday)}
      <span class="weekday">{weekday}</span>
    {/each}
  </div>
  <div class="day-grid">
    {#each cells as cell (cell.day)}
      <div class="day-cell" class:outside={!cell.inMonth} class:today={cell.day === today}>
        <button
          class="day-number"
          type="button"
          aria-label={`Open ${cell.day}`}
          onclick={() => onday?.(cell.day)}
        >
          {dayNumber(cell.day)}
        </button>
        {#each (byDay.get(cell.day) ?? []).slice(0, 3) as item (item.id)}
          <button
            class="month-item"
            type="button"
            style:border-left-color={item.accent ?? 'rgb(var(--sage))'}
            title={`${item.meta ? `${item.meta} · ` : ''}${item.label}`}
            onclick={() => onitem?.(item)}
          >
            {#if item.meta}<span class="item-meta mono">{item.meta}</span>{/if}
            <strong>{item.label}</strong>
          </button>
        {/each}
        {#if (byDay.get(cell.day)?.length ?? 0) > 3}
          <span class="more">+{(byDay.get(cell.day)?.length ?? 0) - 3}</span>
        {/if}
      </div>
    {/each}
  </div>
</div>

<style>
  .month-grid {
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 0.65rem;
    background: rgb(var(--surface));
  }

  .weekday-row,
  .day-grid {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 1px;
  }

  .weekday-row {
    border-bottom: 1px solid rgb(var(--line) / 0.7);
    background: rgb(var(--surface) / 0.6);
  }

  .weekday {
    padding: 0.4rem 0.45rem;
    color: rgb(var(--muted));
    font-size: 0.65rem;
    text-transform: uppercase;
  }

  .day-cell {
    display: flex;
    min-width: 0;
    min-height: 5.4rem;
    flex-direction: column;
    gap: 0.2rem;
    padding: 0.3rem;
    border-right: 1px solid rgb(var(--line) / 0.45);
    border-bottom: 1px solid rgb(var(--line) / 0.45);
  }

  .day-cell:nth-child(7n) {
    border-right: 0;
  }

  .day-cell.outside {
    opacity: 0.45;
  }

  .day-cell.today {
    background: rgb(var(--accent-soft) / 0.4);
  }

  .day-number {
    align-self: flex-start;
    padding: 0.05rem 0.25rem;
    border-radius: 0.3rem;
    color: rgb(var(--muted));
    font-size: 0.7rem;
  }

  .day-cell.today .day-number {
    color: rgb(var(--accent));
    font-weight: 650;
  }

  .month-item {
    display: flex;
    min-width: 0;
    flex-direction: column;
    gap: 0.05rem;
    padding: 0.2rem 0.3rem;
    border: 1px solid rgb(var(--line) / 0.6);
    border-left: 3px solid rgb(var(--sage));
    border-radius: 0.3rem;
    background: rgb(var(--paper));
    text-align: left;
  }

  .month-item:hover {
    border-color: rgb(var(--accent) / 0.5);
  }

  .month-item strong {
    overflow: hidden;
    font-size: 0.64rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .item-meta {
    color: rgb(var(--muted));
    font-size: 0.55rem;
  }

  .more {
    padding-left: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.58rem;
  }

  @media (max-width: 900px) {
    .day-cell {
      min-height: 4.2rem;
    }

    .item-meta {
      display: none;
    }
  }
</style>
