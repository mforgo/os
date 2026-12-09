<script lang="ts">
  import { onMount } from 'svelte';
  import ToastHost from './lib/components/ToastHost.svelte';
  import AppShell from './lib/components/AppShell.svelte';
  import { UNAUTHORIZED_EVENT } from './lib/api';
  import { router } from './lib/router.svelte';
  import { auth } from './lib/stores/auth.svelte';
  import Admin from './views/Admin.svelte';
  import Analytics from './views/Analytics.svelte';
  import Body from './views/Body.svelte';
  import BodyMeasurements from './views/BodyMeasurements.svelte';
  import BodyNutrition from './views/BodyNutrition.svelte';
  import BodyWorkouts from './views/BodyWorkouts.svelte';
  import Calendar from './views/Calendar.svelte';
  import Cards from './views/Cards.svelte';
  import Dashboard from './views/Dashboard.svelte';
  import Decks from './views/Decks.svelte';
  import Ego from './views/Ego.svelte';
  import Export from './views/Export.svelte';
  import Import from './views/Import.svelte';
  import Judo from './views/Judo.svelte';
  import Life from './views/Life.svelte';
  import LifeContacts from './views/LifeContacts.svelte';
  import LifeDocuments from './views/LifeDocuments.svelte';
  import LifeInventory from './views/LifeInventory.svelte';
  import LifeMaintenance from './views/LifeMaintenance.svelte';
  import Login from './views/Login.svelte';
  import Mind from './views/Mind.svelte';
  import MindJournal from './views/MindJournal.svelte';
  import MindLearning from './views/MindLearning.svelte';
  import MindReading from './views/MindReading.svelte';
  import Money from './views/Money.svelte';
  import MoneyBudgets from './views/MoneyBudgets.svelte';
  import MoneyInsights from './views/MoneyInsights.svelte';
  import MoneySubscriptions from './views/MoneySubscriptions.svelte';
  import MoneyTransactions from './views/MoneyTransactions.svelte';
  import Mff from './views/Mff.svelte';
  import NotFound from './views/NotFound.svelte';
  import Plan from './views/Plan.svelte';
  import Review from './views/Review.svelte';
  import Search from './views/Search.svelte';
  import Skills from './views/Skills.svelte';
  import Sources from './views/Sources.svelte';
  import Study from './views/Study.svelte';
  import Time from './views/Time.svelte';
  import Today from './views/Today.svelte';
  import WeeklyReview from './views/WeeklyReview.svelte';

  const route = $derived(router.current);

  onMount(() => {
    const stopRouter = router.start();
    const onUnauthorized = () => auth.markUnauthenticated();
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    void auth.init();
    return () => {
      stopRouter();
      window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    };
  });
</script>

{#if auth.loading}
  <div class="boot-screen">
    <div class="boot-mark">A</div>
    <div class="boot-copy">
      <span class="eyebrow">Academic OS</span>
      <p>Opening the study desk…</p>
    </div>
    <span class="boot-line"></span>
  </div>
{:else if !auth.authenticated}
  <Login />
{:else}
  <AppShell currentPath={route.path}>
    {#if route.name === 'today'}
      <Today />
    {:else if route.name === 'ego'}
      <Ego />
    {:else if route.name === 'weekly-review'}
      <WeeklyReview />
    {:else if route.name === 'plan'}
      <Plan />
    {:else if route.name === 'calendar'}
      <Calendar />
    {:else if route.name === 'time'}
      <Time />
    {:else if route.name === 'money'}
      <Money />
    {:else if route.name === 'money-transactions'}
      <MoneyTransactions />
    {:else if route.name === 'money-budgets'}
      <MoneyBudgets />
    {:else if route.name === 'money-subscriptions'}
      <MoneySubscriptions />
    {:else if route.name === 'money-insights'}
      <MoneyInsights />
    {:else if route.name === 'body'}
      <Body />
    {:else if route.name === 'body-measurements'}
      <BodyMeasurements />
    {:else if route.name === 'body-workouts'}
      <BodyWorkouts />
    {:else if route.name === 'body-nutrition'}
      <BodyNutrition />
    {:else if route.name === 'mind'}
      <Mind />
    {:else if route.name === 'mind-journal'}
      <MindJournal />
    {:else if route.name === 'mind-reading'}
      <MindReading />
    {:else if route.name === 'mind-learning'}
      <MindLearning />
    {:else if route.name === 'life'}
      <Life />
    {:else if route.name === 'life-contacts'}
      <LifeContacts />
    {:else if route.name === 'life-documents'}
      <LifeDocuments />
    {:else if route.name === 'life-inventory'}
      <LifeInventory />
    {:else if route.name === 'life-maintenance'}
      <LifeMaintenance />
    {:else if route.name === 'dashboard'}
      <Dashboard />
    {:else if route.name === 'study'}
      <Study />
    {:else if route.name === 'skills'}
      <Skills />
    {:else if route.name === 'judo'}
      <Judo />
    {:else if route.name === 'review'}
      <Review />
    {:else if route.name === 'decks'}
      <Decks />
    {:else if route.name === 'cards'}
      <Cards />
    {:else if route.name === 'import'}
      <Import />
    {:else if route.name === 'mff'}
      <Mff />
    {:else if route.name === 'analytics'}
      <Analytics />
    {:else if route.name === 'export'}
      <Export />
    {:else if route.name === 'sources'}
      <Sources />
    {:else if route.name === 'search'}
      <Search />
    {:else if route.name === 'admin'}
      <Admin />
    {:else}
      <NotFound />
    {/if}
  </AppShell>
{/if}

<ToastHost />

<style>
  .boot-screen {
    display: flex;
    min-height: 100vh;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 1rem;
    background:
      radial-gradient(circle at 50% 30%, rgb(var(--accent) / 0.08), transparent 24rem),
      rgb(var(--paper));
  }

  .boot-mark {
    display: grid;
    place-items: center;
    width: 4rem;
    height: 4rem;
    border-radius: 1rem;
    color: rgb(var(--paper));
    background: var(--sidebar);
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 2rem;
    font-weight: 500;
    box-shadow: var(--shadow-md);
  }

  .boot-copy {
    text-align: center;
  }

  .boot-copy p {
    margin-top: 0.25rem;
    color: rgb(var(--muted));
    font-size: 0.75rem;
  }

  .boot-line {
    width: 5rem;
    height: 2px;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.5);
  }

  .boot-line::after {
    display: block;
    width: 45%;
    height: 100%;
    border-radius: inherit;
    content: '';
    background: rgb(var(--accent));
    animation: boot 1.1s ease-in-out infinite;
  }

  @keyframes boot {
    from {
      transform: translateX(-110%);
    }
    to {
      transform: translateX(290%);
    }
  }
</style>
