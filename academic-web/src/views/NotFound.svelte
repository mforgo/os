<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
</script>

<div class="not-found">
  <div class="number" aria-hidden="true">404</div>
  <span class="eyebrow">Off the map</span>
  <h1>This page slipped out of the deck.</h1>
  <p>
    The route does not exist, or it moved while you were reviewing. The library is still exactly
    where you left it.
  </p>
  <div class="row" style="justify-content:center">
    <a class="btn btn-primary" href="#/">
      <Icon name="home" size={15} />
      Back to overview
    </a>
    <a class="btn btn-secondary" href="#/review">
      <Icon name="play" size={15} />
      Open review
    </a>
  </div>
</div>

<style>
  .not-found {
    display: flex;
    min-height: 64vh;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
  }

  .number {
    color: rgb(var(--accent) / 0.14);
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: clamp(6rem, 18vw, 12rem);
    font-weight: 500;
    letter-spacing: -0.06em;
    line-height: 0.72;
    user-select: none;
  }

  .not-found .eyebrow {
    margin-top: 1.4rem;
  }

  h1 {
    max-width: 24ch;
    margin-top: 0.45rem;
    font-size: clamp(1.9rem, 3.4vw, 2.8rem);
  }

  p {
    max-width: 35rem;
    margin: 0.7rem 0 1.3rem;
    color: rgb(var(--muted));
    font-size: 0.85rem;
  }
</style>
