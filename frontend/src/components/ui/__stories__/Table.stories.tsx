import type { Meta, StoryObj } from '@storybook/react-vite';
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHeaderCell,
  TableCell,
} from '../table';

const meta: Meta<typeof Table> = {
  title: 'UI/Table',
  component: Table,
  parameters: {
    layout: 'centered',
    docs: {
      description: {
        component: 'A flexible table component with header, body, and row components.',
      },
    },
  },
  tags: ['autodocs'],
  decorators: [
    (Story) => (
      <div className="w-full max-w-3xl">
        <Story />
      </div>
    ),
  ],
};

export default meta;
type Story = StoryObj<typeof Table>;

const marketData = [
  { symbol: 'RELIANCE', ltp: '₹2,980.40', change: '+2.15%', volume: '4.8M', signal: 'BULLISH' },
  { symbol: 'TCS', ltp: '₹4,120.10', change: '+1.85%', volume: '2.1M', signal: 'BULLISH' },
  { symbol: 'INFY', ltp: '₹1,845.00', change: '-0.75%', volume: '3.2M', signal: 'BEARISH' },
  { symbol: 'HDFCBANK', ltp: '₹1,742.60', change: '+0.95%', volume: '5.6M', signal: 'NEUTRAL' },
  { symbol: 'ICICIBANK', ltp: '₹1,089.30', change: '+1.25%', volume: '3.8M', signal: 'BULLISH' },
];

