import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import IPO from './IPO';

function renderIPO() {
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: 0 } } });
  return render(<QueryClientProvider client={client}><IPO /></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('IPO page Downstox data rendering', () => {
  it('renders upcoming IPO details, lot size, min investment, registrar, dates, est listing, and GMP', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        ipos: [
          {
            name: 'Mehta Hitech Industries Limited',
            symbol: 'MEHTAHITEC',
            price_band: '₹225 - ₹240',
            lot_size: 60,
            min_investment: 14400,
            issue_size: 6396000,
            issue_size_text: "₹153.50 crore",
            face_value: 10,
            gmp: '-',
            gmp_pct: '-',
            est_listing: '-',
            date: '2026-12-08 - 2026-12-10',
            type: 'Mainboard',
            status: 'Upcoming',
            registrar: 'KFIN Technologies Limited',
            last_updated: 1796633366799,
            subscription: { total: 2.4 },
          },
          {
            name: 'A J Packaging',
            symbol: 'AJPACKAGING',
            price_band: '₹180',
            lot_size: 0,
            min_investment: null,
            issue_size: 0,
            gmp: '+₹10',
            gmp_pct: '5.56%',
            est_listing: '₹190',
            date: '1 Dec - 3 Dec',
            type: 'SME',
            status: 'Closed',
            registrar: 'TBA',
            last_updated: 1796633401828,
            subscription: null,
          },
          {
            name: 'Negative GMP Ltd',
            symbol: 'NEGGMP',
            price_band: '₹100',
            lot_size: 0,
            min_investment: null,
            issue_size: 0,
            gmp: '-₹5',
            gmp_pct: '-5%',
            est_listing: '₹95',
            date: '4 Dec - 8 Dec',
            type: 'Mainboard',
            status: 'Open',
            registrar: 'TBA',
            last_updated: 1796633401828,
            subscription: null,
          },
        ],
        count: 3,
      }),
    } as Response);

    renderIPO();

    await screen.findByText('Mehta Hitech Industries Limited');
    expect(screen.getByText('KFIN Technologies Limited')).toBeInTheDocument();
    expect(screen.getByText('60 shares')).toBeInTheDocument();
    expect(screen.getByText('63,96,000 shares')).toBeInTheDocument();
    expect(screen.getByText('₹14,400')).toBeInTheDocument();
    expect(screen.getByText('2.4x')).toBeInTheDocument();

    const toggle = screen.getByRole('button', { name: 'Show details for Mehta Hitech Industries Limited' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(toggle);
    const details = screen.getByLabelText('Issue details for Mehta Hitech Industries Limited');
    expect(within(details).getByText('₹10 per share')).toBeInTheDocument();
    expect(within(details).getByText('63,96,000')).toBeInTheDocument();
    expect(within(details).getByText('₹153.50 crore')).toBeInTheDocument();
    expect(within(details).getByText('MEHTAHITEC')).toBeInTheDocument();
    fireEvent.click(toggle);
    expect(details).not.toBeInTheDocument();


    expect(screen.getByText('A J Packaging')).toBeInTheDocument();
    expect(screen.getByText('₹190')).toBeInTheDocument();
    expect(screen.getByText('+₹10')).toBeInTheDocument();
    expect(screen.getByText('5.56%')).toBeInTheDocument();
    expect(screen.getByText(/01 Dec .* - 03 Dec/)).toBeInTheDocument();

    expect(screen.getByText('Negative GMP Ltd')).toBeInTheDocument();
    expect(screen.getByText('₹95')).toBeInTheDocument();
    expect(screen.getByText('-₹5')).toBeInTheDocument();
    expect(screen.getByText('-5%')).toBeInTheDocument();
  });

  it('shows Closing Today badge and sorts today-closing IPOs first', async () => {
    const today = new Date();
    const tomorrow = new Date(today);
    tomorrow.setDate(today.getDate() + 1);
    const fmtIso = (d: Date) =>
      `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        ipos: [
          {
            name: 'Later Open IPO',
            symbol: 'LATER',
            price_band: '₹200',
            lot_size: 0,
            min_investment: null,
            issue_size: 0,
            gmp: '+₹20',
            gmp_pct: '10%',
            est_listing: '₹220',
            date: `${fmtIso(today)} - ${fmtIso(tomorrow)}`,
            type: 'Mainboard',
            status: 'Open',
            registrar: 'TBA',
            last_updated: 1796633401828,
            subscription: null,
          },
          {
            name: 'Closing Today IPO',
            symbol: 'CLOSETODAY',
            price_band: '₹90',
            lot_size: 0,
            min_investment: null,
            issue_size: 0,
            gmp: '+₹3',
            gmp_pct: '3.33%',
            est_listing: '₹93',
            date: `${fmtIso(today)} - ${fmtIso(today)}`,
            type: 'SME',
            status: 'Open',
            registrar: 'TBA',
            last_updated: 1796633401828,
            subscription: null,
          },
        ],
        count: 2,
      }),
    } as Response);

    renderIPO();

    await screen.findByText('Closing Today IPO');
    expect(screen.getByText('Closing Today')).toBeInTheDocument();

    const rows = screen.getAllByRole('row');
    // rows[0] is header; rows[1] should be Closing Today IPO before Later Open IPO
    expect(rows[1]).toHaveTextContent('Closing Today IPO');
    expect(rows[2]).toHaveTextContent('Later Open IPO');
  });

  it('renders QIB/NII/RII breakdown, Fresh/OFS split, pending without score, and detailed rationale', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        ipos: [
          {
            name: 'Krishna Buildspace Limited',
            symbol: 'KBUILD',
            price_band: '₹129 - ₹136',
            lot_size: 110,
            min_investment: 14960,
            date: '2026-12-22 - 2026-12-24',
            type: 'Mainboard',
            status: 'Open',
            subscription: { total: 3.98, qib: 0.84, nii: 7.47, bnii: 6.1, snii: 10.23, rii: 4.28 },
            assessment: {
              verdict: 'WATCH',
              score: 43,
              max_score: 90,
              phase: 'closing_final',
              confidence: 'high',
              issue_structure: 'Fresh + OFS',
              fresh_pct: 91,
              ofs_pct: 9,
              issue_size_cr: 134.6,
              reasons: ['Caution: QIB under-subscribed (0.84x) on closing day'],
            },
          },
          {
            name: 'Oswal Cables Limited',
            symbol: 'OSWALCABLE',
            price_band: '₹100 - ₹106',
            lot_size: 141,
            min_investment: 14946,
            date: '2026-12-28 - 2026-12-30',
            type: 'Mainboard',
            status: 'Upcoming',
            subscription: null,
            assessment: {
              verdict: 'PENDING',
              score: null,
              max_score: 90,
              phase: 'upcoming',
              confidence: 'low',
              issue_structure: 'Fresh + OFS',
              fresh_pct: 69,
              ofs_pct: 31,
              issue_size_cr: 435.0,
              reasons: ['Subscription data not available yet'],
            },
          },
        ],
        count: 2,
      }),
    } as Response);

    renderIPO();

    await screen.findByText('Krishna Buildspace Limited');
    expect(screen.getByText('QIB 0.8x')).toHaveClass('text-bearish');
    expect(screen.getByText(/NII 7.5x/)).toBeInTheDocument();
    expect(screen.getByText(/RII 4.3x/)).toBeInTheDocument();
    expect(screen.getByText('Watch · 43')).toBeInTheDocument();
    expect(screen.getByText('91% Fresh · 9% OFS')).toBeInTheDocument();
    expect(screen.getByText('₹134.6 Cr')).toBeInTheDocument();
    expect(screen.getByText('Pending')).toBeInTheDocument();
    expect(screen.getByText('69% Fresh · 31% OFS')).toBeInTheDocument();
    expect(screen.getByText('₹435 Cr')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Show details for Krishna Buildspace Limited' }));
    expect(screen.getByText('Why Watch? (43/90 · Demand & structure score)')).toBeInTheDocument();
    expect(screen.getByText('Caution: QIB under-subscribed (0.84x) on closing day')).toBeInTheDocument();
    const details = screen.getByLabelText('Issue details for Krishna Buildspace Limited');
    expect(within(details).getByText('WATCH (43/90)')).toBeInTheDocument();
    expect(within(details).getByText('High')).toBeInTheDocument();
    expect(within(details).getByText('Closing day (late session)')).toBeInTheDocument();
    expect(within(details).getByText('6.1x')).toBeInTheDocument();
    expect(within(details).getByText('10.23x')).toBeInTheDocument();
  });
});
