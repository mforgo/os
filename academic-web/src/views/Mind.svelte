<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MindTabs from '../lib/components/MindTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate } from '../lib/format';
  import {
    journalTrend,
    learningDomainLabel,
    progressLabel,
    progressPercent,
    readingKindLabel,
    statusBadgeClass,
    weekBounds,
  } from '../lib/mind';
  import type { JournalEntry, LearningTrack, ReadingItem } from '../lib/types';

  const week = weekBounds();

  let entries = $state<JournalEntry[]>([]);
  let reading = $state<ReadingItem[]>([]);
  let tracks = $state<LearningTrack[]>([]);
  let loading = $state(true);
  let error = $state('');
  let reloadToken = $state(0);

  const trend = $derived(journalTrend(entries));
  const currentlyReading = $derived(reading.filter((item) => item.status === 'reading').length);
  const plannedReading = $derived(reading.filter((item) => item.status === 'planned').length);
  const finishedReading = $derived(reading.filter((item) => item.status === 'finished').length);
  const activeTracks = $derived(tracks.filter((track) => track.status === 'active').length);
  const recentEntries = $derived(
    [...entries].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 5),
  );
  const queue = $derived(
    reading
      .filter((item) => item.status === 'reading' || item.status === 'planned')
      .slice(0, 4),
  );
  const trackPreview = $derived(tracks.filter((track) => track.status === 'active').slice(0, 4));

  function deltaArrow(delta: number | null): string {
    if (delta == null || delta === 0) return '→';
    return delta > 0 ? '↑' : '↓';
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
    await Promise.all([
      loadPart(
        () => api.listJournal(week.from, week.to),
        (value) => (entries = value.entries ?? []),
      ),
      loadPart(() => api.listReading(), (value) => (reading = value.items ?? [])),
      loadPart(() => api.listLearning(), (value) => (tracks = value.tracks ?? [])),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void load();
  });
</script>

<PageHeader
  eyebrow="Mysl · Mind"
  title="Mysl."
  lede="A quiet weekly glance at reflection, the reading queue and what you are learning."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/mind/journal">
    <Icon name="file" size={15} />
    Deník · Journal
  </a>
</PageHeader>

<MindTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

<section class="panel" aria-label="Journal week">
  <div class="panel-body week-bar">
    <span class="eyebrow">Týden · Week</span>
    <span class="mono">{week.from} → {week.to}</span>
    <span class="hint">Journal days, reading queue and active learning tracks for this week.</span>
  </div>
</section>

<section class="grid grid-4 stats" aria-label="Mind at a glance">
  <div class="panel stat">
    <div class="eyebrow">Dny záznamu · Days written</div>
    <strong>{loading ? '—' : trend.daysWritten}<small> / 7</small></strong>
    <span class="muted">Indexed journal entries this week</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Nálada & energie · Mood / energy</div>
    <strong>
      {trend.moodAvg ?? '—'} <span class="delta">{deltaArrow(trend.moodDelta)}</span>
      ·
      {trend.energyAvg ?? '—'} <span class="delta">{deltaArrow(trend.energyDelta)}</span>
    </strong>
    <span class="muted">Weekly average, first → last change</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Čtení · Reading queue</div>
    <strong>{loading ? '—' : currentlyReading + plannedReading}</strong>
    <span class="muted">{currentlyReading} reading · {plannedReading} planned · {finishedReading} finished</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Učení · Learning tracks</div>
    <strong>{loading ? '—' : tracks.length}</strong>
    <span class="muted">{activeTracks} active</span>
  </div>
</section>

<div class="mind-grid">
  <section class="panel" aria-label="Journal snapshot">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Deník · Journal</div>
        <h2 style="margin-top:.3rem">Poslední záznamy · Recent</h2>
      </div>
      <a class="btn btn-sm btn-ghost" href="#/mind/journal">Detail →</a>
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:10rem"></div>
      {:else if recentEntries.length === 0}
        <p class="muted" style="padding:1rem 0">No journal entries indexed for this week.</p>
      {:else}
        <div class="snapshot-rows">
          {#each recentEntries as entry (entry.date)}
            <div class="snapshot-row">
              <span class="mono date">{formatDate(entry.date)}</span>
              <div class="snapshot-copy">
                <strong>{entry.title || entry.date}</strong>
                <span class="muted">
                  {entry.word_count} words · mood {entry.mood ?? '—'} · energy {entry.energy ?? '—'}
                </span>
              </div>
              {#if (entry.wins ?? []).length > 0}
                <span class="badge badge-sage">{(entry.wins ?? []).length} wins</span>
              {/if}
            </div>
          {/each}
        </div>
      {/if}
    </div>
  </section>

  <section class="panel" aria-label="Reading queue">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Čtení · Reading</div>
        <h2 style="margin-top:.3rem">Fronta · Queue</h2>
      </div>
      <a class="btn btn-sm btn-ghost" href="#/mind/reading">Detail →</a>
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:10rem"></div>
      {:else if queue.length === 0}
        <p class="muted" style="padding:1rem 0">Nothing queued. Add a book, paper or course.</p>
      {:else}
        <div class="snapshot-rows">
          {#each queue as item (item.id)}
            <div class="snapshot-row">
              <div class="snapshot-copy">
                <strong>{item.title}</strong>
                <span class="muted">{readingKindLabel(item.kind)}</span>
                <div class="bar-track" aria-hidden="true">
                  <div class="bar-fill" style:width={`${progressPercent(item.progress_pct)}%`}></div>
                </div>
              </div>
              <span class="mono progress">{progressLabel(item.progress_pct)}</span>
            </div>
          {/each}
        </div>
      {/if}
    </div>
  </section>

  <section class="panel" aria-label="Learning tracks">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Učení · Learning</div>
        <h2 style="margin-top:.3rem">Aktivní stop · Active tracks</h2>
      </div>
      <a class="btn btn-sm btn-ghost" href="#/mind/learning">Detail →</a>
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:10rem"></div>
      {:else if trackPreview.length === 0}
        <p class="muted" style="padding:1rem 0">No active learning tracks.</p>
      {:else}
        <div class="snapshot-rows">
          {#each trackPreview as track (track.id)}
            <div class="snapshot-row">
              <div class="snapshot-copy">
                <strong>{track.name}</strong>
                <span class="muted">{learningDomainLabel(track.domain)}</span>
              </div>
              <span class={statusBadgeClass(track.status)}>{track.status}</span>
            </div>
          {/each}
        </div>
      {/if}
    </div>
  </section>
</div>

<style>
  .week-bar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.65rem;
    padding: 0.9rem 1.15rem;
  }

  .week-bar .hint {
    margin-left: auto;
  }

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

  .stat small {
    color: rgb(var(--muted));
    font-family: 'Public Sans Variable', sans-serif;
    font-size: 0.8rem;
    font-weight: 400;
  }

  .stat .muted {
    font-size: 0.66rem;
  }

  .delta {
    color: rgb(var(--sage));
    font-size: 0.9rem;
  }

  .mind-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1rem;
    align-items: start;
  }

  .snapshot-rows {
    display: flex;
    flex-direction: column;
  }

  .snapshot-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.55rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .snapshot-row:last-child {
    border-bottom: 0;
  }

  .snapshot-row .date {
    color: rgb(var(--muted));
    font-size: 0.62rem;
    white-space: nowrap;
  }

  .snapshot-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    gap: 0.1rem;
    line-height: 1.3;
  }

  .snapshot-copy strong {
    overflow: hidden;
    font-size: 0.76rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .snapshot-copy .muted {
    font-size: 0.62rem;
  }

  .snapshot-row .progress {
    font-size: 0.62rem;
    white-space: nowrap;
  }

  .bar-track {
    height: 0.32rem;
    margin-top: 0.25rem;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.5);
  }

  .bar-fill {
    height: 100%;
    min-width: 2px;
    border-radius: inherit;
    background: rgb(var(--accent) / 0.6);
  }

  @media (max-width: 1100px) {
    .mind-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
