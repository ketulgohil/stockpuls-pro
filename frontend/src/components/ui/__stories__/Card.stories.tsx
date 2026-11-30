import type { Meta, StoryObj } from '@storybook/react-vite';
import { Card, CardHeader, CardTitle, CardBody, CardFooter } from '../card';

const meta: Meta<typeof Card> = {
  title: 'UI/Card',
  component: Card,
  parameters: {
    layout: 'centered',
    docs: {
      description: {
        component: 'A flexible card component with header, body, and footer sections.',
      },
    },
  },
  tags: ['autodocs'],
  argTypes: {
    className: {
      control: 'text',
      description: 'Additional CSS classes',
    },
  },
};

export default meta;
type Story = StoryObj<typeof Card>;

export const Default: Story = {
  render: () => (
    <Card className="w-80">
      <CardHeader>
        <CardTitle>Card Title</CardTitle>
      </CardHeader>
      <CardBody className="space-y-2">
        <p className="text-muted-foreground">This is the card body content. You can put any content here.</p>
        <p className="text-sm text-muted-foreground">Cards are great for grouping related information.</p>
      </CardBody>
      <CardFooter className="flex justify-end gap-2">
        <button className="px-3 py-1.5 text-sm font-medium text-primary hover:text-primary/80">Action</button>
        <button className="px-3 py-1.5 text-sm font-medium bg-primary text-on-primary rounded hover:bg-primary/90">Primary</button>
      </CardFooter>
    </Card>
  ),
};

export const Dashboard: Story = {
  render: () => (
    <Card className="w-80 card-dashboard">
      <CardBody className="p-0 flex items-center justify-between">
        <div className="p-4">
          <p className="text-xs font-medium text-muted-foreground">Portfolio Value</p>
          <h3 className="text-xl font-bold font-mono text-foreground mt-1">₹12,45,820.00</h3>
          <p className="text-xs font-semibold text-green-500 flex items-center gap-0.5 mt-1">
            <span>▲</span> +₹18,450.00 (+1.50%)
          </p>
        </div>
        <div className="h-10 w-10 rounded-lg bg-slate-800 text-white flex items-center justify-center mr-4">
          <span>₹</span>
        </div>
      </CardBody>
    </Card>
  ),
};

export const WithImage: Story = {
  render: () => (
    <Card className="w-80 overflow-hidden">
      <div className="h-32 bg-gradient-to-r from-primary to-blue-600" />
      <CardBody className="space-y-2">
        <CardTitle>Card with Image</CardTitle>
        <p className="text-muted-foreground">This card has a decorative header image.</p>
      </CardBody>
    </Card>
  ),
};

export const Interactive: Story = {
  render: () => (
    <Card className="w-80 hover:shadow-lg hover:-translate-y-1 transition-all duration-200 cursor-pointer">
      <CardHeader>
        <CardTitle>Interactive Card</CardTitle>
      </CardHeader>
      <CardBody>
        <p className="text-muted-foreground">Hover over this card to see the elevation effect.</p>
      </CardBody>
    </Card>
  ),
};

export const Grid: Story = {
  render: () => (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
      {Array.from({ length: 6 }).map((_, i) => (
        <Card key={i} className="card-dashboard">
          <CardBody className="p-4">
            <p className="text-xs font-medium text-muted-foreground">Metric {i + 1}</p>
            <h3 className="text-xl font-bold font-mono mt-1">₹{Math.floor(Math.random() * 100000).toLocaleString()}</h3>
            <p className="text-xs text-green-500 mt-1">+{Math.random().toFixed(2)}%</p>
          </CardBody>
        </Card>
      ))}
    </div>
  ),
};

export const WithBadge: Story = {
  render: () => (
    <Card className="w-80">
      <CardHeader className="flex items-center justify-between">
        <CardTitle className="flex items-center gap-2">
          RELIANCE
          <span className="px-2 py-0.5 text-xs font-medium bg-green-500/10 text-green-500 rounded-full">LIVE</span>
        </CardTitle>
      </CardHeader>
      <CardBody>
        <p className="text-muted-foreground">Card with a badge indicator in the header.</p>
      </CardBody>
    </Card>
  ),
};