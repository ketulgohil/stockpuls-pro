import type { Meta, StoryObj } from '@storybook/react-vite';
import { Badge } from '../badge';

const meta: Meta<typeof Badge> = {
  title: 'UI/Badge',
  component: Badge,
  parameters: {
    layout: 'centered',
    docs: {
      description: {
        component: 'A small status indicator component with multiple variants and sizes.',
      },
    },
  },
  tags: ['autodocs'],
  argTypes: {
    variant: {
      control: 'select',
      options: ['default', 'success', 'destructive', 'warning', 'info'],
      description: 'The visual style variant',
    },
    size: {
      control: 'select',
      options: ['sm', 'md', 'lg'],
      description: 'The size of the badge',
    },
    dot: {
      control: 'boolean',
      description: 'Shows a colored dot before the text',
    },
  },
};

export default meta;
type Story = StoryObj<typeof Badge>;

export const Default: Story = {
  args: {
    children: 'Default Badge',
  },
};

export const Success: Story = {
  args: {
    children: 'Success',
    variant: 'success',
  },
};

export const Destructive: Story = {
  args: {
    children: 'Error',
    variant: 'destructive',
  },
};

export const Warning: Story = {
  args: {
    children: 'Warning',
    variant: 'warning',
  },
};

export const Info: Story = {
  args: {
    children: 'Info',
    variant: 'info',
  },
};

export const Small: Story = {
  args: {
    children: 'Small Badge',
    size: 'sm',
  },
};

export const Large: Story = {
  args: {
    children: 'Medium Badge',
    size: 'md',
  },
};

export const WithDot: Story = {
  args: {
    children: 'Live Signal',
    variant: 'success',
    dot: true,
  },
};

export const TradingSignals: Story = {
  render: () => (
    <div className="flex flex-wrap gap-2">
      <Badge variant="success" dot>BULLISH</Badge>
      <Badge variant="destructive" dot>BEARISH</Badge>
      <Badge variant="warning" dot>NEUTRAL</Badge>
      <Badge variant="info" dot>WATCH</Badge>
    </div>
  ),
};

export const StatusIndicators: Story = {
  render: () => (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <span className="w-24 text-sm text-muted-foreground">Connected</span>
        <Badge variant="success" dot>WS Connected</Badge>
      </div>
      <div className="flex items-center gap-2">
        <span className="w-24 text-sm text-muted-foreground">Reconnecting</span>
        <Badge variant="warning" dot>WS Connecting</Badge>
      </div>
      <div className="flex items-center gap-2">
        <span className="w-24 text-sm text-muted-foreground">Disconnected</span>
        <Badge variant="default" dot>WS Offline</Badge>
      </div>
      <div className="flex items-center gap-2">
        <span className="w-24 text-sm text-muted-foreground">Error</span>
        <Badge variant="destructive" dot>WS Error</Badge>
      </div>
    </div>
  ),
};

export const AllVariants: Story = {
  render: () => (
    <div className="flex flex-wrap gap-2">
      <Badge variant="default">Default</Badge>
      <Badge variant="success">Success</Badge>
      <Badge variant="destructive">Destructive</Badge>
      <Badge variant="warning">Warning</Badge>
      <Badge variant="info">Info</Badge>
    </div>
  ),
};

export const AllSizes: Story = {
  render: () => (
    <div className="flex items-center gap-2">
      <Badge size="sm">Small</Badge>
      <Badge size="md">Medium</Badge>
    </div>
  ),
};