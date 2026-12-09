<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import { api, errorMessage } from '../lib/api';
  import type {
    EgoChatResult,
    EgoMessage,
    EgoNudge,
    EgoNudgeResult,
    EgoScanResult,
    EgoStatus,
  } from '../lib/types';

  let loading = $state(true);
  let error = $state('');
  let status = $state<EgoStatus | null>(null);
  let messages = $state<EgoMessage[]>([]);
  let nudges = $state<EgoNudge[]>([]);
  let scan = $state<EgoScanResult | null>(null);
  let scanError = $state('');
  let scanning = $state(false);
  let nudging = $state(false);
  let nudgeResult = $state<EgoNudgeResult | null>(null);
  let testingTelegram = $state(false);
  let telegramResult = $state<string>('');
  let draft = $state('');
  let sending = $state(false);
  let chatError = $state('');

  const findings = $derived(scan?.findings ?? []);
  const canChat = $derived(status?.enabled !== false);

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      status = await api.getEgoStatus();
      const [history, recent] = await Promise.all([
        api.getEgoMessages({ channel: 'web', limit: 100 }),
        api.getEgoNudges(12),
      ]);
      messages = history.messages ?? [];
      nudges = recent.nudges ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  async function runScan(): Promise<void> {
    scanning = true;
    scanError = '';
    try {
      scan = await api.scanEgo();
    } catch (failure) {
      scanError = errorMessage(failure);
    } finally {
      scanning = false;
    }
  }

  async function forceNudge(): Promise<void> {
    nudging = true;
    nudgeResult = null;
    error = '';
    try {
      nudgeResult = await api.nudgeEgo();
      nudges = (await api.getEgoNudges(12)).nudges ?? [];
      status = await api.getEgoStatus();
      await runScan();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      nudging = false;
    }
  }

  async function testTelegram(): Promise<void> {
    testingTelegram = true;
    telegramResult = '';
    try {
      const result = await api.testEgoTelegram();
      const suffix = result.reason || result.error ? ` — ${result.reason ?? result.error}` : '';
      telegramResult = `${result.status}${suffix}`;
    } catch (failure) {
      telegramResult = errorMessage(failure);
    } finally {
      testingTelegram = false;
    }
  }

  async function send(): Promise<void> {
    const text = draft.trim();
    if (!text || sending) return;
    sending = true;
    chatError = '';
    const optimistic: EgoMessage = {
      id: -Date.now(),
      conversation_id: 0,
      role: 'user',
      content: text,
      meta: {},
      created_at: new Date().toISOString(),
    };
    messages = [...messages, optimistic];
    draft = '';
    try {
      const result: EgoChatResult = await api.chatWithEgo({ message: text, channel: 'web' });
      const history = await api.getEgoMessages({ channel: 'web', limit: 100 });
      messages = history.messages ?? [];
      if (result.degraded) {
        chatError = 'Gemini is offline — this reply came from the deterministic fallback.';
      }
    } catch (failure) {
      chatError = errorMessage(failure);
      messages = messages.filter((message) => message.id !== optimistic.id);
      draft = text;
    } finally {
      sending = false;
    }
  }

  function onComposerKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  }

  function severityClass(severity: number): string {
    if (severity >= 4) return 'badge badge-rose';
    if (severity >= 3) return 'badge badge-amber';
    if (severity >= 2) return 'badge badge-accent';
    return 'badge';
  }

  function shortTime(value: string | null): string {
    if (!value) return '—';
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return value;
    return new Intl.DateTimeFormat(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(parsed);
  }

  onMount(async () => {
    await load();
    if (status?.enabled !== false) await runScan();
  });
</script>

<PageHeader
  eyebrow="Mentor · Accountability"
  title="Ego Jinpachi."
  lede="He reads the same plan you wrote, then refuses to let it rot. Ask him what to do, force a nudge to your phone, or watch the accountability scan find what you are avoiding."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={forceNudge} disabled={nudging || !canChat}>
    <Icon name="alert" size={15} />
    {nudging ? 'Sending…' : 'Make him yell'}
  </button>
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={load}>
      Retry
    </button>
  </div>
{/if}

<section class="status-strip" aria-label="Ego status">
  <div class="panel status-tile">
    <span class="eyebrow">State · Stav</span>
    <strong class:bad={status?.enabled === false}>
      {status?.enabled === false ? 'Disabled' : 'Watching'}
    </strong>
    <span class="muted">tone {status?.tone ?? '—'}</span>
  </div>
  <div class="panel status-tile">
    <span class="eyebrow">Brain · Gemini</span>
    <strong class:bad={status?.gemini_configured === false}>
      {status?.gemini_configured ? 'Online' : 'Fallback'}
    </strong>
    <span class="muted">{status?.gemini_model ?? 'no model'}</span>
  </div>
  <div class="panel status-tile">
    <span class="eyebrow">Phone · Telegram</span>
    <strong class:bad={status?.telegram_configured === false}>
      {status?.telegram_configured ? 'Connected' : 'Offline'}
    </strong>
    <span class="muted">{status?.last_nudge_at ? `last ${shortTime(status.last_nudge_at)}` : 'no nudges yet'}</span>
  </div>
  <div class="panel status-tile">
    <span class="eyebrow">Today · Dnes</span>
    <strong>{status?.nudges_today ?? 0}</strong>
    <span class="muted">
      nudges · quiet {status?.quiet_hours.start ?? '—'}–{status?.quiet_hours.end ?? '—'}
      {status?.quiet_hours.active ? ' (active)' : ''}
    </span>
  </div>
</section>

{#if !canChat}
  <div class="alert alert-warn" role="status" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>Ego is disabled in System · Modules. Re-enable the module to talk to him.</span>
  </div>
{/if}

<div class="ego-grid">
  <section class="panel chat-panel" aria-label="Conversation with Ego">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Konverzace · Conversation</div>
        <h2 style="margin-top:.3rem">Say it. Then do it.</h2>
      </div>
      <span class="badge">{messages.length} messages</span>
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:20rem"></div>
      {:else if messages.length === 0}
        <EmptyState
          title="Nothing said yet."
          description="Tell him what you are avoiding, or what you finished. He answers from the real state of your plan, not from flattery."
          icon="spark"
        />
      {:else}
        <div class="messages" aria-live="polite">
          {#each messages as message (message.id)}
            <article class:from-user={message.role === 'user'} class="message">
              <span class="message-role">{message.role === 'user' ? 'You' : 'Ego'}</span>
              <p>{message.content}</p>
              <span class="message-time">{shortTime(message.created_at)}</span>
            </article>
          {/each}
          {#if sending}
            <div class="typing"><span></span><span></span><span></span></div>
          {/if}
        </div>
      {/if}
    </div>
    <div class="composer">
      {#if chatError}
        <p class="hint bad">{chatError}</p>
      {/if}
      <textarea
        class="textarea"
        bind:value={draft}
        onkeydown={onComposerKeydown}
        placeholder="Report progress, argue, or ask what to do next…"
        aria-label="Message Ego Jinpachi"
        disabled={!canChat || sending}
      ></textarea>
      <div class="composer-actions">
        <span class="hint">Enter sends · Shift+Enter adds a line</span>
        <button
          class="btn btn-primary"
          type="button"
          onclick={send}
          disabled={!canChat || sending || !draft.trim()}
        >
          {sending ? 'Thinking…' : 'Send'}
        </button>
      </div>
    </div>
  </section>

  <div class="side">
    <section class="panel" aria-label="Accountability scan">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Scan · Nálezy</div>
          <h2 style="margin-top:.3rem">What he sees.</h2>
        </div>
        <button
          class="btn btn-sm btn-secondary"
          type="button"
          onclick={runScan}
          disabled={scanning || !canChat}
        >
          <Icon name="refresh" size={13} />
          {scanning ? 'Scanning…' : 'Scan'}
        </button>
      </div>
      <div class="panel-body">
        {#if scanError}
          <p class="hint bad">{scanError}</p>
        {:else if !scan}
          <p class="muted">Run a scan to see the findings.</p>
        {:else}
          <div class="scan-meta">
            <span class={severityClass(scan.severity)}>severity {scan.severity}/4</span>
            <span class="badge" class:badge-sage={scan.eligible} class:badge-amber={!scan.eligible}>
              {scan.eligible ? 'nudge allowed' : 'nudge held'}
            </span>
            {#if scan.cooldown_minutes_remaining > 0}
              <span class="badge">cooldown {scan.cooldown_minutes_remaining}m</span>
            {/if}
            {#if scan.quiet_hours.active}
              <span class="badge badge-amber">quiet hours</span>
            {/if}
          </div>
          {#if findings.length === 0}
            <p class="muted" style="margin-top:.8rem">
              No findings. Do not mistake a clean scan for progress.
            </p>
          {:else}
            <ul class="findings">
              {#each findings as finding (`${finding.kind}-${finding.title}`)}
                <li>
                  <span class={severityClass(finding.severity)}>{finding.severity}</span>
                  <div>
                    <strong>{finding.title}</strong>
                    <span class="muted">{finding.detail}</span>
                    <span class="kind">{finding.kind}</span>
                  </div>
                </li>
              {/each}
            </ul>
          {/if}
        {/if}
      </div>
    </section>

    <section class="panel" aria-label="Recent nudges">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Nudges · Výzvy</div>
          <h2 style="margin-top:.3rem">Recent pressure.</h2>
        </div>
        <button
          class="btn btn-sm btn-ghost"
          type="button"
          onclick={testTelegram}
          disabled={testingTelegram || !canChat}
        >
          {testingTelegram ? 'Testing…' : 'Test Telegram'}
        </button>
      </div>
      <div class="panel-body">
        {#if telegramResult}
          <p class="hint" class:bad={telegramResult.includes('failed') || telegramResult.includes('skipped')}>
            Telegram: {telegramResult}
          </p>
        {/if}
        {#if nudgeResult}
          <p class="hint" class:bad={nudgeResult.status !== 'sent'}>
            Last manual push: {nudgeResult.status}
            {nudgeResult.reason ? ` — ${nudgeResult.reason}` : ''}
          </p>
        {/if}
        {#if nudges.length === 0}
          <p class="muted">No nudges yet. That is not a compliment.</p>
        {:else}
          <ul class="nudges">
            {#each nudges as nudge (nudge.id)}
              <li>
                <div class="nudge-head">
                  <span class="badge" class:badge-sage={nudge.status === 'sent'} class:badge-rose={nudge.status === 'failed'} class:badge-amber={nudge.status === 'skipped'}>
                    {nudge.status}
                  </span>
                  <span class="muted">
                    {nudge.kind} · {shortTime(nudge.created_at)}
                  </span>
                </div>
                <p>{nudge.message}</p>
                {#if nudge.error}
                  <span class="hint bad">{nudge.error}</span>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    </section>
  </div>
</div>

<style>
  .status-strip {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.75rem;
    margin-bottom: 1rem;
  }

  .status-tile {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    padding: 0.9rem 1rem;
  }

  .status-tile strong {
    font-size: 1.05rem;
  }

  .status-tile .muted {
    font-size: 0.66rem;
  }

  .ego-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
  }

  .side {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .chat-panel {
    display: flex;
    flex-direction: column;
  }

  .messages {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
    max-height: 34rem;
    min-height: 18rem;
    overflow-y: auto;
    padding: 0.4rem 0.2rem 0.6rem;
  }

  .message {
    max-width: 88%;
    padding: 0.65rem 0.8rem;
    border: 1px solid rgb(var(--line) / 0.8);
    border-radius: 0.8rem 0.8rem 0.8rem 0.2rem;
    background: rgb(var(--surface));
  }

  .message.from-user {
    align-self: flex-end;
    border-color: rgb(var(--accent) / 0.35);
    border-radius: 0.8rem 0.8rem 0.2rem 0.8rem;
    background: rgb(var(--accent-soft));
  }

  .message p {
    margin: 0.15rem 0 0.25rem;
    font-size: 0.82rem;
    line-height: 1.5;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .message-role {
    color: rgb(var(--muted));
    font-size: 0.58rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .message-time {
    color: rgb(var(--muted));
    font-size: 0.56rem;
  }

  .typing {
    display: flex;
    align-self: flex-start;
    gap: 0.25rem;
    padding: 0.6rem 0.8rem;
  }

  .typing span {
    width: 0.35rem;
    height: 0.35rem;
    border-radius: 50%;
    background: rgb(var(--muted));
    animation: blink 1.2s infinite ease-in-out;
  }

  .typing span:nth-child(2) {
    animation-delay: 0.15s;
  }

  .typing span:nth-child(3) {
    animation-delay: 0.3s;
  }

  @keyframes blink {
    0%,
    80%,
    100% {
      opacity: 0.25;
    }
    40% {
      opacity: 1;
    }
  }

  .composer {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    padding: 0.9rem 1.35rem 1.2rem;
    border-top: 1px solid rgb(var(--line) / 0.7);
  }

  .composer .textarea {
    min-height: 4.2rem;
  }

  .composer-actions {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
  }

  .scan-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .findings,
  .nudges {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    padding: 0;
    margin: 0.8rem 0 0;
    list-style: none;
  }

  .findings li {
    display: flex;
    align-items: flex-start;
    gap: 0.55rem;
    padding-bottom: 0.55rem;
    border-bottom: 1px solid rgb(var(--line) / 0.5);
  }

  .findings li:last-child {
    border-bottom: 0;
    padding-bottom: 0;
  }

  .findings div {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    min-width: 0;
  }

  .findings strong {
    font-size: 0.76rem;
  }

  .findings .muted {
    font-size: 0.66rem;
  }

  .findings .kind {
    color: rgb(var(--muted));
    font-size: 0.56rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }

  .nudges li {
    padding-bottom: 0.55rem;
    border-bottom: 1px solid rgb(var(--line) / 0.5);
  }

  .nudges li:last-child {
    border-bottom: 0;
    padding-bottom: 0;
  }

  .nudge-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }

  .nudge-head .muted {
    font-size: 0.6rem;
  }

  .nudges p {
    margin: 0.3rem 0 0;
    font-size: 0.72rem;
    line-height: 1.5;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .bad {
    color: rgb(var(--rose, 180 60 60));
  }

  @media (max-width: 1000px) {
    .status-strip {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .ego-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
