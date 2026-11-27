import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import {
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardBody,
  CardFooter,
} from './card';

describe('Card', () => {
  it('renders with default elevation', () => {
    render(<Card>Card content</Card>);
    expect(screen.getByText(/card content/i)).toBeInTheDocument();
    // The Card div is the parent of CardBody which contains the text
    expect(screen.getByText(/card content/i).closest('div')).toHaveClass('shadow-1');
  });

  it('applies elevation levels', () => {
    const { rerender } = render(<Card elevation={1}>Elevation 1</Card>);
    expect(screen.getByText(/elevation 1/i).closest('div')).toHaveClass('shadow-1');

    rerender(<Card elevation={2}>Elevation 2</Card>);
    expect(screen.getByText(/elevation 2/i).closest('div')).toHaveClass('shadow-2');

    rerender(<Card elevation={3}>Elevation 3</Card>);
    expect(screen.getByText(/elevation 3/i).closest('div')).toHaveClass('shadow-3');

    rerender(<Card elevation={4}>Elevation 4</Card>);
    expect(screen.getByText(/elevation 4/i).closest('div')).toHaveClass('shadow-4');
  });

  it('has hover elevation transition', () => {
    render(<Card>Hover test</Card>);
    const card = screen.getByText(/hover test/i).closest('div')!;
    expect(card).toHaveClass('transition-shadow');
    expect(card).toHaveClass('hover:shadow-2');
  });

  it('renders CardHeader', () => {
    render(
      <Card>
        <CardHeader>
          <CardTitle>Title</CardTitle>
          <CardDescription>Description</CardDescription>
        </CardHeader>
      </Card>
    );
    expect(screen.getByText(/title/i)).toHaveClass('text-xl');
    expect(screen.getByText(/description/i)).toHaveClass('text-muted-foreground');
  });

  it('renders CardBody', () => {
    render(
      <Card>
        <CardBody>Body content</CardBody>
      </Card>
    );
    expect(screen.getByText(/body content/i)).toBeInTheDocument();
  });

  it('renders CardFooter', () => {
    render(
      <Card>
        <CardFooter>Footer content</CardFooter>
      </Card>
    );
    expect(screen.getByText(/footer content/i)).toBeInTheDocument();
  });
});