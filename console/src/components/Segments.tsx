interface Option<T> {
  value: T;
  name: string;
  count?: number;
}

/** One choice out of a few that are all in view. */
export function Segments<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly Option<T>[];
  value: T | null;
  onChange: (value: T) => void;
}) {
  return (
    <div className="segments" role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.name} {option.count !== undefined && <small>{option.count}</small>}
        </button>
      ))}
    </div>
  );
}
