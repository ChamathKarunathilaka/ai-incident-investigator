import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { ProbabilityBar } from './ProbabilityBar';
it.each([[-1, 0], [2, 100], [0.123, 12.3]])('bounds probability %s', (probability, expected) => {
  render(<ProbabilityBar label="orders" probability={probability} />);
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', String(expected));
});
it('marks a non-finite probability unavailable', () => {
  render(<ProbabilityBar label="orders" probability={NaN} />);
  expect(screen.getByText('Unavailable')).toBeInTheDocument();
  expect(screen.getByRole('progressbar')).not.toHaveAttribute('aria-valuenow');
});
