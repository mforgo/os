<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import MonthGrid from '../lib/components/MonthGrid.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import { api, errorMessage } from '../lib/api';
  import { toDayKey } from '../lib/format';
  import { router } from '../lib/router.svelte';
  import { addDays, addMonths, eventDay, eventTime, formatClock, monthGrid, monthKey, weekStart } from '../lib/time';
  import type { AgendaDay, CalendarEvent, FreeSlot, MonthGridItem, TimeCalendar } from '../lib/types';

  type View = 'agenda' | 'week' | 'month' | 'day';
  const views: { id: View; path: string; label: string }[] = [
    { id: 'agenda', path: '/calendar', label: 'Agenda' },
    { id: 'week', path: '/calendar/week', label: 'Týden · Week' },
    { id: 'month', path: '/calendar/month', label: 'Měsíc · Month' },
    { id: 'day', path: '/calendar/day', label: 'Den · Day' },
  ];

  const today = toDayKey(new Date());
  let anchor = $state(today);
  let view = $derived<View>(viewFromPath(router.current.path));
  let calendars = $state<TimeCalendar[]>([]);
  let agendaDays = $state<AgendaDay[]>([]);
  let events = $state<CalendarEvent[]>([]);
  let slots = $state<FreeSlot[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let syncNote = $state('');
  let reloadToken = $state(0);

  let calendarFilter = $state('');
  let searchInput = $state('');
  let query = $state('');
  let newTitle = $state('');
  let newTime = $state('09:00');
  let newDuration = $state(60);
  let newCalendarId = $state<number | null>(null);
  let newCalendarName = $state('');

  function viewFromPath(path: string): View {
    if (path === '/calendar/week') return 'week';
    if (path === '/calendar/month') return 'month';
    if (path === '/calendar/day') return 'day';
    return 'agenda';
  }

  const calendarMap = $derived(new Map(calendars.map((calendar) => [calendar.id, calendar])));
  const localCalendars = $derived(
    calendars.filter((calendar) => calendar.source === 'local' && calendar.enabled !== false),
  );
  const visibleEvents = $derived(
    events
      .filter((event) => !calendarFilter || String(event.calendar_id) === calendarFilter)
      .filter((event) => eventMatches(event))
      .sort((a, b) => (a.start_at ?? a.start_date ?? '').localeCompare(b.start_at ?? b.start_date ?? '')),
  );
  const agendaView = $derived(
    agendaDays.map((day) => ({
      ...day,
      events: day.events.filter((event) => eventMatches(event)),
    })),
  );
  const weekDays = $derived.by(() => {
    const start = weekStart(anchor);
    return Array.from({ length: 7 }, (_, index) => addDays(start, index));
  });
  const weekEventMap = $derived.by(() => {
    const map = new Map<string, CalendarEvent[]>();
    for (const day of weekDays) map.set(day, visibleEvents.filter((event) => eventDay(event) === day));
    return map;
  });
  const monthItems = $derived<MonthGridItem[]>(
    visibleEvents.map((event) => ({
      id: event.id,
      day: eventDay(event),
      label: event.title,
      meta: event.all_day ? 'all day' : formatClock(event.start_at),
      accent: calendarColor(event.calendar_id),
    })),
  );
  const dayEvents = $derived(visibleEvents.filter((event) => eventDay(event) === anchor));
  const allDayEvents = $derived(dayEvents.filter((event) => event.all_day));
  const timedEvents = $derived(dayEvents.filter((event) => !event.all_day));
  const hourGroups = $derived.by(() => {
    const groups = new Map<number, CalendarEvent[]>();
    for (const event of timedEvents) {
      const hour = startHour(event);
      groups.set(hour, [...(groups.get(hour) ?? []), event]);
    }
    return [...groups.entries()].sort(([a], [b]) => a - b);
  });

  function eventMatches(event: CalendarEvent): boolean {
    if (calendarFilter && String(event.calendar_id) !== calendarFilter) return false;
    const term = query.trim().toLocaleLowerCase();
    if (!term) return true;
    return [event.title, event.description, event.location]
      .filter((value): value is string => Boolean(value))
      .some((value) => value.toLocaleLowerCase().includes(term));
  }

  function calendarName(id: number): string {
    return calendarMap.get(id)?.name ?? `Kalendář ${id}`;
  }

  function calendarColor(id: number): string {
    return calendarMap.get(id)?.color ?? 'rgb(var(--sage))';
  }

  function startHour(event: CalendarEvent): number {
    if (!event.start_at) return 0;
    const date = new Date(event.start_at);
    return Number.isNaN(date.getTime()) ? 0 : date.getHours();
  }

  function pad(value: number): string {
    return String(value).padStart(2, '0');
  }

  function dayHeading(day: string): string {
    const date = new Date(`${day}T12:00:00`);
    return Number.isNaN(date.getTime())
      ? day
      : new Intl.DateTimeFormat(undefined, { weekday: 'long', day: 'numeric', month: 'long' }).format(date);
  }

  function shortWeekday(day: string): string {
    const date = new Date(`${day}T12:00:00`);
    return Number.isNaN(date.getTime())
      ? day
      : new Intl.DateTimeFormat(undefined, { weekday: 'short' }).format(date);
  }

  function monthHeading(day: string): string {
    const date = new Date(`${day}T12:00:00`);
    return Number.isNaN(date.getTime())
      ? day
      : new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric' }).format(date);
  }

  function monthBounds(): { from: string; to: string } {
    const grid = monthGrid(anchor);
    const from = grid[0]?.day ?? `${monthKey(anchor)}-01`;
    const to = grid.at(-1)?.day ?? from;
    return { from: `${from}T00:00:00`, to: `${to}T23:59:59` };
  }

  function range(): { from: string; to: string } {
    if (view === 'month') return monthBounds();
    const start = view === 'week' ? weekStart(anchor) : anchor;
    const end = view === 'week' ? addDays(start, 6) : view === 'agenda' ? addDays(anchor, 6) : anchor;
    return { from: `${start}T00:00:00`, to: `${end}T23:59:59` };
  }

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
    const bounds = range();
    const calendarRequest = loadPart(
      () => api.listCalendars(),
      (value) => {
        calendars = value.calendars;
        const firstLocal = value.calendars.find((calendar) => calendar.source === 'local');
        if (newCalendarId === null && firstLocal) newCalendarId = firstLocal.id;
      },
    );
    if (view === 'agenda') {
      await Promise.all([
        calendarRequest,
        loadPart(() => api.getAgenda(anchor, 7), (value) => (agendaDays = value.days ?? [])),
      ]);
    } else {
      const eventRequest = loadPart(
        () => api.listEvents({ from: bounds.from, to: bounds.to, q: query.trim() || undefined }),
        (value) => (events = value.events ?? []),
      );
      const slotRequest =
        view === 'day'
          ? loadPart(
              () => api.getFreeSlots(bounds.from, bounds.to, 30),
              (value) => (slots = value.slots ?? []),
            )
          : Promise.resolve();
      await Promise.all([calendarRequest, eventRequest, slotRequest]);
    }
    loading = false;
  }

  // The URL drives the view; date/search changes and the Refresh button all
  // funnel through one loader so the three views never show stale ranges.
  $effect(() => {
    void reloadToken;
    void view;
    void anchor;
    void query;
    void load();
  });

  function move(delta: number): void {
    if (view === 'month') {
      anchor = addMonths(anchor, delta);
      return;
    }
    anchor = addDays(anchor, view === 'day' ? delta : delta * 7);
  }

  function goToday(): void {
    anchor = today;
  }

  function showDay(day: string): void {
    anchor = day;
    router.navigate('/calendar/day');
  }

  function toLocalInput(date: Date): string {
    return `${toDayKey(date)}T${pad(date.getHours())}:${pad(date.getMinutes())}:00`;
  }

  async function addEvent(): Promise<void> {
    const title = newTitle.trim();
    const calendarId = newCalendarId ?? localCalendars[0]?.id ?? null;
    if (!title || calendarId === null) return;
    const start = new Date(`${anchor}T${newTime || '09:00'}:00`);
    if (Number.isNaN(start.getTime())) return;
    const end = new Date(start.getTime() + Math.max(15, newDuration) * 60_000);
    busy = 'add-event';
    error = '';
    try {
      await api.createEvent({
        calendar_id: calendarId,
        title,
        start_at: toLocalInput(start),
        end_at: toLocalInput(end),
      });
      newTitle = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function sync(calendar: TimeCalendar): Promise<void> {
    busy = `sync-${calendar.id}`;
    error = '';
    try {
      const result = await api.syncCalendar(calendar.id);
      syncNote = `${calendar.name}: ${result.status} · +${result.added} / ~${result.updated} / −${result.removed}`;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addCalendar(): Promise<void> {
    const name = newCalendarName.trim();
    if (!name) return;
    busy = 'add-calendar';
    error = '';
    try {
      const calendar = await api.createCalendar({ name, kind: 'personal', source: 'local' });
      newCalendarName = '';
      newCalendarId = calendar.id;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function removeCalendar(calendar: TimeCalendar): Promise<void> {
    busy = `delete-calendar-${calendar.id}`;
    error = '';
    try {
      await api.deleteCalendar(calendar.id);
      if (newCalendarId === calendar.id) newCalendarId = null;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }
</script>

<PageHeader
  eyebrow="Kalendář · Calendar"
  title="Kalendář."
  lede="Jeden pohled na dny, týdny a události. Vzdálené kalendáře jsou jen pro čtení — místní události se nikdy neimportují zpět."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/time">
    <Icon name="clock" size={15} />
    Čas · Time
  </a>
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

<nav class="tabs" aria-label="Calendar views">
  {#each views as entry (entry.id)}
    <a class="tab" class:active={view === entry.id} href={`#${entry.path}`}>
      <Icon name="calendar" size={14} />
      {entry.label}
    </a>
  {/each}
</nav>

<div class="toolbar">
  <button class="btn btn-secondary btn-sm" type="button" aria-label="Previous" onclick={() => move(-1)}>
    <Icon name="arrow-left" size={14} />
  </button>
  <button class="btn btn-secondary btn-sm" type="button" onclick={goToday}>Today · Dnes</button>
  <button class="btn btn-secondary btn-sm" type="button" aria-label="Next" onclick={() => move(1)}>
    <Icon name="arrow-right" size={14} />
  </button>
  <input
    class="input compact"
    type="date"
    aria-label="Anchor date"
    value={anchor}
    onchange={(event) => (anchor = event.currentTarget.value)}
  />
  <select
    class="select compact"
    aria-label="Calendar filter"
    value={calendarFilter}
    onchange={(event) => (calendarFilter = event.currentTarget.value)}
  >
    <option value="">Všechny kalendáře</option>
    {#each calendars as calendar (calendar.id)}
      <option value={String(calendar.id)}>{calendar.name}</option>
    {/each}
  </select>
  <input
    class="input compact search"
    type="search"
    aria-label="Search events"
    placeholder="Hledat událost…"
    bind:value={searchInput}
    onkeydown={(event) => {
      if (event.key === 'Enter') query = searchInput;
    }}
    onchange={() => (query = searchInput)}
  />
  <button class="btn btn-ghost btn-sm" type="button" onclick={() => (query = searchInput)}>Search</button>
</div>

<section class="panel quick-add" aria-label="New local event">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Local event</div>
      <h2 style="margin-top:.3rem">Přidat událost · Add event</h2>
    </div>
    {#if localCalendars.length > 0}
      <span class="chip">{calendarName(newCalendarId ?? localCalendars[0].id)}</span>
    {/if}
  </div>
  <div class="panel-body">
    <div class="inline-form">
      <input
        class="input"
        type="text"
        aria-label="Event title"
        placeholder="Název události — jen title stačí…"
        bind:value={newTitle}
        onkeydown={(event) => {
          if (event.key === 'Enter') void addEvent();
        }}
      />
      <input class="input small" type="time" aria-label="Start time" bind:value={newTime} />
      <select class="select small" aria-label="Duration in minutes" bind:value={newDuration}>
        <option value={30}>30 min</option>
        <option value={60}>60 min</option>
        <option value={90}>90 min</option>
        <option value={120}>120 min</option>
      </select>
      <select
        class="select medium"
        aria-label="Target calendar"
        value={newCalendarId ?? ''}
        onchange={(event) => (newCalendarId = event.currentTarget.value ? Number(event.currentTarget.value) : null)}
      >
        {#each localCalendars as calendar (calendar.id)}
          <option value={calendar.id}>{calendar.name}</option>
        {/each}
      </select>
      <button
        class="btn btn-primary btn-sm"
        type="button"
        disabled={busy === 'add-event' || !newTitle.trim() || localCalendars.length === 0}
        onclick={addEvent}
      >
        Add
      </button>
    </div>
    {#if localCalendars.length === 0}
      <p class="hint">No writeable local calendar yet — add one below first.</p>
    {:else}
      <p class="hint">{anchor} · {pad(Number(newTime.slice(0, 2)) || 9)}:{newTime.slice(3) || '00'} → {newDuration} min</p>
    {/if}
  </div>
</section>

{#snippet eventCard(event: CalendarEvent)}
  <div class="event-card" style:border-left-color={calendarColor(event.calendar_id)}>
    <span class="event-time mono">{eventTime(event)}</span>
    <div class="task-copy">
      <strong>{event.title}</strong>
      <span class="muted">
        {calendarName(event.calendar_id)}{event.location ? ` · ${event.location}` : ''}
      </span>
    </div>
    <span class="badge">{event.source}</span>
  </div>
{/snippet}

{#if loading}
  <div class="skeleton" style="height:22rem"></div>
{:else if view === 'agenda'}
  <section class="agenda" aria-label="Agenda">
    {#each agendaView as day (day.date)}
      <article class="panel agenda-day">
        <div class="panel-header">
          <div>
            <div class="eyebrow">{shortWeekday(day.date)}</div>
            <h2 style="margin-top:.3rem">{dayHeading(day.date)}</h2>
          </div>
          <span class="badge badge-sage">{day.events.length}</span>
        </div>
        <div class="panel-body tight">
          {#if day.events.length === 0}
            <p class="muted" style="padding:.8rem 0">Empty.</p>
          {:else}
            {#each day.events as event (event.id)}
              {@render eventCard(event)}
            {/each}
          {/if}
        </div>
      </article>
    {:else}
      <div class="panel">
        <p class="muted" style="padding:2rem 1.5rem">No agenda days returned for this range.</p>
      </div>
    {/each}
  </section>
{:else if view === 'week'}
  <section class="week-grid" aria-label="Week grid">
    {#each weekDays as day (day)}
      <article class="panel day-column">
        <div class="day-head" class:today={day === today}>
          <span class="mono">{shortWeekday(day)}</span>
          <strong>{Number(day.slice(8))}</strong>
        </div>
        <div class="day-events">
          {#each weekEventMap.get(day) ?? [] as event (event.id)}
            <button class="week-event" type="button" title={event.title} onclick={() => showDay(day)}>
              <span class="mono">{event.all_day ? 'all day' : formatClock(event.start_at)}</span>
              <strong>{event.title}</strong>
            </button>
          {:else}
            <span class="muted empty">—</span>
          {/each}
        </div>
      </article>
    {/each}
  </section>
{:else if view === 'month'}
  <section class="month-view" aria-label="Month grid">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Měsíc · Month · Europe/Prague</div>
          <h2 style="margin-top:.3rem">{monthHeading(anchor)}</h2>
        </div>
        <span class="badge">{visibleEvents.length} events</span>
      </div>
      <div class="panel-body">
        <MonthGrid
          {anchor}
          {today}
          items={monthItems}
          label="Calendar month grid"
          onday={(day) => showDay(day)}
          onitem={(item) => showDay(item.day)}
        />
        <p class="hint">Kliknutí na den otevře denní časovou osu · Click a day to open its timeline.</p>
      </div>
    </div>
  </section>
{:else}
  <section class="day-view" aria-label="Day timeline">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Timeline · Europe/Prague</div>
          <h2 style="margin-top:.3rem">{dayHeading(anchor)}</h2>
        </div>
        <span class="badge">{dayEvents.length} events</span>
      </div>
      <div class="panel-body">
        {#if allDayEvents.length > 0}
          <div class="all-day">
            <span class="eyebrow">Celý den</span>
            <div class="all-day-list">
              {#each allDayEvents as event (event.id)}
                {@render eventCard(event)}
              {/each}
            </div>
          </div>
        {/if}
        {#each hourGroups as [hour, items] (hour)}
          <div class="time-row">
            <span class="hour mono">{pad(hour)}:00</span>
            <div class="lane">
              {#each items as event (event.id)}
                {@render eventCard(event)}
              {/each}
            </div>
          </div>
        {:else}
          <p class="muted" style="padding:1rem 0">No timed events on this day.</p>
        {/each}
      </div>
    </div>

    <div class="panel slots-panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">30 min granularity</div>
          <h2 style="margin-top:.3rem">Volné sloty · Free slots</h2>
        </div>
      </div>
      <div class="panel-body">
        {#if slots.length === 0}
          <p class="muted">No free slots reported for this day.</p>
        {:else}
          <div class="slot-list">
            {#each slots.slice(0, 24) as slot (slot.start_at)}
              <span class="chip mono">
                {formatClock(slot.start_at)}–{formatClock(slot.end_at)} · {slot.minutes} min
              </span>
            {/each}
          </div>
        {/if}
      </div>
    </div>
  </section>
{/if}

<details class="panel calendar-panel">
  <summary>
    <Icon name="layers" size={15} />
    Kalendáře · Calendars
    <span class="badge">{calendars.length}</span>
  </summary>
  <div class="panel-body">
    <div class="inline-form">
      <input
        class="input"
        type="text"
        aria-label="New local calendar name"
        placeholder="Nový lokální kalendář…"
        bind:value={newCalendarName}
        onkeydown={(event) => {
          if (event.key === 'Enter') void addCalendar();
        }}
      />
      <button
        class="btn btn-secondary btn-sm"
        type="button"
        disabled={busy === 'add-calendar' || !newCalendarName.trim()}
        onclick={addCalendar}
      >
        Add calendar
      </button>
    </div>
    {#each calendars as calendar (calendar.id)}
      <div class="calendar-row">
        <span class="color-dot" style:background-color={calendar.color ?? 'rgb(var(--sage))'}></span>
        <div class="task-copy">
          <strong>{calendar.name}</strong>
          <span class="muted">{calendar.source} · {calendar.kind}{calendar.last_sync_at ? ` · sync ${calendar.last_sync_at.slice(0, 10)}` : ''}</span>
        </div>
        {#if calendar.source !== 'local'}
          <button
            class="btn btn-sm btn-ghost"
            type="button"
            disabled={busy === `sync-${calendar.id}`}
            onclick={() => sync(calendar)}
          >
            <Icon name="refresh" size={14} />
            Sync
          </button>
        {:else}
          <span class="badge badge-sage">local</span>
          <button
            class="btn btn-sm btn-ghost"
            type="button"
            aria-label={`Delete ${calendar.name}`}
            disabled={busy === `delete-calendar-${calendar.id}`}
            onclick={() => removeCalendar(calendar)}
          >
            <Icon name="trash" size={14} />
          </button>
        {/if}
      </div>
    {:else}
      <p class="muted">No calendars configured.</p>
    {/each}
    {#if syncNote}<p class="hint">{syncNote}</p>{/if}
  </div>
</details>

<style>
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-bottom: 0.9rem;
    padding-bottom: 0.5rem;
    border-bottom: 1px solid rgb(var(--line));
  }

  .tab {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.45rem 0.7rem;
    border-radius: 0.5rem;
    color: rgb(var(--muted));
    font-size: 0.74rem;
  }

  .tab:hover {
    background: rgb(var(--surface));
  }

  .tab.active {
    color: rgb(var(--ink));
    background: rgb(var(--surface));
    box-shadow: var(--shadow-sm);
  }

  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.45rem;
    margin-bottom: 1rem;
  }

  .toolbar :global(.compact) {
    width: auto;
    min-height: 2.1rem;
    padding: 0.35rem 0.55rem;
    font-size: 0.75rem;
  }

  .toolbar :global(.search) {
    flex: 1;
    min-width: 9rem;
  }

  .quick-add {
    margin-bottom: 1rem;
  }

  .quick-add .panel-header {
    padding-bottom: 0.5rem;
  }

  .quick-add .panel-body {
    padding-top: 0.4rem;
  }

  .inline-form {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
  }

  .inline-form .input:first-child {
    flex: 1;
    min-width: 10rem;
  }

  .inline-form .small {
    width: 6.5rem;
  }

  .inline-form .medium {
    width: 9rem;
  }

  .hint {
    margin-top: 0.45rem;
    color: rgb(var(--muted));
    font-size: 0.68rem;
  }

  .event-card {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    margin-bottom: 0.35rem;
    padding: 0.45rem 0.6rem;
    border: 1px solid rgb(var(--line) / 0.6);
    border-left: 3px solid rgb(var(--sage));
    border-radius: 0.5rem;
    background: rgb(var(--surface));
  }

  .event-card:last-child {
    margin-bottom: 0;
  }

  .event-time {
    flex: 0 0 auto;
    color: rgb(var(--muted));
    font-size: 0.66rem;
    white-space: nowrap;
  }

  .event-card .task-copy strong {
    font-size: 0.75rem;
    font-weight: 550;
  }

  .event-card .task-copy .muted {
    font-size: 0.62rem;
  }

  .agenda {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(19rem, 1fr));
    gap: 1rem;
    align-items: start;
  }

  .week-grid {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 0.45rem;
  }

  .day-column {
    min-width: 0;
    overflow: hidden;
  }

  .day-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.55rem 0.65rem;
    border-bottom: 1px solid rgb(var(--line) / 0.7);
    color: rgb(var(--muted));
  }

  .day-head strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.15rem;
    font-weight: 500;
  }

  .day-head.today {
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft) / 0.45);
  }

  .day-events {
    display: flex;
    min-height: 7rem;
    flex-direction: column;
    gap: 0.3rem;
    padding: 0.4rem;
  }

  .day-events .empty {
    padding: 0.5rem 0.25rem;
    font-size: 0.7rem;
  }

  .week-event {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    min-width: 0;
    padding: 0.35rem 0.4rem;
    border: 1px solid rgb(var(--line) / 0.7);
    border-left: 3px solid rgb(var(--sage));
    border-radius: 0.4rem;
    background: rgb(var(--surface));
    text-align: left;
  }

  .week-event:hover {
    border-left-color: rgb(var(--accent));
  }

  .week-event .mono {
    color: rgb(var(--muted));
    font-size: 0.6rem;
  }

  .week-event strong {
    overflow: hidden;
    font-size: 0.68rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .month-view .panel-body {
    padding-top: 0.5rem;
  }

  .month-view .hint {
    margin-top: 0.6rem;
  }

  .day-view {
    display: grid;
    grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
  }

  .all-day {
    margin-bottom: 0.9rem;
    padding-bottom: 0.7rem;
    border-bottom: 1px solid rgb(var(--line) / 0.6);
  }

  .all-day-list {
    margin-top: 0.5rem;
  }

  .time-row {
    display: grid;
    grid-template-columns: 3.4rem minmax(0, 1fr);
    gap: 0.5rem;
    padding: 0.35rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.45);
  }

  .time-row:last-child {
    border-bottom: 0;
  }

  .hour {
    padding-top: 0.35rem;
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .slot-list {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
  }

  .slot-list .chip {
    font-size: 0.62rem;
  }

  .calendar-panel {
    margin-top: 1rem;
  }

  .calendar-panel summary {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.85rem 1.35rem;
    color: rgb(var(--muted));
    cursor: pointer;
    font-size: 0.76rem;
    list-style: none;
  }

  .calendar-panel summary::-webkit-details-marker {
    display: none;
  }

  .calendar-panel .panel-body {
    padding-top: 0.2rem;
  }

  .calendar-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.5rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .calendar-row:last-of-type {
    border-bottom: 0;
  }

  .calendar-row .task-copy strong {
    font-size: 0.75rem;
    font-weight: 550;
  }

  .calendar-row .task-copy .muted {
    font-size: 0.62rem;
  }

  .color-dot {
    flex: 0 0 auto;
    width: 0.6rem;
    height: 0.6rem;
    border-radius: 50%;
  }

  @media (max-width: 1000px) {
    .week-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .day-view {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  @media (max-width: 640px) {
    .week-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
