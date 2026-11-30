import type { Meta, StoryObj } from '@storybook/react-vite';
import { Input } from '../input';

const meta: Meta<typeof Input> = {
  title: 'UI/Input',
  component: Input,
  parameters: {
    layout: 'centered',
    docs: {
      description: {
        component: 'A versatile input component with support for various types and states.',
      },
    },
  },
  tags: ['autodocs'],
  argTypes: {
    type: {
      control: 'select',
      options: ['text', 'email', 'password', 'number', 'search', 'tel', 'url'],
      description: 'The input type',
    },
    disabled: {
      control: 'boolean',
      description: 'Disables the input',
    },
    required: {
      control: 'boolean',
      description: 'Makes the input required',
    },
    placeholder: {
      control: 'text',
      description: 'Placeholder text',
    },
  },
};

export default meta;
type Story = StoryObj<typeof Input>;

export const Default: Story = {
  args: {
    placeholder: 'Enter text...',
  },
};

export const WithValue: Story = {
  args: {
    defaultValue: 'Prefilled value',
    placeholder: 'Enter text...',
  },
};

export const Email: Story = {
  args: {
    type: 'email',
    placeholder: 'user@example.com',
  },
};

export const Password: Story = {
  args: {
    type: 'password',
    placeholder: 'Enter password',
  },
};

export const Search: Story = {
  args: {
    type: 'search',
    placeholder: 'Search symbols...',
  },
};

export const Disabled: Story = {
  args: {
    placeholder: 'Disabled input',
    disabled: true,
  },
};

export const Required: Story = {
  args: {
    placeholder: 'Required field',
    required: true,
  },
};

export const WithLabel: Story = {
  render: () => (
    <div className="w-72 space-y-1.5">
      <label className="text-sm font-medium text-foreground">Email Address</label>
      <Input type="email" placeholder="user@example.com" />
      <p className="text-xs text-muted-foreground">We'll never share your email.</p>
    </div>
  ),
};

export const WithError: Story = {
  render: () => (
    <div className="w-72 space-y-1.5">
      <label className="text-sm font-medium text-foreground">Username</label>
      <Input
        placeholder="Enter username"
        className="border-red-500 focus:ring-red-500"
        defaultValue="invalid@name"
      />
      <p className="text-xs text-red-500">Username can only contain letters and numbers</p>
    </div>
  ),
};

export const NumberInput: Story = {
  render: () => (
    <div className="w-48">
      <Input
        type="number"
        placeholder="0.00"
        defaultValue="100000"
        className="font-mono text-right"
      />
    </div>
  ),
};

export const FormExample: Story = {
  render: () => (
    <form className="w-80 space-y-4 p-4 border rounded-lg bg-card">
      <div className="space-y-1.5">
        <label className="text-sm font-medium text-foreground">Symbol</label>
        <Input
          placeholder="RELIANCE"
          defaultValue="RELIANCE"
          className="font-mono text-uppercase"
        />
      </div>
      <div className="space-y-1.5">
        <label className="text-sm font-medium text-foreground">Quantity</label>
        <Input
          type="number"
          placeholder="100"
          defaultValue="50"
          className="font-mono"
          min="1"
        />
      </div>
      <div className="space-y-1.5">
        <label className="text-sm font-medium text-foreground">Price (₹)</label>
        <Input
          type="number"
          step="0.05"
          placeholder="2950.00"
          defaultValue="2980.40"
          className="font-mono"
          min="0.05"
        />
      </div>
      <div className="flex gap-2 pt-2">
        <button type="submit" className="flex-1 px-3 py-2 text-sm font-medium bg-primary text-on-primary rounded hover:bg-primary/90">
          Place Order
        </button>
        <button type="button" className="flex-1 px-3 py-2 text-sm font-medium border border-border rounded hover:bg-accent">
          Cancel
        </button>
      </div>
    </form>
  ),
};