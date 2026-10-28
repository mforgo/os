import { api, errorMessage } from '../api';
import type { Deck } from '../types';

class DeckStore {
  decks = $state<Deck[]>([]);
  loading = $state(false);
  loaded = $state(false);
  error = $state('');

  byId(id: number | null): Deck | undefined {
    if (id === null) return undefined;
    return this.decks.find((deck) => deck.id === id);
  }

  nameOf(id: number | null): string {
    return this.byId(id)?.name ?? 'Unfiled';
  }

  async ensure(force = false): Promise<void> {
    if ((this.loaded && !force) || this.loading) return;
    this.loading = true;
    this.error = '';
    try {
      this.decks = await api.listAllDecks();
      this.loaded = true;
    } catch (error) {
      this.error = errorMessage(error);
    } finally {
      this.loading = false;
    }
  }

  async create(name: string): Promise<Deck> {
    const deck = await api.createDeck(name.trim());
    this.decks = [...this.decks, deck].sort((a, b) => a.name.localeCompare(b.name));
    return deck;
  }

  async rename(id: number, name: string): Promise<Deck> {
    const deck = await api.updateDeck(id, name.trim());
    this.decks = this.decks
      .map((entry) => (entry.id === id ? deck : entry))
      .sort((a, b) => a.name.localeCompare(b.name));
    return deck;
  }

  async remove(id: number): Promise<void> {
    await api.deleteDeck(id);
    this.decks = this.decks.filter((deck) => deck.id !== id);
  }
}

export const decks = new DeckStore();
