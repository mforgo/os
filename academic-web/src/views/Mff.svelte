<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, formatDateTime, formatNumber, formatRelative, plural, titleCase } from '../lib/format';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type {
    OwlOverview,
    RecodexStatus,
    ScholarshipCourse,
    ScholarshipResult,
    SisGrade,
    SisImportResult,
  } from '../lib/types';

  let recodex = $state<RecodexStatus | null>(null);
  let grades = $state<SisGrade[]>([]);
  let loading = $state(true);
  let pageError = $state('');
  let syncing = $state(false);
  let owl = $state<OwlOverview | null>(null);
  let owlSyncing = $state(false);
  let owlError = $state('');
  let sisFile = $state<File | null>(null);
  let sisInput = $state<HTMLInputElement>();
  let importing = $state(false);
  let sisError = $state('');
  let sisResult = $state<SisImportResult | null>(null);

  let search = $state('');
  let semesterFilter = $state('all');
  let showIneligible = $state(false);

  let group = $state('II');
  let yearOfStudy = $state('');
  let studySemester = $state('');
  let standardDuration = $state('');
  let creditsYear = $state('');
  let creditsTotal = $state('');
  let computing = $state(false);
  let scholarship = $state<ScholarshipResult | null>(null);
  let scholarshipError = $state('');

  const semesters = $derived(
    [...new Set(grades.map((grade) => grade.semester).filter((value): value is string => !!value))].sort().reverse(),
  );

  const visibleGrades = $derived.by(() => {
    const term = search.trim().toLowerCase();
    return grades
      .filter((grade) => {
        if (semesterFilter !== 'all' && grade.semester !== semesterFilter) return false;
        if (showIneligible && grade.grade_value === null) return false;
        if (!term) return true;
        return (
          (grade.course_code ?? '').toLowerCase().includes(term) ||
          (grade.course_name ?? '').toLowerCase().includes(term)
        );
      })
      .sort((a, b) => (b.semester ?? '').localeCompare(a.semester ?? '') || b.id - a.id);
  });

  const courseResults = $derived.by<ScholarshipCourse[]>(() => {
    const results: ScholarshipCourse[] = [];
    for (const grade of grades) {
      const gradeValue = Number(grade.grade_value);
      if (
        !grade.course_code ||
        !grade.control_type ||
        !Number.isFinite(gradeValue) ||
        grade.credits === null
      ) {
        continue;
      }
      results.push({
        course_code: grade.course_code,
        course_name: grade.course_name,
        control_type: grade.control_type,
        grade_value: gradeValue,
        credits: grade.credits,
        recognized: grade.recognized ?? false,
      });
    }
    return results;
  });

  const passedChecks = $derived(scholarship?.base_checks.filter((check) => check.passed ?? check.ok) ?? []);
  const failedChecks = $derived(
    scholarship?.base_checks.filter((check) => !(check.passed ?? check.ok)) ?? [],
  );

  function numberOrNull(value: string): number | null {
    if (!value.trim()) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  async function load(): Promise<void> {
    loading = true;
    pageError = '';
    try {
      const [status, allGrades, owlData] = await Promise.all([
        api.recodexStatus(),
        api.listAllSisGrades(),
        api.owlOverview().catch(() => null),
      ]);
      recodex = status;
      grades = allGrades;
      owl = owlData;
    } catch (error) {
      pageError = errorMessage(error);
    } finally {
      loading = false;
    }
  }

  async function sync(): Promise<void> {
    syncing = true;
    try {
      const result = await api.syncRecodex();
      toasts.success(`ReCodEx sync queued — ${result.job_id.slice(0, 10)}.`);
      recodex = await api.recodexStatus();
    } catch (error) {
      toasts.error(errorMessage(error));
    } finally {
      syncing = false;
    }
  }

  async function syncOwl(): Promise<void> {
    owlSyncing = true;
    owlError = '';
    try {
      const result = await api.syncOwl();
      const synced = result.synced;
      toasts.success(
        `OWL sync finished — ${synced.courses ?? 0} courses, ${synced.topics ?? 0} topics, ${synced.posts ?? 0} posts.`,
      );
      owl = await api.owlOverview();
    } catch (error) {
      owlError = errorMessage(error);
      owl = await api.owlOverview().catch(() => owl);
    } finally {
      owlSyncing = false;
    }
  }

  function chooseSis(event: Event): void {
    const input = event.currentTarget as HTMLInputElement;
    sisFile = input.files?.[0] ?? null;
    input.value = '';
    sisError = '';
    sisResult = null;
  }

  function acceptSisDrop(event: DragEvent): void {
    event.preventDefault();
    const file = event.dataTransfer?.files?.[0];
    if (file) {
      sisFile = file;
      sisError = '';
      sisResult = null;
    }
  }

  async function importSis(): Promise<void> {
    if (!sisFile || importing) return;
    importing = true;
    sisError = '';
    try {
      const imported = await api.importSis(sisFile);
      sisResult = imported;
      grades = await api.listAllSisGrades();
      toasts.success(
        `SIS import: ${imported.inserted} new, ${imported.updated} updated.`,
      );
      sisFile = null;
      scholarship = null;
    } catch (error) {
      sisError = errorMessage(error);
    } finally {
      importing = false;
    }
  }

  async function calculate(): Promise<void> {
    if (computing) return;
    computing = true;
    scholarshipError = '';
    try {
      scholarship = await api.computeScholarship({
        group,
        results: courseResults,
        year_of_study: numberOrNull(yearOfStudy),
        semester: numberOrNull(studySemester),
        standard_duration_years: numberOrNull(standardDuration),
        credits_obtained_year: numberOrNull(creditsYear),
        credits_obtained_total: numberOrNull(creditsTotal),
      });
    } catch (error) {
      scholarshipError = errorMessage(error);
    } finally {
      computing = false;
    }
  }

  function gradeLabel(value: number | string | null): string {
    if (value === null || value === '') return '—';
    if (typeof value === 'number') return value.toFixed(1).replace('.0', '');
    return value;
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Charles University"
  title="MFF."
  lede="Grades, ReCodEx submissions, and the scholarship arithmetic — without the spreadsheet archaeology."
>
  <button class="btn btn-secondary" type="button" onclick={sync} disabled={syncing}>
    {#if syncing}<Spinner size={14} />{:else}<Icon name="refresh" size={14} />{/if}
    Sync ReCodEx
  </button>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
</PageHeader>

{#if pageError}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{pageError}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={load}>
      Retry
    </button>
  </div>
{/if}

<div class="mff-summary">
  <article class="mff-stat">
    <span class="eyebrow">ReCodEx</span>
    <strong>{recodex?.status ?? 'unknown'}</strong>
    <span>{recodex?.last_synced ? `Last sync ${formatRelative(recodex.last_synced)}` : 'Never synced'}</span>
  </article>
  <article class="mff-stat">
    <span class="eyebrow">SIS grades</span>
    <strong>{loading ? '—' : formatNumber(grades.length)}</strong>
    <span>{plural(semesters.length, 'semester')} represented</span>
  </article>
  <article class="mff-stat">
    <span class="eyebrow">Passed</span>
    <strong>{loading ? '—' : formatNumber(grades.filter((grade) => grade.passed).length)}</strong>
    <span>Successful attempts</span>
  </article>
  <article class="mff-stat">
    <span class="eyebrow">Recognized</span>
    <strong>{loading ? '—' : formatNumber(grades.filter((grade) => grade.recognized).length)}</strong>
    <span>Excluded from average</span>
  </article>
</div>

<div class="mff-grid">
  <section class="panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">SIS</span>
        <h2>Import grades.</h2>
        <p class="panel-sub">CSV, JSON, or XLSX from the SIS export. Imported twice? Grades are upserted.</p>
      </div>
    </div>

    <div
      class="sis-drop"
      class:armed={sisFile !== null}
      role="button"
      tabindex="0"
      onclick={() => sisInput?.click()}
      onkeydown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') sisInput?.click();
      }}
      ondragover={(event) => event.preventDefault()}
      ondrop={acceptSisDrop}
    >
      <input
        bind:this={sisInput}
        class="visually-hidden"
        type="file"
        accept=".csv,.json,.xlsx,text/csv,application/json,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        onchange={chooseSis}
      />
      <span class="sis-icon"><Icon name={sisFile ? 'file' : 'upload'} size={19} /></span>
      <div>
        <strong>{sisFile?.name ?? 'Drop a SIS export here'}</strong>
        <span>{sisFile ? 'Ready to import' : 'or click to browse'}</span>
      </div>
      {#if sisFile}
        <button
          class="btn btn-primary btn-sm"
          type="button"
          onclick={(event) => {
            event.stopPropagation();
            void importSis();
          }}
          disabled={importing}
        >
          {#if importing}<Spinner size={13} />{/if}
          Import
        </button>
      {/if}
    </div>

    {#if sisError}
      <div class="alert alert-error" role="alert" style="margin-top:.7rem">
        <Icon name="alert" size={16} />
        <span>{sisError}</span>
      </div>
    {/if}

    {#if sisResult}
      <div class="sis-result">
        <Icon name="check" size={16} />
        <span>
          <strong>{sisResult.count} parsed.</strong>
          {sisResult.inserted} inserted, {sisResult.updated} updated.
        </span>
      </div>
      {#if sisResult.warnings.length > 0}
        <ul class="warning-list">
          {#each sisResult.warnings as warning}
            <li>{warning}</li>
          {/each}
        </ul>
      {/if}
    {/if}
  </section>

  <section class="panel sync-panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">Read-only</span>
        <h2>ReCodEx.</h2>
        <p class="panel-sub">
          Pulls assignments and submissions. The access token stays in the API environment.
        </p>
      </div>
      <span class="status-pill" class:online={recodex?.status === 'ok'}>
        <span></span>
        {recodex?.status ?? 'unknown'}
      </span>
    </div>
    <dl class="sync-details">
      <div>
        <dt>Last synced</dt>
        <dd>{recodex?.last_synced ? formatDateTime(recodex.last_synced) : 'Never'}</dd>
      </div>
      <div>
        <dt>Direction</dt>
        <dd>Pull only</dd>
      </div>
      <div>
        <dt>Scope</dt>
        <dd>All visible instances</dd>
      </div>
    </dl>
    <button class="btn btn-primary" type="button" onclick={sync} disabled={syncing} style="width:100%">
      {#if syncing}<Spinner size={14} />{:else}<Icon name="refresh" size={14} />{/if}
      {syncing ? 'Syncing…' : 'Sync now'}
    </button>
  </section>
</div>

<section class="panel owl-panel">
  <div class="panel-head">
    <div>
      <span class="eyebrow">Read-only</span>
      <h2>Postal Owl.</h2>
      <p class="panel-sub">
        Homework topics, points and comment threads from the OWL web UI. OWL has no student API, so
        the sync parses the same pages a browser sees — nothing is written upstream.
      </p>
    </div>
    <div class="owl-actions">
      <span class="status-pill" class:online={owl?.configured}>
        <span></span>
        {owl?.configured
          ? owl.auth_mode === 'session_cookie'
            ? 'session cookie'
            : 'access key'
          : 'not configured'}
      </span>
      <button
        class="btn btn-primary btn-sm"
        type="button"
        onclick={syncOwl}
        disabled={owlSyncing || !owl?.configured}
      >
        {#if owlSyncing}<Spinner size={14} />{:else}<Icon name="refresh" size={14} />{/if}
        {owlSyncing ? 'Syncing…' : 'Sync OWL'}
      </button>
    </div>
  </div>

  {#if owl && !owl.configured}
    <div class="owl-notice">
      <span class="owl-notice-icon"><Icon name="link" size={17} /></span>
      <div>
        <strong>No OWL credential configured.</strong>
        <p>
          Set <code>OWL_SESSION_COOKIE</code> in the API <code>.env</code> — log in at
          <a href="https://owl.mff.cuni.cz" target="_blank" rel="noreferrer">owl.mff.cuni.cz</a>
          through CAS, then copy the <code>session</code> cookie from DevTools → Application →
          Cookies. Alternatively ask an OWL administrator for a personal access key and set
          <code>OWL_ACCESS_KEY</code>. Restart the API after editing <code>.env</code>.
        </p>
      </div>
    </div>
  {/if}

  {#if owlError}
    <div class="alert alert-error" role="alert" style="margin-bottom:.8rem">
      <Icon name="alert" size={16} />
      <span>{owlError}</span>
    </div>
  {:else if owl?.last_run?.status === 'failed' && owl?.last_run?.error}
    <div class="alert alert-error" role="alert" style="margin-bottom:.8rem">
      <Icon name="alert" size={16} />
      <span>Last sync failed: {owl.last_run.error}</span>
    </div>
  {/if}

  <div class="owl-meta">
    <div>
      <span>Last synced</span>
      <strong>{owl?.last_synced ? formatDateTime(owl.last_synced) : 'Never'}</strong>
    </div>
    <div>
      <span>Courses</span>
      <strong>{owl?.counts.courses ?? 0}</strong>
    </div>
    <div>
      <span>Topics</span>
      <strong>{owl?.counts.topics ?? 0}</strong>
    </div>
    <div>
      <span>Posts</span>
      <strong>{owl?.counts.posts ?? 0}</strong>
    </div>
  </div>

  {#if !owl || owl.courses.length === 0}
    <div class="empty-pad">
      <EmptyState
        title="No OWL data yet."
        description={owl?.configured
          ? 'Run a sync to pull courses, deadlines, points and comment threads.'
          : 'Configure a credential in the API environment, then run a sync.'}
        icon="link"
      />
    </div>
  {:else}
    <div class="owl-courses">
      {#each owl.courses as course (course.id)}
        <article class="owl-course">
          <header class="owl-course-head">
            <div>
              <h3>{course.name}</h3>
              <span class="owl-idents">
                {course.sident}/{course.cident}
                {#if course.semester}· {course.semester}{/if}
                {#if course.is_teacher}· <span class="badge badge-accent">Teacher</span>{/if}
              </span>
            </div>
            <div class="owl-score">
              <strong>{course.total_points !== null ? formatNumber(course.total_points, 1) : '—'}</strong>
              <span>/ {course.total_max !== null ? formatNumber(course.total_max, 1) : '—'}</span>
            </div>
          </header>

          {#if course.topics.length === 0}
            <p class="hint" style="margin-top:.5rem">No topics visible.</p>
          {:else}
            <div class="table-wrap">
              <table class="table owl-table">
                <thead>
                  <tr>
                    <th>Topic</th>
                    <th>Deadline</th>
                    <th class="num">Points</th>
                  </tr>
                </thead>
                <tbody>
                  {#each course.topics as topic (topic.id)}
                    <tr>
                      <td>
                        {#if topic.posts.length > 0}
                          <details class="owl-thread">
                            <summary>
                              <span>{topic.title}</span>
                              <span class="owl-count">{topic.posts.length}</span>
                            </summary>
                            <div class="owl-posts">
                              {#each topic.posts as post (post.id)}
                                <div
                                  class="owl-post"
                                  class:teacher={post.kind === 'teacher' || post.kind === 'global'}
                                >
                                  <div class="owl-post-head">
                                    <strong>{post.author ?? 'Unknown'}</strong>
                                    <span>
                                      {post.posted_at
                                        ? formatDateTime(post.posted_at)
                                        : (post.posted_at_raw ?? '')}
                                    </span>
                                    {#if post.points !== null}
                                      <em>{formatNumber(post.points, 1)} pts</em>
                                    {:else if post.points_raw}
                                      <em>{post.points_raw}</em>
                                    {/if}
                                  </div>
                                  {#if post.comment}<pre>{post.comment}</pre>{/if}
                                </div>
                              {/each}
                            </div>
                          </details>
                        {:else}
                          {topic.title}
                        {/if}
                      </td>
                      <td class="mono owl-deadline">
                        {topic.deadline
                          ? formatDateTime(topic.deadline)
                          : (topic.deadline_raw ?? '—')}
                      </td>
                      <td class="num mono">
                        {topic.points !== null
                          ? formatNumber(topic.points, 1)
                          : (topic.points_raw ?? '—')}
                        {#if topic.max_points !== null}
                          <span class="owl-max">/ {formatNumber(topic.max_points, 1)}</span>
                        {/if}
                      </td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          {/if}
        </article>
      {/each}
    </div>
  {/if}
</section>

<section class="panel grades-panel">
  <div class="panel-head">
    <div>
      <span class="eyebrow">Transcript</span>
      <h2>Grades.</h2>
    </div>
    <span class="badge">{visibleGrades.length} shown</span>
  </div>

  <div class="grade-filters">
    <div class="search-wrap">
      <span class="search-icon"><Icon name="search" size={15} /></span>
      <input
        class="input search-input"
        type="search"
        placeholder="Course code or name…"
        bind:value={search}
      />
    </div>
    <select class="select semester-select" bind:value={semesterFilter}>
      <option value="all">All semesters</option>
      {#each semesters as semester}
        <option value={semester}>{semester}</option>
      {/each}
    </select>
    <label class="check-label">
      <input type="checkbox" bind:checked={showIneligible} />
      Only graded
    </label>
  </div>

  {#if loading}
    <div class="stack" style="padding:1rem">
      {#each [0, 1, 2, 3] as slot (slot)}
        <div class="skeleton" style="height:2.5rem"></div>
      {/each}
    </div>
  {:else if grades.length === 0}
    <div class="empty-pad">
      <EmptyState
        title="No grades imported."
        description="Bring in a SIS export above. The scholarship calculator will use the same rows."
        icon="school"
      />
    </div>
  {:else if visibleGrades.length === 0}
    <div class="empty-pad">
      <EmptyState title="No matching courses." description="Try another semester or search term." icon="search" />
    </div>
  {:else}
    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr>
            <th>Course</th>
            <th>Semester</th>
            <th>Type</th>
            <th class="num">Grade</th>
            <th class="num">Credits</th>
            <th>Flags</th>
          </tr>
        </thead>
        <tbody>
          {#each visibleGrades as grade (grade.id)}
            <tr>
              <td>
                <span class="course-cell">
                  <strong>{grade.course_code ?? '—'}</strong>
                  <span>{grade.course_name ?? 'Unnamed course'}</span>
                </span>
              </td>
              <td class="mono">{grade.semester ?? '—'}</td>
              <td>{grade.control_type ? titleCase(grade.control_type) : '—'}</td>
              <td class="num">
                <span class:grade-good={grade.passed} class:grade-bad={grade.passed === false} class="grade-value">
                  {gradeLabel(grade.grade_value)}
                </span>
              </td>
              <td class="num mono">{grade.credits ?? '—'}</td>
              <td>
                <div class="tag-list">
                  {#if grade.recognized}<span class="badge badge-accent">Recognized</span>{/if}
                  {#if grade.passed === false}<span class="badge badge-danger">Failed</span>{/if}
                  {#if grade.attempt && grade.attempt > 1}<span class="badge">Attempt {grade.attempt}</span>{/if}
                </div>
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}
</section>

<section class="panel scholarship-panel">
  <div class="panel-head">
    <div>
      <span class="eyebrow">Scholarship</span>
      <h2>Estimate the stipend.</h2>
      <p class="panel-sub">
        The calculator evaluates every group and reports the best eligible outcome. Recognized
        courses are excluded from the weighted average.
      </p>
    </div>
    <span class="badge">{courseResults.length} usable results</span>
  </div>

  <div class="scholarship-layout">
    <form
      class="scholarship-form"
      onsubmit={(event) => {
        event.preventDefault();
        void calculate();
      }}
    >
      <fieldset class="group-field">
        <legend class="label">Expected group</legend>
        <div class="group-chips">
          {#each ['Ia', 'Ib', 'II', 'III'] as option}
            <button
              class:active={group === option}
              class="group-chip"
              type="button"
              onclick={() => (group = option)}
            >
              {option}
            </button>
          {/each}
        </div>
      </fieldset>

      <div class="form-grid">
        <label class="field">
          <span class="label">Year of study</span>
          <input class="input" type="number" min="1" max="9" bind:value={yearOfStudy} placeholder="3" />
        </label>
        <label class="field">
          <span class="label">Semester</span>
          <input class="input" type="number" min="1" max="2" bind:value={studySemester} placeholder="2" />
        </label>
        <label class="field">
          <span class="label">Standard years</span>
          <input class="input" type="number" min="1" max="9" bind:value={standardDuration} placeholder="3" />
        </label>
        <label class="field">
          <span class="label">Credits this year</span>
          <input class="input" type="number" min="0" bind:value={creditsYear} placeholder="60" />
        </label>
        <label class="field span-2">
          <span class="label">Credits total</span>
          <input class="input" type="number" min="0" bind:value={creditsTotal} placeholder="180" />
        </label>
      </div>

      {#if scholarshipError}
        <div class="alert alert-error" role="alert">
          <Icon name="alert" size={16} />
          <span>{scholarshipError}</span>
        </div>
      {/if}

      <button class="btn btn-primary" type="submit" disabled={computing || courseResults.length === 0}>
        {#if computing}<Spinner size={14} />{:else}<Icon name="calculator" size={15} />{/if}
        Calculate scholarship
      </button>
      {#if courseResults.length === 0}
        <p class="hint">Import grades to enable the calculation.</p>
      {/if}
    </form>

    <div class="scholarship-result">
      {#if !scholarship}
        <div class="calc-placeholder">
          <span class="calc-glyph"><Icon name="calculator" size={22} /></span>
          <strong>No estimate yet.</strong>
          <p>Set the context and calculate. Nothing is submitted anywhere.</p>
        </div>
      {:else}
        <div class="award-head">
          <div>
            <span class="eyebrow">Estimated award</span>
            <strong class="award-amount">
              {scholarship.amount_kc !== null ? `${formatNumber(scholarship.amount_kc)} Kč` : 'Not eligible'}
            </strong>
            <span class="award-group">
              {scholarship.best_group?.group ? `Best group ${scholarship.best_group.group}` : 'No eligible group'}
            </span>
          </div>
          <span class="award-seal" class:ineligible={scholarship.amount_kc === null}>
            <Icon name={scholarship.amount_kc !== null ? 'award' : 'x'} size={22} />
          </span>
        </div>

        <div class="calc-stats">
          <div>
            <span>Weighted average</span>
            <strong>{scholarship.weighted_average?.toFixed(2) ?? '—'}</strong>
          </div>
          <div>
            <span>Credits included</span>
            <strong>{formatNumber(scholarship.total_credits_included, 1)}</strong>
          </div>
          <div>
            <span>Results</span>
            <strong>{scholarship.gradeable_results_count}</strong>
          </div>
        </div>

        {#if scholarship.base_checks.length > 0}
          <div class="check-block">
            <span class="check-title">Eligibility checks</span>
            <ul class="check-list">
              {#each scholarship.base_checks as check}
                {@const ok = check.passed ?? check.ok ?? false}
                <li class:passed={ok} class:failed={!ok}>
                  <Icon name={ok ? 'check' : 'x'} size={13} />
                  <span>{check.label ?? check.name ?? 'Check'}</span>
                  {#if check.message}<em>{check.message}</em>{/if}
                </li>
              {/each}
            </ul>
          </div>
        {/if}

        {#if scholarship.groups.length > 0}
          <div class="group-outcomes">
            {#each scholarship.groups as outcome}
              <div class:best={scholarship.best_group?.group === outcome.group} class="group-outcome">
                <span>{outcome.group ?? outcome.name}</span>
                <strong>
                  {outcome.eligible
                    ? outcome.amount_kc != null
                      ? `${formatNumber(outcome.amount_kc)} Kč`
                      : 'Eligible'
                    : 'No'}
                </strong>
              </div>
            {/each}
          </div>
        {/if}

        <p class="calc-foot">
          Rule {scholarship.rule_version} · effective {formatDate(scholarship.effective_from)}
          {#if failedChecks.length > 0}· {plural(failedChecks.length, 'failed check')}{/if}
          {#if passedChecks.length > 0}· {plural(passedChecks.length, 'passed check')}{/if}
        </p>
      {/if}
    </div>
  </div>
</section>

<style>
  .mff-summary {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 1px;
    margin-bottom: 1rem;
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.75);
    border-radius: 0.85rem;
    background: rgb(var(--line) / 0.6);
  }

  .mff-stat {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    padding: 0.9rem 1.1rem;
    background: rgb(var(--surface) / 0.92);
  }

  .mff-stat .eyebrow::before {
    display: none;
  }

  .mff-stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.25rem;
    font-weight: 540;
    text-transform: capitalize;
  }

  .mff-stat > span:last-child {
    color: rgb(var(--muted));
    font-size: 0.6rem;
  }

  .mff-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.55fr) minmax(16rem, 1fr);
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .mff-grid > .panel,
  .grades-panel,
  .owl-panel,
  .scholarship-panel {
    padding: 1.3rem;
  }

  .panel-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.9rem;
  }

  .panel-head h2 {
    margin-top: 0.15rem;
    font-size: 1.4rem;
  }

  .panel-sub {
    max-width: 40rem;
    margin-top: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.7rem;
  }

  .sis-drop {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    padding: 0.9rem;
    border: 1px dashed rgb(var(--line));
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.55);
    cursor: pointer;
    transition: border-color 150ms ease, background 150ms ease;
  }

  .sis-drop:hover,
  .sis-drop:focus-visible {
    border-color: rgb(var(--accent) / 0.45);
  }

  .sis-drop.armed {
    border-style: solid;
    border-color: rgb(var(--sage) / 0.4);
    background: rgb(var(--sage) / 0.04);
  }

  .sis-icon {
    display: grid;
    place-items: center;
    width: 2.4rem;
    height: 2.4rem;
    flex: 0 0 auto;
    border-radius: 0.55rem;
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft));
  }

  .sis-drop > div {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
  }

  .sis-drop strong {
    overflow: hidden;
    font-size: 0.72rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .sis-drop div span {
    color: rgb(var(--muted));
    font-size: 0.6rem;
  }

  .sis-result {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.65rem;
    padding: 0.55rem 0.7rem;
    border-radius: 0.5rem;
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.07);
    font-size: 0.68rem;
  }

  .sis-result strong {
    font-weight: 600;
  }

  .warning-list {
    margin: 0.5rem 0 0 1.2rem;
    color: rgb(var(--amber));
    font-size: 0.65rem;
  }

  .status-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.22rem 0.5rem;
    border-radius: 99px;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.35);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.56rem;
    text-transform: uppercase;
  }

  .status-pill span {
    width: 0.35rem;
    height: 0.35rem;
    border-radius: 50%;
    background: rgb(var(--muted));
  }

  .status-pill.online {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.08);
  }

  .status-pill.online span {
    background: rgb(var(--sage));
  }

  .sync-details {
    display: flex;
    flex-direction: column;
    margin-bottom: 0.9rem;
  }

  .sync-details div {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.45rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.5);
    font-size: 0.67rem;
  }

  .sync-details dt {
    color: rgb(var(--muted));
  }

  .sync-details dd {
    margin: 0;
    text-align: right;
  }

  .grades-panel {
    margin-bottom: 1rem;
  }

  .owl-panel {
    margin-bottom: 1rem;
  }

  .owl-actions {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    flex-wrap: wrap;
  }

  .owl-notice {
    display: flex;
    gap: 0.6rem;
    margin-bottom: 0.9rem;
    padding: 0.7rem 0.8rem;
    border: 1px solid rgb(var(--amber) / 0.3);
    border-radius: 0.55rem;
    background: rgb(var(--amber) / 0.06);
    font-size: 0.66rem;
  }

  .owl-notice-icon {
    color: rgb(var(--amber));
    flex: 0 0 auto;
  }

  .owl-notice strong {
    display: block;
    margin-bottom: 0.2rem;
  }

  .owl-notice p {
    color: rgb(var(--muted));
    line-height: 1.5;
  }

  .owl-notice code {
    padding: 0.05rem 0.25rem;
    border-radius: 0.25rem;
    background: rgb(var(--line) / 0.4);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.95em;
  }

  .owl-notice a {
    color: rgb(var(--accent));
    text-decoration: underline;
  }

  .owl-meta {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 1px;
    margin-bottom: 0.9rem;
    overflow: hidden;
    border-radius: 0.55rem;
    background: rgb(var(--line) / 0.55);
  }

  .owl-meta > div {
    display: flex;
    flex-direction: column;
    gap: 0.12rem;
    padding: 0.55rem 0.65rem;
    background: rgb(var(--paper) / 0.7);
  }

  .owl-meta span {
    color: rgb(var(--muted));
    font-size: 0.54rem;
  }

  .owl-meta strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1rem;
    font-weight: 540;
  }

  .owl-courses {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .owl-course {
    border-top: 1px solid rgb(var(--line) / 0.6);
    padding-top: 0.8rem;
  }

  .owl-course:first-child {
    border-top: 0;
    padding-top: 0;
  }

  .owl-course-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.5rem;
  }

  .owl-course-head h3 {
    font-size: 1rem;
    font-weight: 560;
  }

  .owl-idents {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.25rem;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.56rem;
  }

  .owl-score {
    display: flex;
    align-items: baseline;
    gap: 0.25rem;
    white-space: nowrap;
  }

  .owl-score strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.2rem;
    font-weight: 540;
  }

  .owl-score span {
    color: rgb(var(--muted));
    font-size: 0.62rem;
  }

  .owl-table th,
  .owl-table td {
    padding: 0.45rem 0.55rem;
    vertical-align: top;
    font-size: 0.66rem;
  }

  .owl-deadline {
    white-space: nowrap;
  }

  .owl-max {
    color: rgb(var(--muted));
  }

  .owl-thread summary {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    cursor: pointer;
    list-style: none;
  }

  .owl-thread summary::-webkit-details-marker {
    display: none;
  }

  .owl-thread summary::before {
    content: '▸';
    color: rgb(var(--muted));
    font-size: 0.6rem;
    transition: transform 140ms ease;
  }

  .owl-thread[open] summary::before {
    transform: rotate(90deg);
  }

  .owl-count {
    padding: 0.05rem 0.3rem;
    border-radius: 99px;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.4);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.5rem;
  }

  .owl-posts {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
    margin: 0.5rem 0 0.2rem;
    padding-left: 0.6rem;
    border-left: 2px solid rgb(var(--line) / 0.7);
  }

  .owl-post {
    padding: 0.4rem 0.5rem;
    border-radius: 0.4rem;
    background: rgb(var(--paper) / 0.6);
  }

  .owl-post.teacher {
    background: rgb(var(--accent-soft) / 0.5);
  }

  .owl-post-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.4rem;
    font-size: 0.58rem;
  }

  .owl-post-head strong {
    font-size: 0.62rem;
  }

  .owl-post-head span {
    color: rgb(var(--muted));
  }

  .owl-post-head em {
    margin-left: auto;
    color: rgb(var(--sage));
    font-size: 0.58rem;
    font-style: normal;
    font-weight: 600;
  }

  .owl-post pre {
    margin-top: 0.25rem;
    color: rgb(var(--ink));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.6rem;
    line-height: 1.5;
    white-space: pre-wrap;
    word-break: break-word;
  }

  .grade-filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.55rem;
    margin-bottom: 0.7rem;
  }

  .search-wrap {
    position: relative;
    flex: 1;
    min-width: 12rem;
  }

  .search-icon {
    position: absolute;
    top: 50%;
    left: 0.75rem;
    color: rgb(var(--muted));
    pointer-events: none;
    transform: translateY(-50%);
  }

  .search-input {
    padding-left: 2.1rem;
    background: rgb(var(--paper) / 0.6);
  }

  .semester-select {
    width: 11rem;
    background-color: rgb(var(--paper) / 0.6);
  }

  .check-label {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    color: rgb(var(--muted));
    font-size: 0.66rem;
    cursor: pointer;
  }

  .course-cell {
    display: flex;
    flex-direction: column;
    gap: 0.08rem;
  }

  .course-cell strong {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.67rem;
    font-weight: 500;
  }

  .course-cell span {
    color: rgb(var(--muted));
    font-size: 0.65rem;
  }

  .grade-value {
    display: inline-grid;
    min-width: 1.65rem;
    place-items: center;
    padding: 0.14rem 0.35rem;
    border-radius: 0.32rem;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.66rem;
    background: rgb(var(--line) / 0.4);
  }

  .grade-good {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.09);
  }

  .grade-bad {
    color: rgb(var(--rose));
    background: rgb(var(--rose) / 0.09);
  }

  .empty-pad {
    padding: 0.7rem;
  }

  .scholarship-panel {
    margin-bottom: 1rem;
  }

  .scholarship-layout {
    display: grid;
    grid-template-columns: minmax(17rem, 0.95fr) minmax(0, 1.25fr);
    gap: 1.1rem;
    align-items: stretch;
  }

  .scholarship-form {
    display: flex;
    flex-direction: column;
    gap: 0.8rem;
    padding-right: 1.1rem;
    border-right: 1px solid rgb(var(--line) / 0.6);
  }

  .group-field {
    margin: 0;
    padding: 0;
    border: 0;
  }

  .group-field legend {
    padding: 0;
    margin-bottom: 0.4rem;
  }

  .group-chips {
    display: flex;
    gap: 0.35rem;
  }

  .group-chip {
    flex: 1;
    padding: 0.45rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.45rem;
    color: rgb(var(--muted));
    background: rgb(var(--paper) / 0.55);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.68rem;
    cursor: pointer;
    transition: all 140ms ease;
  }

  .group-chip:hover {
    border-color: rgb(var(--accent) / 0.35);
    color: rgb(var(--ink));
  }

  .group-chip.active {
    border-color: rgb(var(--ink));
    color: rgb(var(--paper));
    background: rgb(var(--ink));
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.55rem;
  }

  .span-2 {
    grid-column: span 2;
  }

  .form-grid .input {
    padding: 0.45rem 0.6rem;
    background: rgb(var(--paper) / 0.55);
  }

  .form-grid .label {
    font-size: 0.55rem;
  }

  .scholarship-result {
    display: flex;
    min-height: 24rem;
    flex-direction: column;
  }

  .calc-placeholder {
    display: flex;
    flex: 1;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.4rem;
    color: rgb(var(--muted));
    text-align: center;
  }

  .calc-glyph {
    display: grid;
    place-items: center;
    width: 3.2rem;
    height: 3.2rem;
    margin-bottom: 0.3rem;
    border-radius: 50%;
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft));
  }

  .calc-placeholder strong {
    color: rgb(var(--ink));
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.1rem;
    font-weight: 540;
  }

  .calc-placeholder p {
    max-width: 16rem;
    font-size: 0.68rem;
  }

  .award-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    padding-bottom: 0.9rem;
    border-bottom: 1px solid rgb(var(--line) / 0.6);
  }

  .award-head > div {
    display: flex;
    flex-direction: column;
  }

  .award-amount {
    margin-top: 0.15rem;
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 2.1rem;
    font-weight: 500;
    letter-spacing: -0.025em;
    line-height: 1;
  }

  .award-group {
    margin-top: 0.3rem;
    color: rgb(var(--muted));
    font-size: 0.65rem;
  }

  .award-seal {
    display: grid;
    place-items: center;
    width: 3.1rem;
    height: 3.1rem;
    border-radius: 50%;
    color: rgb(var(--amber));
    background: rgb(var(--amber) / 0.1);
  }

  .award-seal.ineligible {
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.4);
  }

  .calc-stats {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1px;
    margin: 0.8rem 0;
    overflow: hidden;
    border-radius: 0.55rem;
    background: rgb(var(--line) / 0.55);
  }

  .calc-stats > div {
    display: flex;
    flex-direction: column;
    gap: 0.12rem;
    padding: 0.55rem 0.65rem;
    background: rgb(var(--paper) / 0.7);
  }

  .calc-stats span {
    color: rgb(var(--muted));
    font-size: 0.54rem;
  }

  .calc-stats strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.15rem;
    font-weight: 540;
  }

  .check-block {
    margin-top: 0.2rem;
  }

  .check-title {
    display: block;
    margin-bottom: 0.35rem;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.52rem;
    letter-spacing: 0.07em;
    text-transform: uppercase;
  }

  .check-list {
    display: grid;
    grid-template-columns: 1fr;
    gap: 0.25rem;
  }

  .check-list li {
    display: flex;
    align-items: baseline;
    gap: 0.35rem;
    font-size: 0.64rem;
  }

  .check-list li.passed {
    color: rgb(var(--sage));
  }

  .check-list li.failed {
    color: rgb(var(--rose));
  }

  .check-list li span {
    color: rgb(var(--ink));
  }

  .check-list em {
    color: rgb(var(--muted));
    font-size: 0.58rem;
    font-style: normal;
  }

  .group-outcomes {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.35rem;
    margin-top: 0.8rem;
  }

  .group-outcome {
    display: flex;
    flex-direction: column;
    padding: 0.4rem 0.5rem;
    border: 1px solid rgb(var(--line) / 0.6);
    border-radius: 0.4rem;
    background: rgb(var(--paper) / 0.45);
  }

  .group-outcome span {
    color: rgb(var(--muted));
    font-size: 0.52rem;
  }

  .group-outcome strong {
    font-size: 0.62rem;
    font-weight: 600;
  }

  .group-outcome.best {
    border-color: rgb(var(--amber) / 0.4);
    background: rgb(var(--amber) / 0.07);
  }

  .group-outcome.best strong {
    color: rgb(var(--amber));
  }

  .calc-foot {
    margin-top: auto;
    padding-top: 0.8rem;
    color: rgb(var(--muted));
    font-size: 0.54rem;
  }

  @media (max-width: 900px) {
    .mff-grid,
    .scholarship-layout {
      grid-template-columns: 1fr;
    }

    .scholarship-form {
      padding-right: 0;
      padding-bottom: 1rem;
      border-right: 0;
      border-bottom: 1px solid rgb(var(--line) / 0.6);
    }

    .scholarship-result {
      min-height: 18rem;
    }
  }

  @media (max-width: 660px) {
    .mff-summary {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .owl-meta {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .group-outcomes {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .calc-stats {
      grid-template-columns: 1fr;
    }
  }
</style>
