import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Avatar, AvatarImage, AvatarFallback } from './avatar';

describe('Avatar', () => {
  it('renders with fallback initials', () => {
    render(<Avatar fallback="JD" />);
    expect(screen.getByText(/jd/i)).toBeInTheDocument();
  });

  it('generates initials from alt text', () => {
    render(<Avatar alt="John Doe" />);
    expect(screen.getByText(/jd/i)).toBeInTheDocument();
  });

  it('loads image when src provided', () => {
    render(<Avatar src="/avatar.jpg" alt="John Doe" />);
    const img = screen.getByAltText(/john doe/i);
    expect(img).toHaveAttribute('src', '/avatar.jpg');
  });

  it('shows fallback on image error', async () => {
    render(<Avatar src="/broken.jpg" alt="John Doe" />);
    const img = screen.getByAltText(/john doe/i);
    fireEvent.error(img);
    await waitFor(() => {
      expect(screen.getByText(/jd/i)).toBeInTheDocument();
    });
  });

  it('applies size classes', () => {
    const { rerender } = render(<Avatar size="xs" />);
    const avatar = screen.getByText(/\?/i).closest('div')!;
    expect(avatar).toHaveClass('h-6 w-6');

    rerender(<Avatar size="sm" />);
    const avatar2 = screen.getByText(/\?/i).closest('div')!;
    expect(avatar2).toHaveClass('h-8 w-8');

    rerender(<Avatar size="md" />);
    const avatar3 = screen.getByText(/\?/i).closest('div')!;
    expect(avatar3).toHaveClass('h-10 w-10');

    rerender(<Avatar size="lg" />);
    const avatar4 = screen.getByText(/\?/i).closest('div')!;
    expect(avatar4).toHaveClass('h-12 w-12');

    rerender(<Avatar size="xl" />);
    const avatar5 = screen.getByText(/\?/i).closest('div')!;
    expect(avatar5).toHaveClass('h-16 w-16');
  });

  it('renders AvatarImage', () => {
    render(<AvatarImage src="/img.jpg" alt="Test" />);
    expect(screen.getByAltText(/test/i)).toHaveClass('object-cover');
  });

  it('renders AvatarFallback', () => {
    render(<AvatarFallback>AB</AvatarFallback>);
    expect(screen.getByText(/ab/i)).toHaveClass('bg-muted');
  });
});