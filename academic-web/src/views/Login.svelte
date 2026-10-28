<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { auth } from '../lib/stores/auth.svelte';

  let pin = $state('');
  let totp = $state('');
  let showPin = $state(false);

  const needsCredentials = $derived(auth.pinRequired || auth.totpRequired);

  async function submit(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    await auth.login(pin, totp);
  }
</script>

<div class="login-screen">
  <section class="login-art">
    <a class="brand" href="#/" style="padding:0">
      <span class="brand-mark">A</span>
      <span>
        <span class="brand-name">Academic OS</span>
        <span class="brand-sub">Private study workspace</span>
      </span>
    </a>

    <blockquote>
      A quieter way<br />to <em>remember.</em>
    </blockquote>

    <footer>Spaced repetition · Academic records · Local-first</footer>
  </section>

  <section class="login-panel">
    <div class="login-card">
      <span class="brand-mark">A</span>
      <div class="eyebrow" style="margin-bottom:.7rem">Welcome back</div>
      <h1>Your study desk awaits.</h1>
      <p class="lede">
        {#if needsCredentials}
          Enter your credentials to unlock this workspace. Your session is signed and stays on
          this device.
        {:else}
          This workspace is protected by your private network. Continue to open your study desk.
        {/if}
      </p>

      {#if auth.error}
        <div class="alert alert-error" style="margin-bottom:1rem" role="alert">
          <Icon name="alert" size={16} />
          <span>{auth.error}</span>
        </div>
      {/if}

      <form onsubmit={submit} class="stack" style="gap:.85rem">
        {#if auth.pinRequired}
          <label class="field">
            <span class="label">PIN</span>
            <span style="position:relative">
              <input
                class="input"
                type={showPin ? 'text' : 'password'}
                bind:value={pin}
                autocomplete="current-password"
                placeholder="Enter your PIN"
                required
                style="padding-right:2.6rem"
              />
              <button
                type="button"
                class="icon-btn"
                style="position:absolute;right:.25rem;top:50%;transform:translateY(-50%)"
                onclick={() => (showPin = !showPin)}
                aria-label={showPin ? 'Hide PIN' : 'Show PIN'}
              >
                <Icon name={showPin ? 'x' : 'book'} size={15} />
              </button>
            </span>
          </label>
        {/if}

        {#if auth.totpRequired}
          <label class="field">
            <span class="label">Authenticator code</span>
            <input
              class="input mono"
              type="text"
              bind:value={totp}
              inputmode="numeric"
              autocomplete="one-time-code"
              placeholder="000000"
              maxlength="6"
              required
            />
            <span class="hint">The six-digit code from your authenticator app.</span>
          </label>
        {/if}

        <button class="btn btn-primary btn-lg" type="submit" disabled={auth.submitting}>
          {#if auth.submitting}
            <Spinner size={15} label="Signing in" />
            Unlocking…
          {:else}
            {needsCredentials ? 'Unlock workspace' : 'Enter workspace'}
            <Icon name="arrow-right" size={16} />
          {/if}
        </button>
      </form>

      <p class="hint" style="margin-top:1.4rem;line-height:1.6">
        Access is limited to the configured network. No account data leaves this host.
      </p>
    </div>
  </section>
</div>
