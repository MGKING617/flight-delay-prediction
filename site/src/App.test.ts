import { fireEvent, render, screen } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import App from './App.svelte';

const mocks = vi.hoisted(() => ({
  me: vi.fn(), login: vi.fn(), logout: vi.fn(), setUnauthorizedHandler: vi.fn(),
  flightDelayCatalog: vi.fn(), flightDelayModel: vi.fn(),
}));
vi.mock('./api', () => ({ ApiError: class ApiError extends Error {}, api: mocks }));

describe('anonymous flight site', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    mocks.flightDelayCatalog.mockResolvedValue({ airports: [], carriers: [], delay_threshold_minutes: 15 });
    mocks.flightDelayModel.mockResolvedValue({ production_ready: true, metrics: null });
  });

  it('opens the prediction page without asking for credentials', async () => {
    render(App);
    expect(await screen.findByRole('heading', { name: '출발 지연 가능성' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '로그인' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('아이디')).not.toBeInTheDocument();
    expect(mocks.me).not.toHaveBeenCalled();
    expect(mocks.login).not.toHaveBeenCalled();
  });

  it('switches language and retains the selection', async () => {
    const first = render(App);
    await fireEvent.click(screen.getByRole('button', { name: 'Switch to English' }));
    expect(await screen.findByRole('heading', { name: 'Departure delay probability' })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe('en');
    first.unmount();
    render(App);
    expect(await screen.findByRole('heading', { name: 'Departure delay probability' })).toBeInTheDocument();
  });
});
