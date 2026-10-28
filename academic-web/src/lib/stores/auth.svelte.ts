import { api, errorMessage } from '../api';
import type { AuthStatus } from '../types';

class AuthStore {
  status = $state<AuthStatus | null>(null);
  loading = $state(true);
  submitting = $state(false);
  error = $state('');

  get authenticated(): boolean {
    return this.status?.authenticated === true;
  }

  get pinRequired(): boolean {
    return this.status?.pin_required === true;
  }

  get totpRequired(): boolean {
    return this.status?.totp_required === true;
  }

  async init(): Promise<void> {
    this.loading = true;
    this.error = '';
    try {
      this.status = await api.authStatus();
    } catch (error) {
      this.error = errorMessage(error);
      this.status = {
        authenticated: false,
        pin_required: false,
        totp_required: false,
      };
    } finally {
      this.loading = false;
    }
  }

  async login(pin?: string, totp?: string): Promise<boolean> {
    this.submitting = true;
    this.error = '';
    try {
      this.status = await api.login(pin, totp);
      return this.status.authenticated;
    } catch (error) {
      this.error = errorMessage(error);
      return false;
    } finally {
      this.submitting = false;
    }
  }

  async logout(): Promise<void> {
    try {
      await api.logout();
    } finally {
      this.status = {
        authenticated: false,
        pin_required: this.status?.pin_required ?? false,
        totp_required: this.status?.totp_required ?? false,
      };
      if (typeof window !== 'undefined') window.location.hash = '/';
    }
  }

  markUnauthenticated(): void {
    if (this.status) {
      this.status = { ...this.status, authenticated: false };
    } else {
      void this.init();
    }
  }
}

export const auth = new AuthStore();
