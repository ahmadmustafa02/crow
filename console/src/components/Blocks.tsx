/** Grey shapes that keep the place of content until it has loaded, so that nothing jumps. */
export function Blocks({ count = 1, height }: { count?: number; height: number }) {
  return Array.from({ length: count }, (_, index) => (
    <span key={index} className="block" style={{ height }} aria-hidden="true" />
  ));
}
