/**
 * Utility to merge Tailwind classes cleanly.
 */
export function cn(...classes) {
  return classes.filter(Boolean).join(' ');
}
export default cn;