export const Default: Story = {
  render: () => (
    <Table className="table-base">
      <TableHeader>
        <TableRow>
          <TableHeaderCell className="px-4 py-3">Symbol</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">LTP</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">Change</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">Volume</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">Signal</TableHeaderCell>
        </TableRow>
      </TableHeader>
      <TableBody>
        {marketData.map((row) => (
          <TableRow key={row.symbol} hover>
            <TableCell className="font-semibold text-foreground px-4 py-3">{row.symbol}</TableCell>
            <TableCell className="font-mono px-4 py-3">{row.ltp}</TableCell>
            <TableCell className={`font-mono font-semibold px-4 py-3 ${row.change.startsWith('+') ? 'text-green-500' : 'text-red-500'}`}>
              {row.change}
            </TableCell>
            <TableCell className="font-mono text-muted-foreground px-4 py-3">{row.volume}</TableCell>
            <TableCell className="px-4 py-3">
              <span className={`px-2 py-0.5 text-xs font-medium rounded-full ${
                row.signal === 'BULLISH' ? 'bg-green-500/10 text-green-500' :
                row.signal === 'BEARISH' ? 'bg-red-500/10 text-red-500' :
                'bg-yellow-500/10 text-yellow-500'
              }`}>
                {row.signal}
              </span>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  ),
};

export const WithSorting: Story = {
  render: () => (
    <Table className="table-base">
      <TableHeader>
        <TableRow>
          <TableHeaderCell className="px-4 py-3 cursor-pointer hover:bg-accent select-none">
            Symbol ↕
          </TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 cursor-pointer hover:bg-accent select-none">
            LTP ↕
          </TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 cursor-pointer hover:bg-accent select-none">
            Change ↕
          </TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 cursor-pointer hover:bg-accent select-none">
            Volume ↕
          </TableHeaderCell>
        </TableRow>
      </TableHeader>
      <TableBody>
        {marketData.map((row) => (
          <TableRow key={row.symbol} hover>
            <TableCell className="font-semibold text-foreground px-4 py-3">{row.symbol}</TableCell>
            <TableCell className="font-mono px-4 py-3">{row.ltp}</TableCell>
            <TableCell className={`font-mono font-semibold px-4 py-3 ${row.change.startsWith('+') ? 'text-green-500' : 'text-red-500'}`}>
              {row.change}
            </TableCell>
            <TableCell className="font-mono text-muted-foreground px-4 py-3">{row.volume}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  ),
};

export const Striped: Story = {
  render: () => (
    <Table className="table-base">
      <TableHeader>
        <TableRow>
          <TableHeaderCell className="px-4 py-3">Name</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">Email</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">Role</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">Status</TableHeaderCell>
        </TableRow>
      </TableHeader>
      <TableBody>
        {[
          { name: 'John Doe', email: 'john@example.com', role: 'Admin', status: 'Active' },
          { name: 'Jane Smith', email: 'jane@example.com', role: 'User', status: 'Active' },
          { name: 'Bob Wilson', email: 'bob@example.com', role: 'Editor', status: 'Pending' },
          { name: 'Alice Brown', email: 'alice@example.com', role: 'User', status: 'Inactive' },
        ].map((row, i) => (
          <TableRow key={i} hover className={i % 2 === 0 ? 'bg-muted/30' : ''}>
            <TableCell className="font-medium px-4 py-3">{row.name}</TableCell>
            <TableCell className="text-muted-foreground px-4 py-3">{row.email}</TableCell>
            <TableCell className="px-4 py-3">{row.role}</TableCell>
            <TableCell className="px-4 py-3">
              <span className={`px-2 py-0.5 text-xs font-medium rounded-full ${
                row.status === 'Active' ? 'bg-green-500/10 text-green-500' :
                row.status === 'Pending' ? 'bg-yellow-500/10 text-yellow-500' :
                'bg-muted text-muted-foreground'
              }`}>
                {row.status}
              </span>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  ),
};

export const EmptyState: Story = {
  render: () => (
    <Table className="table-base">
      <TableHeader>
        <TableRow>
          <TableHeaderCell className="px-4 py-3">Symbol</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3">LTP</TableHeaderCell>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow>
          <TableCell colSpan={2} className="px-4 py-8 text-center text-muted-foreground">
            No data to display
          </TableCell>
        </TableRow>
      </TableBody>
    </Table>
  ),
};

export const PortfolioHoldings: Story = {
  render: () => (
    <Table className="table-base">
      <TableHeader>
        <TableRow>
          <TableHeaderCell className="px-4 py-3">Symbol</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 text-right">Qty</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 text-right">Avg Price</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 text-right">LTP</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 text-right">Value</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 text-right">P&L</TableHeaderCell>
          <TableHeaderCell className="px-4 py-3 text-right">Day Chg</TableHeaderCell>
        </TableRow>
      </TableHeader>
      <TableBody>
        {[
          { symbol: 'RELIANCE', qty: 50, avg: 2945.20, ltp: 2980.40, value: 149020, pnl: 1760, dayChg: 35.20 },
          { symbol: 'TCS', qty: 25, avg: 4080.50, ltp: 4120.10, value: 103002, pnl: 990, dayChg: 39.60 },
          { symbol: 'INFY', qty: 30, avg: 1860.00, ltp: 1845.00, value: 55350, pnl: -450, dayChg: -15.00 },
        ].map((row) => (
          <TableRow key={row.symbol} hover>
            <TableCell className="font-semibold text-foreground px-4 py-3">{row.symbol}</TableCell>
            <TableCell className="font-mono text-right px-4 py-3">{row.qty}</TableCell>
            <TableCell className="font-mono text-right px-4 py-3">₹{row.avg.toLocaleString()}</TableCell>
            <TableCell className="font-mono text-right px-4 py-3">₹{row.ltp.toLocaleString()}</TableCell>
            <TableCell className="font-mono text-right px-4 py-3">₹{row.value.toLocaleString()}</TableCell>
            <TableCell className={`font-mono font-semibold text-right px-4 py-3 ${row.pnl >= 0 ? 'text-green-500' : 'text-red-500'}`}>
              {row.pnl >= 0 ? '+' : ''}₹{row.pnl.toLocaleString()}
            </TableCell>
            <TableCell className={`font-mono text-right px-4 py-3 ${row.dayChg >= 0 ? 'text-green-500' : 'text-red-500'}`}>
              {row.dayChg >= 0 ? '+' : ''}{row.dayChg.toFixed(2)}%
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  ),
};