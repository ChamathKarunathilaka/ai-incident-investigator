import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { SeverityBadge } from './SeverityBadge';
import { StatusBadge } from './StatusBadge';

describe('SeverityBadge', () => {
  it('renders a text label, not just a color, for each severity', () => {
    render(<SeverityBadge severity="CRITICAL" />);
    expect(screen.getByText('Critical')).toBeInTheDocument();
  });

  it('renders High and Medium labels correctly', () => {
    const { rerender } = render(<SeverityBadge severity="HIGH" />);
    expect(screen.getByText('High')).toBeInTheDocument();
    rerender(<SeverityBadge severity="MEDIUM" />);
    expect(screen.getByText('Medium')).toBeInTheDocument();
  });
});

describe('StatusBadge', () => {
  it('renders Open for an OPEN incident', () => {
    render(<StatusBadge status="OPEN" />);
    expect(screen.getByText(/Open/)).toBeInTheDocument();
  });

  it('renders Resolved for a RESOLVED incident', () => {
    render(<StatusBadge status="RESOLVED" />);
    expect(screen.getByText(/Resolved/)).toBeInTheDocument();
  });
});
