<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, formatDateTime, formatNumber, titleCase } from '../lib/format';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type {
    SisGrade,
    StudyCourse,
    StudyEntryInput,
    StudyOverview,
    StudyRequirementInput,
    StudyStatus,
    StudySummary,
  } from '../lib/types';

  let overview = $state<StudyOverview | null>(null);
  let loading = $state(true);
  let pageError = $state('');
  let syncing = $state(false);
  let refreshing = $state(false);

  const courses = $derived(overview?.courses ?? []);
  const grades = $derived(overview?.grades ?? []);
  const studySummary = $derived<StudySummary | null>(overview?.summary ?? null);

  const courseSummary = $derived.by(() => {
    let ok = 0;
    let atRisk = 0;
    let failed = 0;
    for (const course of courses) {
      if (course.status === 'ok') ok += 1;
      else if (course.status === 'at_risk') atRisk += 1;
      else if (course.status === 'failed') failed += 1;
    }
    return { ok, atRisk, failed, total: courses.length };
  });

  const upcomingDeadlines = $derived.by(() => {
    const now = Date.now();
    const rows: Array<{
      key: string;
      courseCode: string;
      title: string;
      dueAt: string;
      status: StudyStatus;
    }> = [];
    for (const course of courses) {
      for (const assignment of course.assignments) {
        if (!assignment.due_at) continue;
        const due = new Date(assignment.due_at);
        if (Number.isNaN(due.getTime()) || due.getTime() <= now) continue;
        rows.push({
          key: `${course.id}:${assignment.id}`,
          courseCode: course.code,
          title: assignment.title,
          dueAt: assignment.due_at,
          status: assignment.status,
        });
      }
    }
    return rows.sort((a, b) => new Date(a.dueAt).getTime() - new Date(b.dueAt).getTime());
  });

  function statusTone(status: StudyStatus): string {
    if (status === 'ok') return 'badge-sage';
    if (status === 'at_risk') return 'badge-amber';
    if (status === 'failed') return 'badge-rose';
    return '';
  }

  function statusLabel(status: StudyStatus): string {
    if (status === 'ok') return 'OK';
    if (status === 'at_risk') return 'At risk';
    if (status === 'failed') return 'Failed';
    return 'Unknown';
  }

  function gradeLabel(value: number | string | null): string {
    if (value === null || value === '') return '—';
    if (typeof value === 'number') return formatNumber(value, 1);
    return value;
  }

  function gradeStatus(grade: SisGrade): { label: string; tone: string } {
    if (grade.recognized === true) return { label: 'Recognized', tone: 'badge-accent' };
    if (grade.passed === true) return { label: 'Passed', tone: 'badge-sage' };
    if (grade.passed === false) return { label: 'Failed', tone: 'badge-rose' };
    return { label: '—', tone: '' };
  }

  function componentLabel(component: string): string {
    if (component === 'assignments_passed') return 'Assignments';
    if (component === 'attendance') return 'Attendance';
    if (component === 'exam') return 'Exam';
    if (component === 'assessment') return 'Assessment';
    return component.replace(/_/g, ' ');
  }

  function progressPercent(current: number | null, required: number | null, maximum: number | null): number {
    if (current === null || current === undefined) return 0;
    const denom = maximum ?? required ?? current;
    if (!denom || denom <= 0) return 0;
    const pct = (current / denom) * 100;
    if (pct < 0) return 0;
    if (pct > 100) return 100;
    return pct;
  }

  function progressColor(status: StudyStatus): string {
    if (status === 'ok') return 'rgb(var(--sage))';
    if (status === 'at_risk') return 'rgb(var(--amber))';
    if (status === 'failed') return 'rgb(var(--rose))';
    return 'rgb(var(--muted))';
  }

  async function load(): Promise<void> {
    loading = true;
    pageError = '';
    try {
      applyOverview(await api.getStudy());
    } catch (error) {
      pageError = errorMessage(error);
    } finally {
      loading = false;
    }
  }

  async function syncRecodex(): Promise<void> {
    syncing = true;
    try {
      await api.syncRecodex();
      toasts.success('ReCodEx sync triggered.');
      applyOverview(await api.getStudy());
    } catch (error) {
      toasts.error(errorMessage(error));
    } finally {
      syncing = false;
    }
  }

  async function refreshSources(): Promise<void> {
    refreshing = true;
    try {
      const result = await api.refreshStudy();
      toasts.success(`Refreshed ${result.courses.length} course(s).`);
      applyOverview(await api.getStudy());
    } catch (error) {
      toasts.error(errorMessage(error));
    } finally {
      refreshing = false;
    }
  }

  type EntryForm = {
    kind: string;
    name: string;
    score: string;
    max_score: string;
    passed: boolean;
    occurred_at: string;
    note: string;
  };

  let entryForms = $state<Record<number, EntryForm>>({});

  function emptyEntryForm(): EntryForm {
    return {
      kind: 'assessment',
      name: '',
      score: '',
      max_score: '',
      passed: false,
      occurred_at: '',
      note: '',
    };
  }

  function applyOverview(next: StudyOverview): void {
    const forms: Record<number, EntryForm> = {};
    for (const course of next.courses) {
      forms[course.id] = entryForms[course.id] ?? emptyEntryForm();
    }
    entryForms = forms;
    overview = next;
  }

  function ensureForm(courseId: number): void {
    if (!entryForms[courseId]) {
      entryForms[courseId] = emptyEntryForm();
    }
  }

  async function addEntry(courseId: number): Promise<void> {
    ensureForm(courseId);
    const form = entryForms[courseId];
    const body: StudyEntryInput = {
      kind: form.kind,
      name: form.name || null,
      score: form.score === '' ? null : Number(form.score),
      max_score: form.max_score === '' ? null : Number(form.max_score),
      passed: form.passed,
      occurred_at: form.occurred_at || null,
      note: form.note || null,
    };
    try {
      await api.addStudyEntry(courseId, body);
      toasts.success('Entry added.');
      applyOverview(await api.getStudy());
      form.name = '';
      form.score = '';
      form.max_score = '';
      form.note = '';
    } catch (error) {
      toasts.error(errorMessage(error));
    }
  }

  async function logAbsence(courseId: number): Promise<void> {
    try {
      await api.addStudyEntry(courseId, { kind: 'absence', passed: false });
      toasts.success('Absence logged.');
      applyOverview(await api.getStudy());
    } catch (error) {
      toasts.error(errorMessage(error));
    }
  }

  async function deleteEntry(id: number): Promise<void> {
    try {
      await api.deleteStudyEntry(id);
      toasts.success('Entry removed.');
      applyOverview(await api.getStudy());
    } catch (error) {
      toasts.error(errorMessage(error));
    }
  }

  let requirementEdits = $state<Record<string, string>>({});

  function reqKey(courseId: number, component: string): string {
    return `${courseId}:${component}`;
  }

  function getReqValue(courseId: number, component: string, current: number | null): string {
    const key = reqKey(courseId, component);
    if (requirementEdits[key] !== undefined) return requirementEdits[key];
    return current === null || current === undefined ? '' : String(current);
  }

  async function saveRequirement(course: StudyCourse, component: string): Promise<void> {
    const key = reqKey(course.id, component);
    const val = requirementEdits[key];
    const target = val === '' || val === undefined ? null : Number(val);
    const existing = course.components.find((c) => c.component === component);
    const config = existing?.detail ?? {};
    const requirements: StudyRequirementInput[] = [
      {
        component,
        target,
        config,
      },
    ];
    try {
      await api.updateStudyRequirements(course.id, requirements);
      toasts.success('Threshold updated.');
      applyOverview(await api.getStudy());
      delete requirementEdits[key];
    } catch (error) {
      toasts.error(errorMessage(error));
    }
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Progress"
  title="Study."
  lede="Course progress, ReCodEx assignments, and manual entries in one place."
>
  <button class="btn btn-secondary" type="button" onclick={syncRecodex} disabled={syncing}>
    {#if syncing}<Spinner size={14} />{:else}<Icon name="refresh" size={14} />{/if}
    Sync ReCodEx
  </button>
  <button class="btn btn-secondary" type="button" onclick={refreshSources} disabled={refreshing}>
    {#if refreshing}<Spinner size={14} />{:else}<Icon name="refresh" size={14} />{/if}
    Refresh sources
  </button>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Reload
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

<div class="study-summary">
  <article class="study-stat">
    <span class="eyebrow">Courses</span>
    <strong>{loading ? '—' : courseSummary.total}</strong>
    <span>Total tracked</span>
  </article>
  <article class="study-stat">
    <span class="eyebrow">Credits earned</span>
    <strong>{loading ? '—' : studySummary ? formatNumber(studySummary.credits_earned, 1) : '—'}</strong>
    <span>{studySummary ? `of ${formatNumber(studySummary.credits_attempted, 1)} attempted` : 'From SIS records'}</span>
  </article>
  <article class="study-stat">
    <span class="eyebrow">Weighted average</span>
    <strong>{loading ? '—' : studySummary?.weighted_average != null ? formatNumber(studySummary.weighted_average, 2) : '—'}</strong>
    <span>SIS weighted</span>
  </article>
  <article class="study-stat">
    <span class="eyebrow">OK</span>
    <strong>{loading ? '—' : courseSummary.ok}</strong>
    <span>On track</span>
  </article>
  <article class="study-stat">
    <span class="eyebrow">At risk</span>
    <strong>{loading ? '—' : courseSummary.atRisk}</strong>
    <span>Needs attention</span>
  </article>
  <article class="study-stat">
    <span class="eyebrow">Failed</span>
    <strong>{loading ? '—' : courseSummary.failed}</strong>
    <span>Not passing</span>
  </article>
</div>

{#if loading}
  <div class="stack">
    {#each [0, 1, 2] as slot (slot)}
      <div class="skeleton" style="height:16rem"></div>
    {/each}
  </div>
{:else}
  <section class="panel study-panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">SIS</span>
        <h2>Grades &amp; credits.</h2>
        <p class="panel-sub">Imported transcript rows and the credit arithmetic behind them.</p>
      </div>
      <span class="badge">{grades.length} grades</span>
    </div>

    {#if studySummary}
      <div class="credit-summary">
        <div class="credit-stat">
          <span class="eyebrow">Credits</span>
          <strong>{formatNumber(studySummary.credits_earned, 1)} / {formatNumber(studySummary.credits_attempted, 1)}</strong>
          <span>Earned / attempted</span>
        </div>
        <div class="credit-stat">
          <span class="eyebrow">Weighted average</span>
          <strong>{studySummary.weighted_average === null ? '—' : formatNumber(studySummary.weighted_average, 2)}</strong>
          <span>SIS grades</span>
        </div>
        <div class="credit-stat">
          <span class="eyebrow">Graded</span>
          <strong>{formatNumber(studySummary.graded_courses)}</strong>
          <span>Courses with a grade</span>
        </div>
        <div class="credit-stat">
          <span class="eyebrow">Failed</span>
          <strong>{formatNumber(studySummary.failed_courses)}</strong>
          <span>Failed attempts</span>
        </div>
        <div class="credit-stat">
          <span class="eyebrow">Recognized</span>
          <strong>{formatNumber(studySummary.recognized_courses)}</strong>
          <span>Excluded from average</span>
        </div>
      </div>
    {/if}

    {#if grades.length === 0}
      <div class="empty-pad">
        <EmptyState
          title="No SIS grades yet."
          description="No SIS export has been imported. Bring one in to see grades, credits, and the weighted average here."
          icon="school"
        >
          <div class="row" style="justify-content:center">
            <a class="btn btn-secondary btn-sm" href="#/mff">
              <Icon name="upload" size={14} />
              Import a SIS export
            </a>
          </div>
        </EmptyState>
      </div>
    {:else}
      <div class="table-wrap grades-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Course</th>
              <th>Semester</th>
              <th>Control</th>
              <th class="num">Grade</th>
              <th class="num">Credits</th>
              <th>Status</th>
              <th class="num">Attempt</th>
            </tr>
          </thead>
          <tbody>
            {#each grades as grade (grade.id)}
              {@const status = gradeStatus(grade)}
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
                  <span
                    class="grade-value"
                    class:grade-good={grade.passed === true && grade.recognized !== true}
                    class:grade-bad={grade.passed === false}
                  >
                    {gradeLabel(grade.grade_value)}
                  </span>
                </td>
                <td class="num mono">{grade.credits === null ? '—' : formatNumber(grade.credits, 1)}</td>
                <td><span class="badge {status.tone}">{status.label}</span></td>
                <td class="num mono">{grade.attempt ?? '—'}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>

  <section class="panel study-panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">Upcoming</span>
        <h2>Deadlines.</h2>
        <p class="panel-sub">Future ReCodEx assignment due dates across every tracked course.</p>
      </div>
      <span class="badge">{upcomingDeadlines.length} upcoming</span>
    </div>

    {#if upcomingDeadlines.length === 0}
      <div class="empty-pad">
        <EmptyState
          title="No upcoming deadlines."
          description="Assignments with a future due date will appear here."
          icon="calendar"
        />
      </div>
    {:else}
      <div class="table-wrap deadlines-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Course</th>
              <th>Assignment</th>
              <th>Due</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {#each upcomingDeadlines as deadline (deadline.key)}
              <tr>
                <td><span class="badge">{deadline.courseCode}</span></td>
                <td>{deadline.title}</td>
                <td class="mono">{formatDate(deadline.dueAt)}</td>
                <td><span class="badge {statusTone(deadline.status)}">{statusLabel(deadline.status)}</span></td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>

  <div class="section-head courses-head">
    <span class="eyebrow">Courses</span>
    <h2>Courses.</h2>
  </div>

  {#if courses.length === 0}
    <div class="panel">
      <EmptyState
        title="No courses yet."
        description="Sync ReCodEx or refresh sources to pull course progress."
        icon="book"
      >
        <div class="row" style="justify-content:center">
          <button class="btn btn-primary" type="button" onclick={syncRecodex} disabled={syncing}>
            {#if syncing}<Spinner size={14} />{:else}<Icon name="refresh" size={14} />{/if}
            Sync ReCodEx
          </button>
          <button class="btn btn-secondary" type="button" onclick={refreshSources} disabled={refreshing}>
            Refresh sources
          </button>
        </div>
      </EmptyState>
    </div>
  {:else}
    <div class="study-grid">
    {#each courses as course (course.id)}
      <section class="panel course-panel">
        <div class="panel-head">
          <div>
            <div class="course-title-row">
              <h2>{course.name}</h2>
              <span class="badge">{course.code}</span>
              <span class="badge">{course.source}</span>
            </div>
            <p class="panel-sub">
              {course.semester ? `Semester ${course.semester}` : 'No semester'}
              {course.refreshed_at ? ` · Refreshed ${formatDateTime(course.refreshed_at)}` : ''}
            </p>
          </div>
          <span class="badge {statusTone(course.status)}">{statusLabel(course.status)}</span>
        </div>

        <div class="components">
          {#each course.components as comp}
            <div class="component-row">
              <div class="component-head">
                <div>
                  <strong>{componentLabel(comp.component)}</strong>
                  <span class="component-meta">
                    {#if comp.component === 'attendance'}
                      {comp.current ?? 0}/{comp.maximum ?? comp.required ?? 0} absences
                    {:else if comp.component === 'assignments_passed'}
                      {comp.current ?? 0}/3
                    {:else if comp.component === 'exam'}
                      {comp.current === 1 ? 'Pass' : comp.current === 0 ? 'Fail' : 'Unknown'}
                    {:else}
                      {comp.current ?? 0}{comp.required !== null && comp.required !== undefined ? ` / ${comp.required}` : ''}
                    {/if}
                  </span>
                </div>
                <span class="badge {statusTone(comp.status)}">{statusLabel(comp.status)}</span>
              </div>
              {#if comp.component !== 'exam'}
                <div class="progress-bar">
                  <span
                    style={`width:${progressPercent(comp.current, comp.required, comp.maximum)}%; background:${progressColor(comp.status)}`}
                  ></span>
                </div>
              {/if}
              <div class="threshold-row">
                <span class="threshold-label">Target</span>
                <input
                  class="input threshold-input"
                  type="number"
                  value={getReqValue(course.id, comp.component, comp.required)}
                  oninput={(e) => {
                    const key = reqKey(course.id, comp.component);
                    requirementEdits[key] = (e.currentTarget as HTMLInputElement).value;
                  }}
                />
                <button class="btn btn-sm btn-secondary" type="button" onclick={() => saveRequirement(course, comp.component)}>
                  Save
                </button>
              </div>
            </div>
          {/each}
        </div>

        {#if course.assignments.length > 0}
          <div class="section">
            <div class="section-head">
              <span class="eyebrow">ReCodEx</span>
              <h3>Assignments</h3>
            </div>
            <div class="table-wrap assignments-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>Title</th>
                    <th>Due</th>
                    <th class="num">Points</th>
                    <th class="num">Tests</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {#each course.assignments as assignment (assignment.id)}
                    <tr>
                      <td>
                        <div class="assignment-title">
                          <span class="status-dot" class:ok={assignment.status === 'ok'} class:risk={assignment.status === 'at_risk'} class:bad={assignment.status === 'failed'}></span>
                          <span>{assignment.title}</span>
                        </div>
                      </td>
                      <td class="mono">{assignment.due_at ? formatDate(assignment.due_at) : '—'}</td>
                      <td class="num mono">{assignment.points ?? 0}{#if (assignment.bonus_points ?? 0) > 0}+{assignment.bonus_points}{/if}/{assignment.max_points ?? 0}</td>
                      <td class="num mono">{assignment.tests_passed ?? 0}/{assignment.tests_total ?? 0}</td>
                      <td><span class="badge {statusTone(assignment.status)}">{statusLabel(assignment.status)}</span></td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          </div>
        {/if}

        <div class="section">
          <div class="section-head">
            <span class="eyebrow">Manual</span>
            <h3>Entries</h3>
          </div>
          <div class="manual-grid">
            <form
              class="manual-form"
              onsubmit={(e) => {
                e.preventDefault();
                void addEntry(course.id);
              }}
            >
              <div class="form-row">
                <label class="field">
                  <span class="label">Kind</span>
                  <select class="select" bind:value={entryForms[course.id].kind} onfocus={() => ensureForm(course.id)}>
                    <option value="assessment">Assessment</option>
                    <option value="absence">Absence</option>
                    <option value="exam">Exam</option>
                  </select>
                </label>
                <label class="field">
                  <span class="label">Name</span>
                  <input class="input" bind:value={entryForms[course.id].name} onfocus={() => ensureForm(course.id)} placeholder="e.g. Midterm" />
                </label>
              </div>
              <div class="form-row">
                <label class="field">
                  <span class="label">Score</span>
                  <input class="input" type="number" bind:value={entryForms[course.id].score} onfocus={() => ensureForm(course.id)} />
                </label>
                <label class="field">
                  <span class="label">Max</span>
                  <input class="input" type="number" bind:value={entryForms[course.id].max_score} onfocus={() => ensureForm(course.id)} />
                </label>
                <label class="field">
                  <span class="label">Date</span>
                  <input class="input" type="date" bind:value={entryForms[course.id].occurred_at} onfocus={() => ensureForm(course.id)} />
                </label>
              </div>
              <label class="check">
                <input type="checkbox" bind:checked={entryForms[course.id].passed} onfocus={() => ensureForm(course.id)} />
                <span>Passed</span>
              </label>
              <label class="field">
                <span class="label">Note</span>
                <input class="input" bind:value={entryForms[course.id].note} onfocus={() => ensureForm(course.id)} placeholder="Optional" />
              </label>
              <div class="row">
                <button class="btn btn-primary btn-sm" type="submit">Add entry</button>
                {#if course.components.some((c) => c.component === 'attendance')}
                  <button class="btn btn-secondary btn-sm" type="button" onclick={() => logAbsence(course.id)}>
                    Log absence
                  </button>
                {/if}
              </div>
            </form>
            <div class="entries-list">
              {#if course.entries.length === 0}
                <p class="muted">No entries yet.</p>
              {:else}
                {#each course.entries as entry (entry.id)}
                  <div class="entry-row">
                    <div>
                      <strong>{entry.name || entry.kind}</strong>
                      <span class="entry-meta">
                        {entry.kind}
                        {entry.score !== null && entry.max_score !== null ? ` · ${entry.score}/${entry.max_score}` : ''}
                        {entry.occurred_at ? ` · ${formatDate(entry.occurred_at)}` : ''}
                        {entry.passed === true ? ' · Passed' : entry.passed === false ? ' · Failed' : ''}
                      </span>
                      {#if entry.note}<p class="entry-note">{entry.note}</p>{/if}
                    </div>
                    <button class="icon-btn" type="button" aria-label="Delete entry" onclick={() => deleteEntry(entry.id)}>
                      <Icon name="trash" size={15} />
                    </button>
                  </div>
                {/each}
              {/if}
            </div>
          </div>
        </div>
      </section>
    {/each}
  </div>
  {/if}
{/if}

<style>
  .study-summary {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 1px;
    margin-bottom: 1rem;
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.75);
    border-radius: 0.85rem;
    background: rgb(var(--line) / 0.6);
  }

  .study-stat {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    padding: 0.9rem 1.1rem;
    background: rgb(var(--surface) / 0.92);
  }

  .study-stat .eyebrow::before {
    display: none;
  }

  .study-stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.25rem;
    font-weight: 540;
  }

  .study-stat > span:last-child {
    color: rgb(var(--muted));
    font-size: 0.6rem;
  }

  .study-panel {
    margin-bottom: 1rem;
    padding: 1.3rem;
  }

  .panel-head h2 {
    margin-top: 0.15rem;
    font-size: 1.4rem;
  }

  .credit-summary {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 1px;
    margin-bottom: 1rem;
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 0.7rem;
    background: rgb(var(--line) / 0.55);
  }

  .credit-stat {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    padding: 0.65rem 0.8rem;
    background: rgb(var(--paper) / 0.7);
  }

  .credit-stat .eyebrow::before {
    display: none;
  }

  .credit-stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.1rem;
    font-weight: 540;
  }

  .credit-stat > span:last-child {
    color: rgb(var(--muted));
    font-size: 0.58rem;
  }

  .grades-wrap {
    max-height: 28rem;
    overflow: auto;
  }

  .deadlines-wrap {
    max-height: 20rem;
    overflow: auto;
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

  .courses-head {
    margin: 1.4rem 0 0.7rem;
  }

  .section-head h2 {
    font-size: 1.3rem;
  }

  .study-grid {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .course-panel {
    padding: 1.3rem;
  }

  .panel-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .course-title-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
  }

  .course-title-row h2 {
    font-size: 1.4rem;
  }

  .panel-sub {
    margin-top: 0.25rem;
    color: rgb(var(--muted));
    font-size: 0.7rem;
  }

  .components {
    display: flex;
    flex-direction: column;
    gap: 0.9rem;
    margin-bottom: 1rem;
  }

  .component-row {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    padding: 0.8rem 0.9rem;
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.5);
  }

  .component-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
  }

  .component-head strong {
    font-size: 0.85rem;
  }

  .component-meta {
    margin-left: 0.5rem;
    color: rgb(var(--muted));
    font-size: 0.7rem;
  }

  .progress-bar {
    height: 6px;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.4);
  }

  .progress-bar span {
    display: block;
    height: 100%;
    border-radius: inherit;
  }

  .threshold-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .threshold-label {
    color: rgb(var(--muted));
    font-size: 0.65rem;
  }

  .threshold-input {
    width: 6rem;
    padding: 0.35rem 0.5rem;
  }

  .section {
    margin-top: 1rem;
  }

  .section-head {
    display: flex;
    align-items: baseline;
    gap: 0.6rem;
    margin-bottom: 0.6rem;
  }

  .section-head h3 {
    font-size: 1.1rem;
  }

  .assignments-wrap {
    max-height: 18rem;
    overflow: auto;
  }

  .assignment-title {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .status-dot {
    width: 0.4rem;
    height: 0.4rem;
    border-radius: 50%;
    background: rgb(var(--muted));
  }

  .status-dot.ok {
    background: rgb(var(--sage));
  }

  .status-dot.risk {
    background: rgb(var(--amber));
  }

  .status-dot.bad {
    background: rgb(var(--rose));
  }

  .manual-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 1rem;
  }

  .manual-form {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
    padding: 0.9rem;
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.5);
  }

  .form-row {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.6rem;
  }

  .entries-list {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
    padding: 0.9rem;
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.5);
    max-height: 18rem;
    overflow: auto;
  }

  .entry-row {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.8rem;
    padding-bottom: 0.6rem;
    border-bottom: 1px solid rgb(var(--line) / 0.5);
  }

  .entry-row:last-child {
    padding-bottom: 0;
    border-bottom: 0;
  }

  .entry-meta {
    display: block;
    color: rgb(var(--muted));
    font-size: 0.65rem;
  }

  .entry-note {
    margin-top: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.65rem;
  }

  @media (max-width: 1180px) {
    .study-summary {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }

    .credit-summary {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }

  @media (max-width: 980px) {
    .study-summary {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .credit-summary {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .manual-grid {
      grid-template-columns: 1fr;
    }

    .form-row {
      grid-template-columns: 1fr;
    }
  }

  @media (max-width: 820px) {
    .course-panel,
    .study-panel {
      padding: 1rem;
    }
  }
</style>
