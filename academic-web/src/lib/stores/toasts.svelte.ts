export type ToastTone = 'default' | 'success' | 'error';

export interface Toast {
  id: number;
  message: string;
  tone: ToastTone;
}

let nextId = 1;

class ToastStore {
  items = $state<Toast[]>([]);

  show(message: string, tone: ToastTone = 'default', timeout = 4200): number {
    const id = nextId++;
    this.items = [...this.items, { id, message, tone }];
    if (timeout > 0) {
      window.setTimeout(() => this.dismiss(id), timeout);
    }
    return id;
  }

  success(message: string): number {
    return this.show(message, 'success');
  }

  error(message: string): number {
    return this.show(message, 'error', 6000);
  }

  dismiss(id: number): void {
    this.items = this.items.filter((toast) => toast.id !== id);
  }
}

export const toasts = new ToastStore();
